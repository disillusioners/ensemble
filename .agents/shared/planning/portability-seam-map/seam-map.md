# PORTABILITY SEAM MAP — agents-ensemble

**Read-only architecture inventory of the platform seams in the ensemble.**
Commissioned by the Emperor (Discord, 2026-12-08): *"Our system later will need run on macos, linux(ubuntu) and maybe windows. Our solution need prepare for that day."*

---

## 0. Header

### Scope

| Field | Value |
|---|---|
| **Tree** | `/home/nea/ensemble-src-wt-portability-seam-map` |
| **Commit** | `db0c61521dd5e889d5449f7710cd5fb3ff1adc0a` = tag `v0.32.39` = `origin/latest` |
| **Branch** | `planning/portability-seam-map` (porcelain clean at capture) |
| **In scope** | `daemon/`, `scripts/`, `agents/`, `tools/`, `docs/`, `Makefile`, `pyproject.toml`, `uv.lock` |
| **Out of scope** | macOS/Windows code, any live lane's design, the host, releases |
| **Mutations** | **NONE** except this file and `inventories.md` in the same directory |

### Method

Three read-only lanes produced raw evidence (appended **verbatim** in
`.agents/shared/planning/portability-seam-map/inventories.md`), then the architect
synthesised this map and **independently re-verified** the load-bearing receipts by
reading the tree.

| Lane | Scope | State |
|---|---|---|
| **A** | lifecycle / containment / census / memory / boot-epoch | ✅ complete |
| **B** | shell substrate + tool vocabulary | ✅ complete |
| **C** | paths / temp / global platform-fork census / portable core / deps / Go | ✅ complete |

**Verification performed by the architect** (each receipt below was read directly in
the worktree at `db0c61521`): `docs/deployment.md` is the deployment document (136,634 B);
`scripts/systemd/ensemble-daemon.service:96-126`; `scripts/com.ensemble.prod.plist:95-141` (the plist is **141 lines**; `RunAtLoad` `:117-118`, `KeepAlive` `:120-125`, `ThrottleInterval` `:129-130`, `PATH` `:111-115`, log paths `:134-138`);
`scripts/com.ensemble.watchdog.plist:50-85`; `docs/deployment.md:317-345` (§4 mapping),
`:228-250` (topology), `:352-354`, `:584-611`, `:237`, `:1004`;
`daemon/services/boot_epoch.py:91-135`; `daemon/services/ram_guard/ceiling.py:40-55,165-200`;
`daemon/api.py:5540-5556`; `daemon/tools/access_memory.py:205-215`;
`daemon/services/workspace_guard.py:118-145`; `daemon/services/port_ownership.py:133-143`;
`daemon/services/ram_guard/platform/base.py:49-68@fix/ram-guard-tool-level:70600d6ac`
(the portable-principle passage — sub-ranges `:58-60` fence / `:61-62` macOS / `:63-64` Windows)
and `daemon/services/ram_guard/platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac`
(the non-Linux refusal) — **re-verified at the stamped commit in the closure pass** (the branch
tip `be24b733a` has since moved that refusal to `:157-169`; re-stamp on rebase); grep of `docs/deployment.md` for
`OOMPolicy` / `WatchdogSec` / `sd_notify` / `Type=notify` / `oom`.
**Two path corrections were made against the lane reports:** lane C cited
`release_pointer_check.py` without a directory — it is at
`daemon/services/release_pointer_check.py` (not `daemon/tools/`); lane A cited
`repository.py:64-81` for the stranded-classifier classes — they are in
`daemon/repositories/task/repository.py` (the `StrandedClassification` dataclass,
`:64-82`), not `job_queue/repository.py` (whose `:64-81` is a JSON-dialect
docstring). Both citations were corrected in this map.
**Two further refinements from lane B's evidence (architect's own verification):**
(a) lane B's C-6 said `BASHPID` is *always* the degrading `${BASHPID:-$$}` form — of the
**11** `BASHPID` lines — **9 use-lines + 2 comment lines** (`lib.sh:1985`, `launcher.sh:1517`) — **5** are (`scripts/upgrade/executor_family.sh:540,546,565,588,698`)
but **4 are bare `$BASHPID`** (`scripts/upgrade/lib.sh:1987,3855`; `launcher.sh:1519,1827`)
in tmp-name mangling — they degrade on bash 3.2 because `$BASHPID` is *unset* (expands
empty), not because of the idiom. The conclusion holds; the mechanism is uneven.
(b) `daemon/services/port_holder.py:5` is a **docstring** documenting the deliberate
absence of `ss`/`lsof` — so "no non-`/proc` arm" is a *design* choice, and the module
**degrades with a WARNING** (`:163`, `:176`), unlike `stdio_wrapper.py` which degrades
**silently** to `[]`.

### Revision log

| Round | Scope | What changed |
|---|---|---|
| **R1** | reviewer round 1 | 13 required fixes: the channel re-labelled **IN FLIGHT, NOT IN TREE** (R1); GAP-1 receipt re-pointed (R2); the retire-script path corrected (R3); the `/livez` handler re-pointed (R4); the "224 of 283" figure (R5); the **census method published** (R6); the watchdog-noun count (R7); the live-views group row (R8); the `[PLATFORM]` / `[REASONING]` convention (R9); the exec-summary overclaims (R10); the watcher's four file-watch sources (R11); the journal recipes (R12); Protocol sketches for B3/B5/B7/B9 (R13). |
| **S-1…S-5** | front-door addendum #3 | The **held-oracle boundary** (S-1); the **`CensusSource`** interface + the ownership/liveness separation (S-2); **blocking vs advisory** (S-3); the **three readings** of the reclaim ruling (S-4); the **separate macOS oracle lane** (S-5). |
| **R3** | reviewer round 3 (34 residuals) | The S-2 conflation removed in 4 places; the census **re-derived** (the `code` row corrected to 45/64,037/10.19 %); the per-group table **withdrawn** as unreproducible; the liveness-refusal citations re-pointed from `:441` (the *ownership* gate) to `:433`/`:437`/`:446`; the NOW table repaired; the exec summary put on the range mandate; the read path routed to §8.4; the present-tense claims about unbuilt machinery marked; `ProcCensusSnapshot` renamed off the colliding in-tree `ProcSnapshot`; the `S`-namespace disambiguated (**R-S1…R-S11**). |
| **A7–A11** | D2 lane ruling (job `90d5e723`) | The macOS oracle is **advisory-only-and-escalate** (A7); §8.4's recommendation **REVISED** with lineage (A8); `source_fidelity` as a **closed vocabulary** + the **UNKNOWN≠NONE** discipline (A9); the class-1 slice's missing enumeration path (A10); the **question** for the Emperor with four candidate oracles, **no recommendation** (A11). |
| **R4** | closure pass (2026-12-08, after approver iteration 002) | The fence defect repaired — B7's interface sketch, lost to a stray ```` ```python ```` + `\1` pair, is **restored from B7's own table** and B7/B8 render as prose again; the severed §6.1 D-2 row rejoined; the **regex-inserted `[PLATFORM]` marks removed from inside code spans, quotes and identifiers** (43 sites) and the eight marked column labels restored, with the §4 preamble restated truthfully; **§8.4 row (a) marked REFUTED** and the revised *reclaim-PATH* position stated as the map's position; the `/bin/sh` D4-fence "bashism" claim corrected (`dash -n` clean; runtime audit OPEN); the **hash-dialect rule (D4)** and the **macOS cleanup/retire story (D6)** added; branch receipts re-verified at the stamp (`base.py:49-68`); `commonpath` re-pointed to `doc_write.py`/`comment_edit.py`; the protection-script path corrected to `ensemble-promote` (pre-rename name omitted); per-platform privilege rows for B6/B7/B8; the three B2 commission-named inventory facts; the §2.3 macOS-P1 wording corrected to detect-and-escalate; §8.5/§8.6 reordered; §9's resolved item removed; appendix banners (code row 45/64,037/10.19 %; loose bound 114/222,056/35.33 % under `raw`; per-group WITHDRAWN; class-1 reconciliation; retire verdict `:446`; cwd `224 of 283`). |
| **R5** | closure pass (2026-12-08, after the D2 helper landed) | **The gate number reconciled: the executed gate is 18 enumerable-property checks, of which 12 are gating** — commit `8a9b760f2`'s subject line says "14 checks, 12 gating, all clean"; **the executed run is 18 and the §0 check list supersedes the subject wording** (the count in the gate-token line is the original brief's "14" and is left to the giter, who owns that line). **The D2 proc-census helper at `4235f2083` was READ, not grepped**, and the map reconciled against it: **MATCH** on the `CensusSource` interface, the closed `source_fidelity` vocabulary, the three-way clear-gate, the UNKNOWN≠NONE discipline, the macOS advisory-only ruling, and — **notably — this map's own D4 hash-dialect rule, which the landed pin satisfies (`python3`+`hashlib`, never a hash CLI)**; **DIVERGE** on four particulars — **two** capabilities not one (`CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`), `fd/*` walked (so §4 B4 S-1's "symmetric" blind spot is asymmetric on the privileged path), a **JSON receipt** not a proc-shaped snapshot dir, and all files under `scripts/protection/`. The LANDED-UNREAD markers are replaced by verified receipts. **The merge plan is recorded** (merge base `db0c61521`, two-sided, re-gate on the merged tree). |



> **"The front door"** — used throughout as the accountable human-facing entry point for
> escalations; it is the `ari` agent's role (`agents/ari/meta.json:4` — *traceable from
> the repo*). Where this map says "the front door measured / decided / ruled", it means a
> **front-door human or `ari` decision relayed into the commission** — and every such
> claim is **labelled as a measurement or a ruling**, with its recipe where one exists.

- **§1–§2** are the headline. If you read nothing else, read the executive summary,
  the stability-contract matrix (§2), **and §8.4 — the reclaim ruling, which is a NEW FACT
  discovered after the ruling and requires an owner decision — then §8.5 (the macOS oracle as a
  lane of its own) and §8.6 (the question for the Emperor).**
- **§3** answers "how much of the house is portable core today?" with numbers.
- **§4** is the adapter catalogue — one subsection per capability, each with an
  interface sketch, the Linux implementation **today**, the macOS and Windows
  equivalents, the privilege story per platform, and an honest verdict.
- **§6** is the **D-class** table: for each seam, the *concrete deployment artifact*
  that closes it without code, whether that closure is portable in principle, the code
  closure and its cost, and the **blast radius** — *which unit holds the privilege*.
- **§7** splits **now** from **later**, and for each *now*-item answers the one
  question that matters: **does today's landing lock in a Linux-only shape?**
- **§9** lists what could **not** be determined. It is not empty and it is not padding.
- Every coupling claim carries a `file:line`. Branch-relative receipts are stamped
  `<path>@fix/ram-guard-tool-level:70600d6ac` and **must be re-stamped after a rebase**
  (leader decision D1).
- **Interface "sketches" are small Python-Protocol-shaped pseudocode, not implementations.**

---

> ### 📌 STANDING CONSTRAINT FOR THE FRONT DOOR
>
> **Any mechanism landing now keeps its ACCOUNTING portable and puts platform-specific
> ENFORCEMENT behind an interface — no new Linux-only assumptions in the daemon's logic,
> no /proc or systemd dependency in a code path that a nest on another OS must run;
> the privilege is a property of the DEPLOYMENT (account / group / capability / unit),
> never of the code.**
>
> *Verbatim principle, from the in-flight branch:* *"enforce WITHOUT privilege … The
> privilege required is a property of the DEPLOYMENT (an account, a group, a service
> identity), never of the code. The interface is what travels; the mechanism behind it
> is per-platform."* — `daemon/services/ram_guard/platform/base.py:49-68@fix/ram-guard-tool-level:70600d6ac` (`:49-52` + `:66-68`)
> (leader decision D1 — this branch is the **cited reference shape** for the
> MemoryAccount / MemoryEnforcer split; it is **not** proposed for merge here and
> **not** redesigned here).

> ### 📌 DOCUMENT STATUS — CLOSURE PASS 2026-12-08 (O-1 / O-2 / O-3)
>
> **MECHANICAL VERIFICATION — `all clean (giter, 18 checks / 12 gating; gate tree = the tree of THIS commit)`.** This document carries **18 enumerable-property
> checks**; **12 are gating** and are run by **the giter lane, on the merged artifact**. The
> result placeholder above is filled by the final commit with *"all clean (giter, `<sha>`)"*
> **ONLY after the gate reports clean — it is NEVER pre-asserted.**
>
> **CONTENT CLOSURE PENDING.** The reviewer's closure pass and the approver's iteration 002 remain
> **queued against these files** and will **READ** them when the model pool frees. **A grep cannot
> settle a content claim.** The two content axes below are carried as
> **`single-author-unverified`** (O-2), and the follow-up-commit commitment stands (O-3).
>
> **⛔ The phrase "grep-verified closure" is BANNED in this document** — it names something that
> does not exist.
>
>
> **D2 RE-STAMP:** the D2 proc-census helper **landed on `origin/latest` at `4235f2083`** after
> this tree was gated — **and has since been READ (2026-12-08): verified receipts and four
> divergences in §4 B4.**
>
> **THE GATE NUMBER — 18 enumerable-property checks, of which 12 are gating.** *(The count in the
> gate-token line above is the ORIGINAL brief's "14", and commit `8a9b760f2`'s subject
> line says "14 checks, 12 gating, all clean". The **executed** gate is **18 checks / 12 gating** —
> this list and revision row **R5** supersede both wordings. The giter's executed run is
> authoritative and is re-run at re-gate; the list below is this document's enumeration of the
> properties it asserts.)*
>
> **The 12 GATING checks** — a violation blocks the merge: fence parity EVEN in `seam-map.md` ·
> fence parity EVEN in `inventories.md` · adjacent-to-backtick platform markers = 0 · table
> cell-count mismatches = 0 in `seam-map.md` · table cell-count mismatches = 0 in `inventories.md`
> · the gate-token line present exactly once and its placeholder occurring
> 0 times · the pre-rename protection-script path literal occurring 0 times · §9's numbered list
> continuous 1..N · §4's B8.x heading order (with B8.5a between B8.5 and B8.6) · §8's section order
> 8.1…8.6 · the doubled maintenance-path citation occurring 0 times (the literal is deliberately
> not quoted here, so the check counts it literally) · the two `single-author-unverified` axes
> present in BOTH §0 and §9.
>
> **The 6 INFORMATIONAL checks** — reported, not gating: the platform-marker total · both
> files' line counts · the BASHPID figure reading "9 use-lines + 2 comment lines" at every site ·
> the `single-author-unverified` occurrence count · the ADOPTED / ANSWERED decision-record markers
> present · the commit-subject-line reconciliation (R5).
>
> **SCOPE NOTE:** these counts exclude this list's own enumeration — where a check's own
> description would otherwise contain the literal it counts, the literal is de-quoted so the
> check stays literally true.

**THE TWO CONTENT AXES — `single-author-unverified` (O-2).** *"Not found by grep"* and
*"proven absent"* are **SEPARATE COLUMNS** and are never merged:

| # | Content axis (unchanged) | Status | Not found by grep | Proven absent |
|---|---|---|---|---|
| **(a)** | **D4-latent — the D4 teach into the sweeper artifact**: whether `agents/maintenancer/skills-template/lane-disk-sweep.md` actually carries the **D4 refusal rule** | `single-author-unverified` | **YES** — `grep -c 'D4'` on that file = **0** | **NO** — the file **DOES** carry a canonical refusal-clause scheme (`:32`, `:37-38`, `:43`, `:60-62`); whether the D4 rule is taught **under another name** requires a **READ**, not a grep |
| **(b)** | **The attestation deny-cap on the api path**: whether `ATTESTATION_RUN_DENY_CAP` is actually **installed on the api path** | `single-author-unverified` | **YES** — `grep -c 'ATTESTATION_RUN_DENY_CAP' daemon/api.py` = **0** (8 hits in `daemon/graph.py`: the class-var install `:5483`, the gate `:5908`) | **NO** — `daemon/config.py:971-973` states the cap is *"installed at boot by the daemon entry points"*, i.e. the install may run through `daemon/__main__.py` rather than literally inside `api.py`; **the install path was not traced** |

**In one plain sentence: two of the owner's decisions rest on unverified axes** — (a) and (b)
above are `single-author-unverified`, and any owner ruling that depends on them is made on that
basis.

> **NAMED COMMITMENT — THE FOLLOW-UP PATH (O-3).** **Owner:** the **leader lane**, with the
> **giter as the git lane**. **Trigger:** **any residual the closure pass finds.** **The fresh
> worktree comes from the giter — a NEW worktree, never the closed one.** **It lands ON TOP of the
> merged commit and NEVER replaces it.**

---

## 1. Executive summary

**The honest headline, per class.**

| Class | Verdict |
|---|---|
| **A. Portable core** | 🟢 **Strong.** **753–773** of 818 non-test `daemon/` files (**507,196–564,440 of 628,477 LOC, 80.70 %–89.81 %**) carry **zero** platform-API hits, depending on the filter (§3.1 — **quote the range, not a point value**). Claim path, boot pass, compaction, Memoir, POK: **0 hits** each. Two latent defects; the DB-dialect seam is **not** an OS seam. |
| **B. Platform adapters** | 🟡 **Nine capabilities (B1–B9); nine differ.** **Two are portable-as-is**: B6 (release pointer — on Linux **and** macOS) and B9 (boot identity). **Seven need an adapter**: B1, B2, B3, B4, B5, B7, B8. Of those seven, **B2 (process containment) is the only one not supported on Windows today** (it is a **REDESIGN, not a port**), and **B8's macOS leg is not supported** (no `launchctl` guard vocabulary, no flag table). |
| **C. Platform-only tooling** | 🔴 **The house is a bash+systemd house** — 16 `#!/bin/bash` + 3 `#!/usr/bin/env bash` + 1 `#!/bin/sh` (`disk_sweep_fence.sh` — **POSIX syntax, parses clean under `dash -n`**; the bash-only *runtime* audit is OPEN, §5) + 4 Python; **ZERO Windows arms anywhere**; 129 systemd-family and 47 launchd-family code lines. |
| **D. Deployment-level closures** | 🟢 **The strongest closure class** — but **only two of the four are in-tree or one edit away**: the **P1/P3 unit directives** are a config-only drop-in, and the **journald `SystemMaxUse`** knob exists (it was applied as a **HOST mutation on 2026-12-08**, not a repo mechanism). The **census helper unit** and the **RAM-guard transient-unit grant** are **PROPOSALS** — the grant has **no in-tree artifact at all**. Every one keeps privilege **out** of the daemon unit. |

**The seam spine is CONTAINMENT + DEPLOYMENT (S7/S8), not the path layer.** The path
layer is already ~90 % portable (every runtime root is env-override-first — lane C S1;
**recipe:** `grep -rn '/home/nea' --include='*.py' daemon/ | grep -vE ':[0-9]+: *#'` → **2 hits in 2 files**, both docstring lines (`daemon/plugin_subsystem/opendesign/lint.py:11`, `compose_brief.py:11`); before the comment filter the same grep prints **5 lines in 4 files** — the 3 filtered lines are `#` comments; lane C's **6** additionally counts one `.md`);
the coupling that matters lives in `ram_guard`, `bash_spawn_reaper`,
`boot_subprocess_sweep`, `resource_monitor`, `_systemctl_guard`, `upgrade_journal`,
and the systemd unit/timer descriptors — **10.19 %–19.30 % of LOC** (45–65 files, §3.1 — **quote the range, not a point value**), concentrated in the upgrade/upgrade-journal, process-tooling and maintenance modules (the reproducible concentration list is in §3.1; the per-GROUP table is **withdrawn** as unreproducible).

**What tonight's landings lock in — and what they do not.**

- ✅ **The RAM guard's ACCOUNTING lands portable.** `daemon/services/ram_guard/` imports
  **zero** Linux-only modules (only `os`/`signal`/`sys`); its single `sys.platform` gate is
  `ladder.py:195-196`, shared by boot and registration so it cannot drift
  (`daemon/api.py:5546`). The branch's `MemoryInfo` / `MemoryEnforcer` split already
  names the portable principle. **Nothing tonight locks a Linux-only shape into the
  accounting.**
- ⚠️ **The RAM guard is INERT off Linux** — `daemon/api.py:5547-5551` degrades the whole
  subsystem to disabled on a non-Linux platform. **A macOS production nest today has no
  memory ceiling at all** (lane C S7). This is the single largest macOS gap.
- ⚠️ **The retire census keeps its /proc dependency** — but the *file* census seam (ownership,
  KV) is portable. The live state is *"NOTHING CLASSIFIES RETIRE ON THIS HOST TODAY"*.

**S-2 (the two axes — front-door addendum #3).** The **LIVENESS** seam is the proc-shaped **`CensusSource`** snapshot consumed via
`PROC_ROOT` / `--proc-root` (§4 B4); the `--census FILE` / `ENSEMBLE_WT_CENSUS` seam is the
**OWNERSHIP (KV) axis** and is a DIFFERENT contract. The helper-unit closure keeps the
daemon portable **only if it implements `CensusSource`**.

- ❌ **Windows is a REDESIGN, not a port** (lane C S7). Under the production-nest ruling
  Windows is a *future* target, so this is acceptable — but the map must not pretend
  otherwise.

**Three findings from lane B that correct this map's first draft.**

1. **The macOS promote seam EXISTS and is a FULL PARALLEL SEAM** — the ceremony is **not**
   Linux-only. `supervision_classify` yields `LAUNCHD_MANAGED` (`scripts/upgrade/lib.sh:10095-10110`,
   `:10130-10135`); on Darwin `script`/`nohup` is **REFUSED fail-closed** (`:10023-10028`,
   `:10037-10039`); hand-back start = `_supervision_launchd_bootstrap` (`:9228-9270`);
   pre-flip stop = `_supervision_launchd_bootout` (`:7587-7680`); the executor **self-detaches
   into a transient one-shot LaunchAgent** (`promote.sh:177-192`; `lib.sh:8170-8300`). See §4 B8.8.
2. **The agent-facing shell is `/bin/sh` (dash), NOT bash** — `daemon/tools/bash.py:1516`
   `create_subprocess_shell` with **no `executable=` override** (0 hits) and no login shell.
   ⇒ **the bashism exposure is in the SCRIPTS the tool invokes, not in the tool's own grammar** (§4 B8.1).
3. **🔴 The deny/intent guard has NO `launchctl` vocabulary** — `launchctl` appears **0 times**
   in `daemon/tools/_systemctl_guard.py`, and `launchctl bootout` is a **MUTATING** operation.
   **The guard's read-only/mutating tables (`:202-560`) are the port site, not an allow-list** (§4 B8.2).

**macOS prior-art verdict.** A macOS production deployment **already exists and is
canonical** — `docs/deployment.md` ("One model, four deployments, two supervisors"), two
launchd plists, a notify-only watchdog, a Makefile install path, four rehearsals, and a
real production incident (`docs/incidents/2026-11-14-macos-launchd-handback-halt.md`).
**The macOS column in this map is a REVIEW of that document, not an invention.**
Its gaps are named in the document itself (GAP-1 `RestartPreventExitStatus`, GAP-2
`SuccessExitStatus=143`, GAP-3 no `TimeoutStopSec`), and this map adds a fourth:
**no OOM leg** (needs a supervisor component) and **no lane-death visibility**.

**🆕 NEW FACT REQUIRING A RULING (see §8.4).** The macOS **reclaim/retire** lane is a
**PERMANENT NO-OP** there (no `/proc` ⇒ `held=unknown(proc-census-unavailable)` ⇒
`verdict=REFUSE` at `scripts/maintenance/retire_stage_trees.sh:433`/`:437`/`:446` for
every non-keep tree) ⇒ **a macOS nest's disk is a ONE-WAY RATCHET**. **§8.4 puts three
readings to the owner and states the map's recommendation (revised — see §8.4).** This
is a scope **refinement** of the production-nest ruling, not an overturning of it.

**Top three decisions required now** (detail in §7):

1. **The stability contract (P1–P4), including a macOS supervisor component for OOM and
   a lane-death channel.** P1 is the least-covered property on **all three** platforms.
2. **RAM-guard accounting-vs-enforcement as an interface** (reusing the branch's
   `MemoryInfo`/`MemoryEnforcer` names) — with an explicit decision on the *fleet
   aggregate budget*, which **does not exist in tree at all** (`guard.py:364`).
3. **The retire-census closure as a named one-shot helper unit** — the **`CensusSource`**
   interface is the contract (§4 B4); the helper *materializes a `ProcCensusSnapshot`*, it does not
   write the ownership census file; the daemon must stay unprivileged.

---

## 2. THE SERVICE-LIFECYCLE STABILITY CONTRACT (TOP seam)

> **Ruling (front door, 2026-12-08):** macOS — right now — and Windows — in the future —
> is **NOT** a developer laptop. It runs at **service level, 24/7, with its own
> deployment**. The reason is **STABILITY**: the system needs a watchdog, auto-restart,
> OOM restart, and survival of a hardware reboot. **The service-lifecycle seam is now
> the TOP seam.** *(The stability features themselves need not be fully covered now.)*

### 2.1 The P1–P4 × platform matrix

**Legend:** 🟢 native · 🟡 incidental / partial · 🔴 **absent → supervisor component required**

| Property | Linux (systemd) | macOS (launchd) | Windows (SCM) |
|---|---|---|---|
| **P1** — a **WATCHDOG** that notices a breach or an **absence** | 🔴 **ABSENT.** No `WatchdogSec=`, no `Type=notify`, `sd_notify` unwired — **deferred by design** (`scripts/systemd/ensemble-daemon.service:77-79,122`; `docs/runbooks/systemd-adoption.md:683-686`). House substitutes: readiness composite (`daemon/services/readiness.py`), `/livez`+`/readyz` (`daemon/api.py:7509,7525`), boot sweeps (`daemon/services/boot_subprocess_sweep.py`, `maintenance_boot_sweep.py`) | 🟡 **PARTIAL — notify-only.** `scripts/com.ensemble.watchdog.plist` (`StartInterval=300`, no `KeepAlive`, `RunAtLoad=true`, logs → `data/watchdog.log` `:55-81`); `scripts/watchdog-watcher.sh` probes **`/livez` only** *as its HTTP probe*, alerts after 600 s absent, **never restarts, never signals** (`:6-15,404-407`). ⚠️ **Correction (review round 2): the watcher is NOT `/livez`-only overall** — it also runs **four daemon-independent FILE-WATCH alert sources** that execute **BEFORE** the `/livez` probe and **regardless of its outcome**: `check_burst_abort`, `check_journal_events`, `check_flipped_orphan`, `check_refusal_marker` (`scripts/watchdog-watcher.sh:632-635`; header `:629-631` — *"Daemon-independent sources run BEFORE the /livez probe and regardless of its outcome — they are the daemon-DOWN alert channel (ADR-025(b))"*). **"Never restarts, never signals" HOLDS and is load-bearing.** **launchd has no watchdog-notify.** | 🔴 **ABSENT.** SCM has no watchdog. Needs a **supervisor component**. |
| **P2** — auto-**RESTART** on crash | 🟢 **NATIVE.** `Restart=on-failure` + `RestartSec=10` + `RestartPreventExitStatus=78` (`scripts/systemd/ensemble-daemon.service:108-110`). Launcher backoff/burst beneath it: `CRASH_BACKOFF_BASE_S=10`, factor 2, cap 300; `BUDGET_MAX_CRASHES=5`/600 s (`launcher.sh:52-59`) | 🟢 **NATIVE.** `KeepAlive {SuccessfulExit=false, Crashed=true}` + `ThrottleInterval=10` (`scripts/com.ensemble.prod.plist:121-130`). Mapped 1:1 at `docs/deployment.md:326` | 🟡 **NATIVE, different shape** `[PLATFORM]`. SCM `SERVICE_FAILURE_ACTIONS` = restart-on-failure with delay + reset period. Failure-triggered, not OOM-triggered. |
| **P3** — restart on an **OOM event** | 🟡 **INCIDENTAL.** There is **no `OOMPolicy=` directive** in the unit (verified: `scripts/systemd/ensemble-daemon.service:104-125` carries no `OOMPolicy`, `MemoryMax`, `MemoryHigh`, `MemoryAccounting`, `Delegate`). `Restart=on-failure` **does** cover a kernel `oom-kill` (a failure *result*) — **and it is real**: 6 recorded kernel OOM deaths, each a *different* PID ⇒ the daemon demonstrably came back each time (`docs/runbooks/ram-guard-and-unit-bounds.md:146-159`). **But there is no memory cap**, so "OOM" means *the host killed us*, not *we were bounded*. | 🔴 **ABSENT — NO KERNEL OOM KILLER** `[PLATFORM]`. Requires a **SUPERVISOR COMPONENT** observing memory; the macOS `MemoryEnforcer` leg delivers the kill, `KeepAlive` restarts. **Not present in the plists.** | 🔴 **ABSENT — NO KERNEL OOM KILLER** `[PLATFORM]`. An allocation-failure crash → SCM recovery (a P2 leg). A Job Object memory limit is the **containment** leg, not an OOM-restart leg. |
| **P4** — auto-**START after a HARDWARE REBOOT** | 🟢 **NATIVE.** `WantedBy=multi-user.target` (`scripts/systemd/ensemble-daemon.service:125`) + `systemctl enable --now` (`scripts/upgrade/adopt-unit.sh:578`) | 🟡 **PARTIAL — per-user, not per-boot.** `RunAtLoad=true` starts the **job**, but a `LaunchAgent` under `gui/$(id -u)` loads at **login**, not boot. The deployment doc itself states the delta: *"gui agent logs in with the user … Single-operator Mac: equivalent in practice; no `Persistent=true` catch-up"* (`docs/deployment.md:335`). A root **`LaunchDaemon`** is the named Stage-2 path (`docs/deployment.md:237`: *"root LaunchDaemons snapshot/treecheck (+ optional R1 health timer) at Stage 2"*) — **not shipped**. | 🟢 **NATIVE.** `SERVICE_AUTO_START`. |
| **P1′** — distinguish **"daemon absent"** from **"lane dead"** | 🔴 **NOT COVERED.** `/livez` is a trivial event-loop probe (zero DB access, zero component checks — the handler at `daemon/api.py:7509-7523`; `:7484-7499` is the MCP kb mount + the `/` UI route, **not** the probe); a dead lane does not dim it. | 🔴 **NOT COVERED — MEASURED FALSE.** Both macOS supervisors are blind to lane death (see §2.4). | 🔴 **NOT COVERED.** |

**The literal process-level-vs-lane-level table (what each observer actually sees):**

| Level | What died | Process exit? | `/livez` | `launchd KeepAlive` / `Restart=on-failure` | Watchdog `com.ensemble.watchdog` | What notices it |
|---|---|---|---|---|---|---|
| **PROCESS** — the daemon itself | the whole daemon | **yes** (nonzero exit / signal) | 🔴 absent | 🟢 restarts it (P2) | 🟢 `/livez` absent >600 s ⇒ alert | both supervisors + the watchdog |
| **LANE** — one agent turn / graph task | one instance's in-process turn (e.g. `GraphRecursionError` → status `error`) | **no** — the daemon stays up | 🟢 green (trivial event-loop probe, `daemon/api.py:7509-7523`) | 🔴 idle — nothing exited, nothing to restart | 🔴 blind on the HTTP leg; its four file-watch sources fire only for their marker classes (`scripts/watchdog-watcher.sh:632-635`) | **nothing in-tree** — the lane-death channel is the durable install-tree channel (job `2dff6155`; §2.4 — in flight, not in tree) |

**Both readings of P3 (leader decision D2):**

- *Reading 1 — "restart after an OOM only."* Linux **satisfies this today, incidentally**,
  via `Restart=on-failure` with **no unit cap** — real, observed, 6 times. macOS and
  Windows **cannot satisfy it at all** (no kernel OOM killer) — the only way to *produce*
  an OOM event is for the supervisor to observe memory and kill.
- *Reading 2 — "bound the memory AND restart."* Linux needs **two** independent
  deployment-level things: a `MemoryMax=`/`OOMPolicy=` drop-in (config-only) **and** the
  restart. **The runbook's own arithmetic says no cap is feasible on this host at any
  `C`, any `R`** (`docs/runbooks/ram-guard-and-unit-bounds.md:238-239`) — so the cap is
  the open decision, not the restart. macOS/Windows need the **bound** delivered by the
  enforcer leg and the **restart** delivered by `KeepAlive` / SCM recovery.
  **The owner owns the cap decision.**

### 2.2 The macOS prior-art REVIEW

**The document under review: `docs/deployment.md`** (136,634 B, revision 4 dated
2026-11-10, commission `wi-52666630`). §4 (`:317-345`) is a **launchd ↔ systemd mapping
table** — the macOS column of this map *is* that table, extended.

**What the macOS path already gets right** (and this is the prior art the Emperor
suspected, confirmed):

1. **One supervisor model, not two.** The launcher stays the in-loop supervisor
   (exit-code map 0/75/78 + backoff + crash-burst budget); the OS supervisor adds only
   boot-start and restart-on-death (`docs/deployment.md:317-318`). This is a
   *deliberate, documented* design choice, not an accident.
2. **A correct P2 mapping** — `KeepAlive {SuccessfulExit=false, Crashed=true}` +
   `ThrottleInterval 10` ↔ `Restart=on-failure` + `RestartSec=10`
   (`docs/deployment.md:326`; `scripts/com.ensemble.prod.plist:121-130`).
3. **A correct stop contract** — `launchctl bootout` is the *only* correct stop; a bare
   SIGTERM re-engages `KeepAlive` (GAP-2, live-proven on demo).
4. **A watchdog that is explicitly NOT a restarter** — `docs/deployment.md:680`: *"probes
   `/livez` every 300 s and notifies … It **never restarts anything**."* This is the
   right instinct (it avoids the 2026-11-14 dual-supervisor race) but it is only half a
   watchdog — see §2.4.
5. **A real production deployment** — four rehearsals, a Makefile install path
   (`make install` → `make plist-install` → `~/Library/LaunchAgents/` →
   `launchctl bootstrap gui/$(id -u)`, `Makefile:358-379,426-455`), and a real incident
   (`docs/incidents/2026-11-14-macos-launchd-handback-halt.md`).
6. **A launchd-aware promote lane** — the promote already detects launchd
   automatically and does bootout → swap → bootstrap
   (`docs/deployment.md:584-611`). **⇒ the promote ceremony IS covered on macOS today.**

**The gaps — five, of which the deployment doc names three (GAP-4 and GAP-5 are this map's).**

| Gap | What is missing | Receipt | Consequence under the production-nest ruling |
|---|---|---|---|
| **GAP-1** | launchd has **no `RestartPreventExitStatus` analog** `[PLATFORM]`. Exit 78 (fatal refusal) re-execs every 10 s forever. The chosen mitigation was *observability*, not churn elimination — and **the refuse-marker + watchdog `last_exit=78` latch did not ship** | `docs/deployment.md:346-348` (the GAP-1 stanza) + the mapping row `:327` + the exit-code row `:343`; "did not ship" `:352-354`; unit-side `scripts/systemd/ensemble-daemon.service:110` | A config-refusal loop with **zero operator signal** on macOS. Needs a code-side latch (the daemon writes a refuse-marker the watchdog reads). **Decide now.** |
| **GAP-2** | launchd has **no `SuccessExitStatus=143` analog**. Exit 143 (graceful SIGTERM stop) is nonzero ⇒ `KeepAlive` re-engages | `docs/deployment.md:328`; `scripts/systemd/ensemble-daemon.service:111` | Operationally *handled* (the doc says "bootout, never SIGTERM") but it is a **semantic inversion** the deploy doc must state plainly. **Decide now** (documentation + code alignment). |
| **GAP-3** | launchd has **no `TimeoutStopSec`**. The stop budget is the launcher's `CHILD_STOP_WAIT_S=70` | `docs/deployment.md:329`; `scripts/systemd/ensemble-daemon.service:115` | ⚠️ The doc's own measurement is that the 70 s budget **never engaged** (SIGTERM → exit 143 in 1–2 s, 4 bootouts measured). Low risk today; **can wait**. |
| **GAP-4 (new, this map)** | **No OOM leg** `[PLATFORM]`. macOS has no kernel OOM killer; P3 needs a supervisor observing memory | §2.1 P3 row; `daemon/api.py:5547-5551` (guard inert off Linux) | **P3 has NO basis on macOS today.** A supervisor component is a **real design requirement** for a macOS nest. **Decide now** (the shape), even if the implementation can wait. |
| **GAP-5 (new, this map)** | **LaunchAgent ≠ per-boot.** `RunAtLoad` starts the job; a `gui/` LaunchAgent starts at **login** | `docs/deployment.md:335`; `:237` (Stage-2 LaunchDaemon) | P4 after a hardware reboot on a Mac is **weaker than the VM's**. **Decide now**: a `LaunchDaemon`, or auto-login, or an accepted weaker P4. |

### 2.3 Proving vs claiming — how a nest PROVES the four properties

"Proving" means: a gate that **cannot be mocked** — it must exercise the real service
manager, the real kernel, and the real process.

| Property | Gate that exists today | Mock-free? | What a macOS nest needs |
|---|---|---|---|
| **P1** | `tests/packs/watchdog_hold_test.sh` — but the privileged leg is **`systemd-run`/systemctl stubs**, gated behind `ENSEMBLE_WATCHDOG_PRIVILEGED_LEG=1` (`:29-31`). **There is no systemd watchdog to exercise.** | 🔴 **NO** | A launchd-exercising gate: `launchctl print` state assertions + a real `kill -9` of the launcher, observed by the extended watchdog. |
| **P2** | `docs/runbooks/upgrade-drills.md` DR-1 (tempfail → recovery) — an **operator-run drill, not CI-automated against real systemd** | 🟡 **operator drill** | Same shape under launchd: `launchctl kickstart`/`bootout` cycle, `runs`/`last exit code` assertions. |
| **P3** | `docs/runbooks/ram-guard-and-unit-bounds.md:146-159` — **6 real kernel OOM deaths**, each a different PID ⇒ the unit demonstrably restarted each time | 🟢 **YES — real, observed, not synthetic** | ❗ **No macOS equivalent is possible** (no kernel OOM killer). The macOS P3 proof must be **a supervisor-observed memory breach → kill → `KeepAlive` restart**, i.e. the RAM-guard's macOS enforcer leg becomes the proof vehicle. |
| **P4** | `test/packs/hard_reboot_drill_e2e_test.sh` (P0–P8: real systemd transient unit + real `kill -9` + fresh `systemd-run` restart) **and** `docs/runbooks/hard-reboot-recovery.md` §6 | 🟢 **YES — mock-free** | A real-Mac reboot drill (or a `LaunchDaemon` load-after-boot assertion). ⚠️ Expensive; a *simulated* "daemon absent at boot" assertion on the launchd job is the cheap proxy. |

**Native vs supervisor, per platform (the leader's question (ii) answered):**

| Property | Linux | macOS | Windows |
|---|---|---|---|
| **P1** | 🟢 native **if** `WatchdogSec=` + `Type=notify` are added (code `sd_notify` + one unit directive) | 🔴 **supervisor component** — a watchdog that **DETECTS and ESCALATES, never restarts**; restart authority stays with the service manager (`launchctl kickstart`) | 🔴 **supervisor component** |
| **P2** | 🟢 native | 🟢 native (`KeepAlive`) | 🟢 native (SCM recovery actions) |
| **P3** | 🟢 native **restart**; 🔴 **cap** is a separate deployment decision with its own arithmetic | 🔴 **supervisor component** (memory observer) | 🔴 **supervisor component** (memory observer) + Job Object limit for containment |
| **P4** | 🟢 native (`WantedBy=multi-user.target`) | 🔴 **needs a LaunchDaemon or auto-login** — `RunAtLoad` alone is login-scoped | 🟢 native (`SERVICE_AUTO_START`) |

**⇒ P1 is the least-covered property on all three platforms.** (Leader decision D3.)

### 2.4 ⚠️ THE LANE-DEATH DIMENSION — a rule this map must carry

> **A LANE DEATH MUST NEVER BE TURNED INTO A DAEMON EXIT.** That would crash-loop the
> nest and lose every *other* lane's work.

**The claim "launchd + the watchdog cover lane failures" is MEASURED FALSE.**

- `scripts/com.ensemble.prod.plist` — `KeepAlive {SuccessfulExit=false, Crashed=true}`.
  launchd re-engages **only when the launcher exits nonzero or crashes**. A lane's
  in-process error (GraphRecursionError → instance status `error`) causes **no process
  exit** ⇒ launchd is idle and stays idle.
- `scripts/com.ensemble.watchdog.plist` — `StartInterval=300`; its **HTTP** probe is
  **only `/livez`**, and it notifies only when the daemon has been absent >600 s
  (`scripts/watchdog-watcher.sh:7,90`); it **never restarts, never signals**. ⚠️ **But the
  watcher is NOT `/livez`-only overall** — it also runs **four daemon-independent
  FILE-WATCH alert sources** *before* the probe, regardless of its outcome:
  `check_burst_abort`, `check_journal_events`, `check_flipped_orphan`,
  `check_refusal_marker` (`scripts/watchdog-watcher.sh:632-635`). ⇒ **The §2.4 extension is
  therefore half-built already** — the channel-reader leg is what is missing, not the
  file-watch machinery. `/livez` is a trivial event-loop probe
  (the handler at `daemon/api.py:7509-7523`: *"zero database access, zero component checks"*) — **a dead
  lane does not dim it**.
- **⇒ Outside-facing failure on a macOS nest: daemon up, `/livez` green, watchdog silent,
  one lane silently dead.** ⚠️ **Front-door measurement observed in the journal on
  2026-12-08 — NOT independently re-verified by the architect; the figures below are
  front-door-measured, and no architect-verified `journalctl` recipe is printed here.** The daemon served through **both**
  occurrences (the unit exited only at 06:53:44Z, 09:51:42Z (OOM) and 01:32:49Z (promote)
  — nothing at 18:23:50Z or 03:56:01Z), and in one the parent's mission was **ABANDONED**
  (`worker_terminal_no_report`, 1116 s) — **the lane's work was lost with no
  announcement**. Linux surfacing exists only because the front door was already
  grepping the journal; **on macOS there is no systemd journal for an operator to read by
  accident.**

**THE CHANNEL IS NAMED, IN FLIGHT (job `2dff6155` — commission-sourced, no in-tree
record), NOT IN TREE.** Three facts, so that no macOS-nest builder can conclude lane
visibility is already covered:

1. **There is no budget-snapshot publisher in this tree.** `grep budget_snapshot|snapshot_publisher|publish_budget`
   over `daemon/` + `scripts/` ⇒ **0 hits** (verified).
2. **The only in-tree RAM-guard channel is `daemon/services/ram_guard_events.py`** — an
   **in-process event-bus emitter** with **explicit DROP semantics** (`ram_events_dropped`,
   `:51`, `:116-117`; *"a drop is never raised, never retried"*, `:57`). It is **not durable**
   and it is **not outside the daemon** — it dies with the daemon.
3. **`scripts/protection/ensemble-install-snapshot.service` is a DIFFERENT mechanism** — a
   root hardlink snapshot of the install tree, not a lane-visibility channel.

**What the commission describes** (RAM-guard lane job `2dff6155`): a **durable
budget-snapshot publisher on the INSTALL tree** — the observer lives **outside** the
daemon; the snapshot must survive the daemon's own death (**NOT** in a release dir —
retention deletes those; **NOT** in `/tmp`). The turn-budget lane rides **that same
channel** for its trip signal (told not to fork a second one).
**— per commission, lane in flight — no in-tree receipt.**

**⇒ The macOS lane-visibility surface is that durable channel. The macOS column's
answer to "with the daemon up and `/livez` green, what does an outside watcher read to
know a lane died?" is: the durable channel's lane-death records.**

| Question | Answer | Blast radius |
|---|---|---|
| **How is the channel consumed?** | **The existing `com.ensemble.watchdog` EXTENDED to read the channel** — *not* a separate observer, and **definitely not** "the watchdog restarts the daemon". | One extra reader inside the existing watcher script (`scripts/watchdog-watcher.sh`); the watcher keeps its **notify-only** character. The dual-supervisor hazard of the 2026-11-14 launchd hand-back incident is avoided because **restart authority flows through `launchctl kickstart` / the service manager, never a self-kill race with `KeepAlive`**. |
| **What is the restart authority?** | The **service manager** (`launchctl kickstart -k gui/$(id -u)/com.ensemble.prod`) — the same path the deploy doc already uses for restart (`docs/deployment.md:118`). **Never** a bare SIGTERM (GAP-2). | None beyond the existing operator path. |
| **Is the daemon exit ever the signal?** | **No.** A lane death publishes a record; the daemon stays up; the *lane* is what is re-driven. | **NONE** — this is the whole point of the rule. |

**Measured class (now-list item) — front-door measurement, observed in the journal over
6 days (NOT independently re-verified by the architect):** **11 occurrences / 11 distinct
instances (~2/day)** — a long turn whose every step is a distinct `(tool, args)` pair walks into
the LangGraph recursion ceiling (300) and dies opaquely; the house rule *"recursion_limit
must never be the only terminator"* is **UNENFORCED** for that class. A macOS nest hits
it at the same rate. The fix lands as a per-turn **STEP BUDGET** whose trip publishes to
the durable channel ⇒ **the RAM guard's channel + the turn-budget trip are ONE stability
surface, not two.** *Live corroboration: during this commission a wanderer lane died with
exactly that error (recursion limit 300); the current mitigation is revive-once-from-checkpoint.*

### 2.5 The P1–P4 baseline read out of `docs/deployment.md`

*Read directly from the document (verified by grep).*

| Property | Does `docs/deployment.md` specify it? | Receipt |
|---|---|---|
| **P1** | 🟡 **macOS only, notify-only.** The document specifies `com.ensemble.watchdog` as a `/livez` prober that **never restarts**. **The Linux side is not specified at all** — no `WatchdogSec`, no `sd_notify`, no `Type=notify` anywhere in the document; the unit template itself says *"NO WatchdogSec — deferred by design"* (`scripts/systemd/ensemble-daemon.service:122`). | `docs/deployment.md:126,191,352,680`; `scripts/systemd/ensemble-daemon.service:122` |
| **P2** | 🟢 **Both platforms specified and mapped.** | `docs/deployment.md:326` (mapping); `scripts/systemd/ensemble-daemon.service:108-110`; `scripts/com.ensemble.prod.plist:121-130` |
| **P3** | 🔴 **NOT SPECIFIED.** `grep -i 'oom' docs/deployment.md` returns **two hits, both irrelevant** (a "retry-doomed" boot wedge at `:837` and a "doom" word at `:841`). There is no `OOMPolicy` mention, no `MemoryMax` mention, and the unit carries none. **The deployment document is silent on OOM.** | `docs/deployment.md:837,841` (false positives); unit `scripts/systemd/ensemble-daemon.service:104-125` |
| **P4** | 🟡 **Linux specified; macOS specified as a weaker approximation.** The document maps `WantedBy=multi-user.target` → *"gui agent logs in with the user … equivalent in practice; no `Persistent=true` catch-up — missed timer windows during sleep are skipped"*, and names the Stage-2 root-LaunchDaemon path. | `docs/deployment.md:335`, `:237`; `scripts/systemd/ensemble-daemon.service:125`; `scripts/upgrade/adopt-unit.sh:578` |

**⇒ The deployment document currently specifies P2 fully, P4 partially, P1 for macOS only,
and P3 not at all.** Under the production-nest ruling, the document is the **baseline
the macOS leg is measured against** — and it is the **wrong shape** for the ruling: it
is a *deployment guide*, not a *stability contract*. The stability matrix in §2.1 is the
proposed addition.

---

## 3. A. PORTABLE CORE

### 3.1 The honest share — **re-derived under a published rule** (review round 3)

> **The census was re-derived from scratch (review rounds 2 and 3) because lane C published
> token NAMES only — no regexes, no word-boundary rules, no raw-vs-code-only filter — so
> the headline could not be reproduced.** The rule, the 20 family regexes and the filter
> trio are printed in full in `inventories.md` §"Census method — PUBLISHED". **Every
> number below is reproducible from that rule.**

| Bucket | Files | LOC | % |
|---|---:|---:|---:|
| Files with **≥1 platform-API hit** (STRICT) | **45 – 65** | **64,037 – 121,281** | **10.19 % – 19.30 %** |
| Files with **0 platform hits** | **753 – 773** | **507,196 – 564,440** | **80.70 % – 89.81 %** |
| **Total (non-test `daemon/`)** | **818** | **628,477** | 100 % |

**Arithmetic (made self-consistent in the closure pass):** clean LOC = *total − strict LOC* under
ONE total. This map's total is the `splitlines` count **628,477** (I §"Census method"); lane C's
total is the `wc -l` count **628,405** (I §C4) — a 72-LOC trailing-newline edge. Under this
map's total the low endpoint is **628,477 − 121,281 = 507,196**; lane C's appendix prints
**628,405 − 121,281 = 507,124** for the same strict set. The high endpoint is **628,477 − 64,037 =
564,440**. File counts are total-independent: 818 − 65 = 753 and 818 − 45 = 773.

**⚠️ THE HEADLINE IS METHOD-SENSITIVE — quote the RANGE, never a single number.**
The three filter readings of the SAME regex set (measured):

| Filter | What it does | Strict files | Strict LOC | Strict % | Clean % |
|---|---|---:|---:|---:|---:|
| `raw` | body as-is | **52** | **91,860** | **14.62 %** | 85.38 % |
| `comments` | `tokenize` drops COMMENT tokens | **50** | **86,317** | **13.73 %** | 86.27 % |
| `code` | `tokenize` drops COMMENT **and** AST-located **docstring** tokens | **45** | **64,037** | **10.19 %** | 89.81 % |
| *lane C's published* | *(its rule was never published)* | *65* | *121,281* | *19.30 %* | *80.70 %* |

> **Correction (review round 3):** the earlier `code` row published here (50 / 86,317 /
> 13.73 %) was **byte-identical to the `comments` row and was therefore WRONG** — the
> first docstring filter only caught *single-line* docstrings. The docstring filter is
> now **AST-based** (`ast.parse` → the first statement of every
> Module/FunctionDef/AsyncFunctionDef/ClassDef), which reproduces the reviewer's
> faithful re-run exactly: **45 files / 64,037 LOC / 10.19 %**.

**Per-family file counts — each row labelled with the filter that produced it** (the
per-family numbers are *filter-sensitive*; the three columns are printed so the
sensitivity is visible rather than hidden):

| Family | raw | comments | code |
|---|---:|---:|---:|
| `01-posix-modules` (fcntl/resource/pwd/grp/termios/pty/readline) | 7 | 7 | 7 |
| `02-posix-proc-api` (os.getuid…/setsid/killpg/fork) | 12 | 10 | 9 |
| `03-posix-signals` (SIGKILL/SIGHUP/SIGUSR\*) | 7 | 7 | 7 |
| `04-platform-probe` (sys.platform/platform.\*/os.uname) | 10 | 10 | 10 |
| `05-fs-paths` (`/proc/ /sys/ /dev/shm /tmp/ /run/ /etc/`) | 19 | 19 | 17 |
| `06-subproc-names` (quoted binary names) | 2 | 2 | 2 |
| `07-symlink` (os.symlink/readlink/link) | 7 | 7 | 7 |
| `08-open-flags` (O_NOFOLLOW/O_DIRECTORY/O_CLOEXEC) | 3 | 3 | 3 |
| `09-atomic-rename` (os.replace/os.rename) | 19 | 19 | 17 |
| `10-select-poll` / `11-unix-socket` / `12-rlimit` / `13-multiproc` | 0 | 0 | 0 |
| `14-exec-fork` (os.exec\*/os.fork) | 1 | 0 | 0 |
| `15-shutil-which` | 5 | 5 | 4 |
| `16-psutil` | 0 | 0 | 0 |
| `17-fcntl-lock` (flock/lockf) | 4 | 4 | 4 |
| `18-watchdog-lib` | 1 | 1 | 1 |
| `19-user-identity` | 0 | 0 | 0 |
| `20-disk-usage` (os.statvfs/shutil.disk_usage) | 1 | 1 | 1 |

**⚠️ The per-GROUP table is WITHDRAWN** (review round 3, residual 8). Lane C's group
membership (core-runtime / persistence / memory-compaction / MEMOIR / POK / live-views /
INFRA-TOOLS / other) **was never published**, so its file counts, LOC counts and
per-group hit shares **cannot be re-derived** — and an independent reconstruction
attempt produced **different** membership (160/13/8/5/35/6/69/522 files against lane C's
153/20/8/10/11/9/19/588). **Rather than publish numbers that the published rule cannot
reproduce, the table is withdrawn.** The reproducible statement of concentration is
below.

**Concentration — measured, reproducible (top hit-carrying files by LOC, `code` filter):**

| File | LOC |
|---|---:|
| `daemon/tools/upgrade_journal.py` | 7,344 |
| `daemon/tools/upgrade_tools.py` | 5,731 |
| `daemon/services/maintenance.py` | 4,485 |
| `daemon/services/upgrade_journal_sweep.py` | 4,078 |
| `daemon/routers/live_views.py` | 3,564 |
| `daemon/tools/filesystem.py` | 3,114 |
| `daemon/tools/proc_tools.py` | 2,937 |
| `daemon/services/bash_spawn_reaper.py` | 2,424 |
| `daemon/tools/inner_soul.py` | 2,187 |
| `daemon/tools/bash.py` | 2,073 |
| `daemon/plugin_subsystem/sync_runner.py` | 1,804 |
| `daemon/services/skill_deactivation.py` | 1,751 |

**⇒ The conclusion is INVARIANT across the whole 10.19 %–47.58 % band: the platform
coupling is a MINORITY of the daemon's code, and it is concentrated in the
upgrade/upgrade-journal, process-tooling and maintenance modules — not in the core
claim path, boot pass, compaction, Memoir or POK.**

**⚠️ The loose bound is a WATCHDOG-NOUN TRAP — do not quote it.** The token `watchdog`
appears in **72 files** (substring) / **66 files** (word-bounded), with **707 raw
substring hits** / **454 word-bounded hits**. The **loose bound** adds the noun files
**beyond the strict set**, measured under **ONE** filter (`raw`, so the strict LOC and
the noun delta are consistent): **+62 files / +130,196 LOC** ⇒ loose total
**114 files / 222,056 LOC / 35.33 %**. The **single real importer** is
`daemon/services/file_change_monitor.py:19-20` — confirmed under every filter.

### 3.2 What is portable-as-is (verified twice — regex census **and** an adversarial read lane)

| Subsystem | Files | OS hits | Verdict |
|---|---:|---:|---|
| **Claim path** (`job_processor.py`, `job_state_machine.py`, `repositories/job_queue/**`) | 13 | **0** | 🟢 **PORTABLE-AS-IS.** No POSIX-only env, no CWD-relative file reads, no process/fork code, no path assumptions. SQL is explicitly **dual-dialect**: `JSONBType` (`repositories/job_queue/models.py:18,365,568`), `_get_dialect_insert` (`repository.py:440-459`), `engine.dialect.name` branches (`repository.py:248,456,498`; `lock_repository.py:224-234`), `jsonb_build_object` vs `json_set` (`repository.py:463-507`). |
| **Boot pass** (`auto_continue_boot_pass.py`) | 1 | **0** | 🟢 **PORTABLE-AS-IS** except one latent defect (§3.3). Timing uses `time.monotonic()` throughout. |
| **Memory accounting / compaction** (9 modules) | 9 | 1 | 🟢 **PORTABLE-AS-IS.** The single hit is `context_tools.py:66 os.replace` — a *portable* API. All reads/writes use explicit `encoding="utf-8"` (`context_tools.py:65,97`; `context_injection.py:241,651,673,696,764`). |
| **Memoir** | 20 | **0** | 🟢 **OS-PORTABLE.** No `XDG_*`/`HOME`/`TMPDIR`/`TZ`/`SHELL`/`PWD`/`PATH` reads; `time.monotonic()` + `datetime.now(timezone.utc)`; fixed `ThreadPoolExecutor` worker counts (`memoir_embedding_worker.py:216`, `memoir_poignancy_worker.py:138`, `memoir_reflection_worker.py:70`). |
| **POK** | 8 | **0** | 🟢 **PORTABLE-AS-IS.** Env reads only (`pok_gate.py:363,403,2410`; `pok_gate_timeout_resolver.py:364,381,465`; `tools/pok.py:1863`); `time.monotonic()`; dual `sqlite_where`/`postgresql_where` constraints (`daemon/repositories/pok/models.py:303-304,539-540`); no filesystem writes. |
| **Checkpoint adapter + Postgres repos** | 154 | 4 (comments) | 🟢 `checkpoint_adapter.py` itself **0 hits**. |
| **Atomic writes** | ~15 modules | — | 🟢 **PORTABLE-AS-IS.** `write-tmp → fsync → os.replace` + `O_EXCL` used consistently (`context_tools.py:66`, `doc_write.py:218`, `comment_edit.py:216`, `view_write.py:494`, `inner_soul.py:522` (the **fsync** step; the atomic rename is `Path.replace` at `:531`), `skill_deactivation.py:681`, `vscode_server_manager.py:1224`, `ensemble_config.py:106`, `port_ownership.py:708,790`, `tmp_image_store.py:406`, `sync_runner.py:1637,1639,1652,1706`, `routers/workspace.py:289`, `upgrade_journal.py:1236`). `O_NOFOLLOW` (3 modules) is the only POSIX-only piece. |
| **Boot identity** | 1 | **0** | 🟢 **PORTABLE-AS-IS.** See §4 B9. |
| **Path roots** | — | — | 🟢 **ALREADY DONE.** Every runtime root is env-override-first (lane C S1). See §4 B7. |
| **Settings / env conventions** | — | — | 🟢 **Already an explicit contract.** `ManagedKeySpec.env_var` (`daemon/services/settings_service.py:287`) + tiered override (`:1100-1150`). `${VAR:-default}` is real **in Python** (`daemon/config.py:66-67`). `.env` parsing is **shell-only** (`launcher.sh:213`); Python uses pydantic-settings with `env_prefix=` and **no** `env_file=` — so `.env` never reaches Python directly. |

### 3.3 The two latent defects in the portable core

| # | Defect | Receipt | Severity | Portability note |
|---|---|---|---|---|
| **D-1** | `out_path.write_text(json.dumps(payload, indent=2, default=str))` **omits `encoding=`** ⇒ locale-dependent | `daemon/services/auto_continue_boot_pass.py:1432` | 🔴 | Latent only because `json.dumps` defaults `ensure_ascii=True`; on a Windows code page it would raise or mis-encode. **One-line fix.** |
| **D-2** | CWD-relative SQLite defaults `"./data/instances.db"` / `"./data/checkpoints.db"` with **no data_dir anchoring** | `daemon/ensemble_config.py:35-36` (consumed `daemon/persistence.py:620`) | 🟡 | A daemon started from the wrong cwd silently writes a **second `./data` tree**. Not an OS seam — a **CWD-discipline** seam (§4 B7). |

### 3.4 The DB-dialect seam is **NOT** an OS seam

The portable core is deliberately **dual-dialect**: `job_queue/repository.py:248,456,498`,
`daemon/repositories/memoir/models.py:40-45` (keeps the PG `tsv` generated column out of the SQLModel
metadata so SQLite boots), `daemon/repositories/pok/models.py:303-304,539-540`. Three subsystems carry
PG-only SQL **in their PG branch only**: `ANY($3::text[])`
(`checkpoint_adapter.py:1775,1815,1848,2050,2058`), `jsonb_each_text`/`jsonb_typeof`
(`:1966-1970`), `pg_total_relation_size`/`pg_relation_size`
(`checkpoint_prune.py:847-852`), and `ts_rank_cd` (`memoir/repository.py:598-601`, with a
SQLite BM25 branch at `:1420-1432`). SQLite has a **separate adapter path**
(`checkpoint_adapter.py:1582-1586`).
**⇒ This blocks "run on SQLite" (a Windows box without Postgres); it does not block
macOS.** Do not conflate it with the OS seam.

---

## 4. B. PLATFORM ADAPTERS

> **One defined interface per capability.** Each subsection carries: an interface sketch
> (small, Protocol-shaped pseudocode — **not** an implementation), the **Linux
> implementation today** with receipts, the **macOS equivalent**, the **Windows
> equivalent**, the **privilege story per platform**, and an honest **verdict**
> (*portable-as-is* / *needs adapter* / *not supported*).

> ### ⚠️ STANDING LABEL CONVENTION (review round 2, R9)
>
> **Every macOS/Windows cell in this map that is NOT a repo receipt now carries one of
> two marks, and a cell with no repo receipt is `[PLATFORM]` by default:**
>
> - **`[PLATFORM]`** = upstream platform semantics — launchd / SCM / Job-Object /
>   `setrlimit` documentation, or an upstream library's documented behaviour.
>   **Not verified in this repo** (read-only mandate; no macOS/Windows host was run).
> - **`[REASONING]`** = the architect's inference from this repo's own code.
>
> This convention previously appeared **only** in `inventories.md` (lane A's *"REASONING
> (platform semantics, not repo receipts)"*). It is now a **standing convention for every
> cell**: **every macOS/Windows cell that asserts a platform mechanism carries
> `[PLATFORM]`** (or `[REASONING]` where it is the architect's inference from this repo's
> own code), and **a cell with no repo receipt is `[PLATFORM]` by default**.
> **Correction (review round 3, residual 16): the earlier index over-claimed** — it named
> B2/B3/B5/B6/B7 as carrying marks when no cell in those subsections carried one, and it
> named two B4 statements (*"OpenProcess → `SeDebugPrivilege`"*, *"lsof … unprivileged"*)
> that were **absent from the document**, while **B4 had no Windows column at all**.
> **All three are fixed, with one honest caveat added in the closure pass.** The two B4
> statements are now **present**, and **B4 carries a Windows ROW** (the `LIVENESS on WINDOWS`
> row of its axes table) — not a column; round 3's "column" was an overstatement.
> **On the marks:** round 3 also claimed a "cell-by-cell mechanical sweep". That was FALSE —
> the marks had been inserted by a regex after platform keywords, which split 43 code spans,
> quoted strings and identifiers (a path became `systemd` + mark + `/journald.conf`; an
> identifier became `_supervision_launchd` + mark + `_detect`) and turned eight table column
> labels into the word *macOS* followed by the mark. The closure pass removed every such
> insertion and restored the original text; the mark now stands only as a SEPARATE token on a
> genuine platform-semantics claim. **The convention is therefore applied by hand and
> unevenly:** a macOS/Windows cell with a repo receipt carries no mark; a cell asserting
> launchd / SCM / Job-Object / `setrlimit` semantics carries `[PLATFORM]` where it was placed
> deliberately, and `[REASONING]` where it is an inference from this repo's code. A cell with
> no receipt and no mark is `[PLATFORM]` **by default** (the rule below) — it is NOT verified.
---

### B1. Service lifecycle / stability contract

**Short — the full treatment is §2.** Interface sketch only:

```python
class ServiceLifecycle(Protocol):
    def notify(self, state: str) -> None: ...          # P1: "I am alive" heartbeat
    def ready(self) -> bool: ...                        # P1: readiness composite
    def request_restart(self, reason: str) -> None: ... # P2/P3: via the SERVICE MANAGER, never self-kill
    def memory_pressure(self) -> float | None: ...      # P3: observer input for the OOM definition
```

| Platform | Implementation today | Privilege | Verdict |
|---|---|---|---|
| **Linux** | systemd unit `scripts/systemd/ensemble-daemon.service` (a **template**, spliced by `scripts/upgrade/adopt-unit.sh:401-419`, torn-substitution guard `:413`). `Restart=on-failure`/`RestartSec=10`/`RestartPreventExitStatus=78`/`SuccessExitStatus=143`/`KillMode=mixed`/`TimeoutStopSec=90`/`StandardOutput=journal`/`Environment=MALLOC_ARENA_MAX=2`/`WantedBy=multi-user.target` (`:104-125`). **No `WatchdogSec`, no `OOMPolicy`, no `Delegate`, no `MemoryMax`.** | The unit is **root-owned 0600**; `User=__USER__` ⇒ the daemon **never runs as root** by default (`adopt-unit.sh:295`). `systemctl show` is the unprivileged read. | **needs adapter** (P1: `sd_notify` + one directive; P3 cap: drop-in only) |
| **macOS** | `scripts/com.ensemble.prod.plist` (`RunAtLoad=true`, `KeepAlive{SuccessfulExit=false,Crashed=true}`, `ThrottleInterval=10`, explicit `PATH` `:95-141`) + `scripts/com.ensemble.watchdog.plist` (`StartInterval=300`, no `KeepAlive` `:50-85`) + `scripts/watchdog-watcher.sh`. Installed via `Makefile:358-379,426-455`. | **None.** LaunchAgent runs as the operator uid; `launchctl bootstrap gui/$(id -u)`. A root `LaunchDaemon` (Stage 2) would need root install. | **needs adapter** (P1 lane-death channel; P3 supervisor component; P4 LaunchDaemon-or-auto-login) |
| **Windows** | **None.** No `winsw`/`nssm`/`.wxs` artifact anywhere in the tree (lane C S8) — **greenfield**. | Service account (LocalService / a dedicated user) at install; **no watchdog** ⇒ supervisor component. | **not supported** (future target) |

**Verdict: needs adapter on all three; the Linux adapter is a *unit directive* away
except for P1, which needs code.**

---

### B2. Process containment — `MemoryAccount` vs `MemoryEnforcer`

> **The signature seam.** The branch `fix/ram-guard-tool-level:70600d6ac` is the **cited
> reference shape** (leader decision D1) — it already names `MemoryInfo` +
> `MemoryEnforcer` and states the portable principle. **Reuse its names; do not
> redesign it.** Its receipts are **branch-relative** and must be re-stamped after a
> rebase.

```python
# --- names reused from the branch (do not rename) -------------------------
class MemoryInfo(Protocol):
    def available_bytes(self) -> int | None: ...   # None => UNKNOWN => core falls back to the FLOOR

class MemoryEnforcer(Protocol):
    name: str
    def probe(self) -> Capability: ...
    def arm(self, request: ArmRequest, budget_bytes: int) -> ArmedExecution: ...
    def usage(self, handle: ArmedExecution) -> UsageBytes: ...
    def terminate(self, handle: ArmedExecution, *, force: bool) -> bool: ...
    def classify(self, handle: ArmedExecution, exit_code: int) -> ExitClass: ...
    def release(self, handle: ArmedExecution) -> None: ...

# --- the split the commission asks for ------------------------------------
class MemoryAccount(Protocol):
    """ACCOUNTING — portable, decision-free, no privilege."""
    def fleet_budget(self) -> int | None: ...        # ← DOES NOT EXIST IN TREE (guard.py:364)
    def per_execution_ceiling(self) -> int: ...      # ← IN TREE (ceiling.py:196-199)
    def usage_of(self, handle: ArmedExecution) -> int: ...
```

**Why the split matters (the defect it fixes):** in tree, *every concurrent execution
gets the same resolved ceiling* (`daemon/services/ram_guard/guard.py:364`); **the sum is
unbounded** — **there is no fleet-wide aggregate budget anywhere in the tree**. The
branch's `budget.py` is the fix and names the defect
(`daemon/services/ram_guard/budget.py:8-14@fix/ram-guard-tool-level:70600d6ac`).
`resource_limit_policy` is **empty by design** in v1
(`daemon/models/resource_monitor.py:41`).

| Aspect | Linux today | macOS equivalent | Windows equivalent |
|---|---|---|---|
| **Accounting source** | `/proc/meminfo` → **`MemTotal`** (`ram_guard/ceiling.py:72-92`); effective total = `min(MemTotal, cgroup_limit)` (`ceiling.py:171-193`); ceiling = `max(64 MiB, 70 %)` floored, never upper-clamped (`ceiling.py:196-199`, ratio `:45`, floor `:48`); 3072 MiB fallback + exactly one WARN, never raises (`ceiling.py:51,226-235`); resolved **once** at `RamGuard.__init__` (`guard.py:202-211`) | The branch **reverses** to `MemAvailable` and says why: *"MemTotal … is the machine's WORST case"* (`platform/memory_info.py:8-10@fix/ram-guard-tool-level:70600d6ac`). macOS `sysctl hw.memsize` + `vm_stat` gives the same two numbers `[PLATFORM]`. **The branch's `MemoryInfo` is the adapter shape.** | Same via `psutil`/`NtQuerySystemInformation`-equivalent; the branch has **no** Windows `memory_info` implementation. |
| **Enforcement mechanism** | **NOTHING IN TREE.** Zero `subprocess`, zero `systemd-run`, zero `MemoryMax`, zero `setrlimit` in the package. Kill delivery = **`os.killpg`**: SIGTERM (`ram_guard/ladder.py:627`) → grace (`:640-641`) → rescan (`:644-646`) → SIGKILL (`:649`); `killpg(pgid, 0)` is a liveness probe (`:499`). **Not** a pid kill, **not** a cgroup kill ⇒ *the documented three-layer protection has only its inner layer built* (`docs/runbooks/ram-guard-and-unit-bounds.md:177-180`) | **`RLIMIT_AS` enforced by the PARENT** — no privilege at all `[PLATFORM]` (`platform/base.py:61-62@fix/ram-guard-tool-level:70600d6ac`). `RLIMIT_RSS` is advisory. | **A Job Object owned by the CREATING process** — no elevation `[PLATFORM]` (`platform/base.py:63-64@fix/ram-guard-tool-level:70600d6ac`). `JOB_OBJECT_LIMIT_JOB_MEMORY` + `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. |
| **Process-group semantics — INVENTORY facts (commission-named; stated as inventory, no recommendation attached)** | **Process-group kills WORK.** The kill is delivered to a **pgid**, not a pid: the daemon's own group is resolved with `os.getpgid(os.getpid())` (`ram_guard/ladder.py:252`), `os.killpg(pgid, 0)` is the liveness probe (`:499`), and `os.killpg(pgid, SIGTERM)` / `SIGKILL` deliver (`:627`, `:649`); a child gets its own group through `start_new_session=True` at the spawn (`daemon/tools/bash.py:1416-1418`, gated `sys.platform != "win32"`). | **Process-group kills WORK the same way** `[PLATFORM]` — `setpgid`/`killpg` are POSIX and present on macOS, so `os.getpgid`/`os.killpg` resolve and signal a group exactly as on Linux. What macOS lacks is the **cgroup membership closure** (the row above), not the group kill. | **NO POSIX process groups** `[PLATFORM]` — no `setpgid`/`killpg`, no pgid. A **tree kill** is a **Job Object** (`TerminateJobObject`) or `taskkill /T`; `CREATE_NEW_PROCESS_GROUP` only routes console ctrl events to a group — it is **not** a kill domain `[PLATFORM]`. **And no `/proc`** `[PLATFORM]` ⇒ the Linux census-and-kill shape has no Windows equivalent (a REDESIGN, §8.3). |
| **Branch state** | `platform/linux_cgroup.py` (sibling-transient-service), `linux_proc.py` (+`by_sid`), `linux_tracked.py`, `__init__.py#resolve_enforcer` | 🔴 **NOT IMPLEMENTED.** `resolve_enforcer` **REFUSES** non-Linux: `name != "Linux"` ⇒ `(None, Capability(available=False, reason=…))` (`platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac` — verified at the stamped commit; the branch tip `be24b733a` has this refusal at `:157-169`, re-stamp on rebase) | 🔴 **NOT IMPLEMENTED** — same refusal path. |
| **Privilege story** | **Deployment, not code.** The daemon's own service account is authorized to mint a transient unit on the **system** bus (the account/group authorization; the exact polkit rule is not readable to an unprivileged observer, so the daemon depends on its **effect**, not its text) (`platform/base.py:49-52@fix/ram-guard-tool-level:70600d6ac` + `:66-68`). The daemon **never runs as root**; the unit it runs under needs **no** `Delegate=`, **no** `MemoryMax=` — those are the operator's decisions and the unit is fenced (`platform/base.py:58-60@fix/ram-guard-tool-level:70600d6ac`). The payload must be pinned to the daemon's uid/gid (the default is **root**). | **None.** `RLIMIT_AS` is inherited by the child; no capability, no root, no account `[PLATFORM]`. | **None.** The creating process owns the Job Object `[PLATFORM]`. |
| **The escape** | 🟡 **`setsid` escapee.** Documented: `ram_guard/tree_reader.py:129-146` — `descendant_only_pids` are *"the `setsid` escapee shape: MEASURED but counted in `members_unreachable`, never in `members_killable`"*. Tested: `tests/tools/test_auto_kill_integration.py:1821-1831` (*"`killpg` cannot reach a setsid escapee"*), `:1837-1911`, `:1918-1970`. **Closed by the bash spawn reaper's env-stamp sweep, NOT by the RAM guard.** | `os.setsid` works the same way ⇒ **the same escape exists.** macOS has no cgroup `[PLATFORM]` to close it ⇒ the macOS enforcer needs the **per-pid kill** leg (`by_sid` + env-stamp), not just `RLIMIT_AS`. | Job Objects close the escape **completely** (the tree is in the Job). |
| **Fleet aggregate budget** | 🔴 **DOES NOT EXIST IN TREE** (`guard.py:364`) | Same | Same |
| **Boot-time gate** | `platform_supported()` in `ram_guard/ladder.py:195-196`, shared by boot and registration so they cannot drift (`daemon/api.py:5546`). Off-Linux ⇒ the **whole guard is inert**: `daemon/api.py:5547-5551` degrades the subsystem to disabled. | **n/a (Linux-only concept)** — macOS/Windows `[PLATFORM]` have no `platform_supported` gate today; their legs would be selected by their own `resolve_*` registries | **n/a (Linux-only concept)** |

**Verdict: needs adapter.** *Accounting* is portable-as-is **once** it is behind
`MemoryInfo`; *enforcement* needs three implementations. **Today the enforcement leg is
Linux-only and the other two are unimplemented** — the seam interface exists, the
mechanisms do not.

---

### B3. Host-memory accounting

```python
class HostMemorySource(Protocol):          # the shape the branch already names `MemoryInfo`
    def available_bytes(self) -> int | None: ...   # None => UNKNOWN => the core falls back to the FLOOR
    def total_bytes(self) -> int | None: ...
    def effective_limit_bytes(self) -> int | None: ...   # cgroup limit / Job Object limit
```

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Source** | `/proc/meminfo` → `MemTotal` (`ram_guard/ceiling.py:72-92`) | `sysctl hw.memsize` (+ `vm_stat` for free pages) `[PLATFORM]`; the branch's `MemoryInfo` (`platform/memory_info.py:8-10@fix/ram-guard-tool-level:70600d6ac`) | `psutil.virtual_memory()` / `NtQuerySystemInformation` `[PLATFORM]` |
| **Correction the branch makes** | **The branch switches `MemTotal` → `MemAvailable`**, because `MemTotal` is *"the machine's WORST case"* (`platform/memory_info.py:8-10@…`). **In tree today it is `MemTotal`.** | same | same |
| **cgroup limit** | `min(MemTotal, cgroup_limit)` (`ceiling.py:171-193`); source is `"cgroup"` when the limit bounds (`ceiling.py:190`) | **no cgroups** `[PLATFORM]` ⇒ the effective total is the host total | Job Object limit is the analogue (and is a *containment* limit, not a *host* limit) `[PLATFORM]` |
| **Fallback** | 3072 MiB + exactly one WARN, never raises (`ceiling.py:51,226-235`); `None` ⇒ fail-closed to the floor | same | same |
| **Privilege** | **NONE** — the daemon's uid already reads these files | NONE | NONE |
| **Verdict** | **needs adapter** (the `MemoryInfo` seam) | needs adapter | needs adapter |

**Blast radius: NONE — all inside the daemon process; the daemon unit itself.**

---

### B4. Process / file census — **`CensusSource`**

> **S-2 (front door): the seam name is `CensusSource`.** The D2 deployment lane has been
> instructed to use this name. **Do NOT name `--census FILE` / `ENSEMBLE_WT_CENSUS` as the
> liveness seam** — that is the **OWNERSHIP axis** (KV rows). This correction supersedes
> lane A's suggestion that the helper emit a census file "into the `--census FILE` seam",
> which **conflates the two axes**.

```python
# The ONE interface both documents must cite.
#
# A9 (D2 lane): `source_fidelity` is a CLOSED VOCABULARY — exactly two admissible
# values, `blocking` | `advisory`. No other value is admissible. The reclaim lane
# asserts ALL THREE of:
#     complete(rows=N)  AND  source_fidelity == "blocking"  AND  the census is NOT STALE
# A stale census is an UNPROVEN census. The staleness predicate is D2-OWNED-OPEN
# (the D2 lane has not published one) — this map does NOT invent one.

# A9: the UNKNOWN != NONE discipline, carried at EVERY level.
Member = Literal["known", "unknown", "absent"]   # "unknown" != "absent"

@dataclass(frozen=True)
class ProcCensusSnapshot:
    rows: list[ProcRow]          # pid, cwd, exe, cmdline, start_time
    # start_time acquisition: Linux = /proc/<pid>/stat field 22 (disk_reclaim_eligibility.py:1848);
    # macOS = `ps -o lstart= -p PID` (the idiom already used at daemon/tools/service_spawner.py:342-349)
    # — on macOS it is OPTIONAL CORROBORATION, not a 4th required member (three members suffice;
    # a missing start_time there must read as member_state="absent", never as "unknown" occupancy).
    visibility: Literal["full", "partial", "unavailable"]
    unreadable_members: int
    platform: str
    producer: str
    # --- A9 additions ---
    source_fidelity: Literal["blocking", "advisory"]   # CLOSED vocabulary
    member_state: dict[str, Member]   # per-pid-member: known | unknown | absent
    stale: bool | None                 # predicate is D2-OWNED-OPEN

class CensusSource(Protocol):
    # The LIVENESS axis.  The OWNERSHIP axis is a separate, already-portable KV reader.
    def read(self) -> ProcCensusSnapshot: ...
```

> ### 🔴 A7 — THE macOS ORACLE IS **ADVISORY-ONLY-AND-ESCALATE**, NEVER THE BLOCKING AXIS
> *(D2 lane ruling, job `90d5e723`. Stated from the seam side so the two documents agree.)*
>
> **The reason — a fidelity argument, not a convenience:** a holder whose path is open as
> a **non-CWD file descriptor** is **invisible to `lsof -d cwd`**. A macOS oracle of that
> shape can therefore **MISS A LIVE HOLDER** ⇒ freeing something alive — the
> **double-writer hazard**. The Linux `/proc` oracle does not have this hole: it reads the
> member set it declares.
>
> **⇒ ONLY the Linux `/proc` oracle (the privileged helper) MAY be `blocking`.**
> A macOS oracle is at best **`advisory`** ⇒ its census asserts **"occupancy NOT proven"**,
> never "no holder found".
>
> **⇒ The escalation path (the same fail-closed lane as helper-absent / sha-drift /
> incomplete):** the reclaim lane **REFUSES to retire** and **SURFACES TO THE OPERATOR** —
> `scripts/maintenance/retire_stage_trees.sh:433` (`held=unknown(proc-census-unavailable)`),
> `:437` (`proc_reason()`), verdict `:446` (`verdict = "REFUSE" if reasons else "RETIRE"`);
> refusal vocabulary `:285-437`. **The reclaim lane NEVER clears.** **WHO receives it:** the
> operator via the durable install-tree channel (job `2dff6155` — **IN FLIGHT, NOT IN
> TREE**); **the front door / operator triages.**
>
> **⇒ THE MEASURED CONSEQUENCE (not inferred):** a macOS nest's retire lane is
> **PERMANENTLY A NO-OP** unless an oracle with **PROVEN-EQUIVALENT FIDELITY** exists.
>
> **⇒ The UNKNOWN ≠ NONE DISCIPLINE (A9), stated at every level:**
> *"occupancy not proven" ≠ "no holder found"* · *an unreadable member ≠ an absent member*
> · *a missing census ≠ an empty census*. This is the **same house disease** as the
> frozen-at-birth blindness and the phantom blockers — **an absence wearing the shape of a
> clean reading.** The receipt must therefore distinguish **UNKNOWN from NONE** at
> **per-pid-member**, **per-source** and **per-run** levels (`member_state`,
> `source_fidelity`, `visibility`).

> ⇒ **VERIFIED-BY-READ (2026-12-08, `4235f2083`).** The **COMPLETENESS STAMP is now PRESENT** in
> the landed helper — as receipt fields `complete` / `occupancy_status` (`"proven"|"unproven"`)
> / `holders_known` / `rows` (`ensemble-proc-census.py:97-105`, `:1516-1517`) — **but as a JSON
> receipt, not as the proc-shaped snapshot-dir artefact this passage describes** (DIVERGENCE 3;
> full verdict below). The original text is preserved below for provenance.

**The transport is a PROC-SHAPED SNAPSHOT** consumed via `PROC_ROOT` / `--proc-root`
(`scripts/maintenance/retire_stage_trees.sh:97` and `:110` — ⚠️ **`:110` is a TEST SEAM
ONLY today**; `scripts/upgrade/lib.sh:12090 ENSEMBLE_RETENTION_PROC_ROOT`).
⚠️ **PROPOSED, NOT PRESENT:** the **COMPLETENESS STAMP** is **not in the tree** — today
the completeness is derived **in-process** at
`scripts/maintenance/disk_reclaim_eligibility.py:1859-1865` (`visibility="full"|"partial"`).
The stamp is part of the **proposed** `CensusSource` contract, not an existing artefact.

**The consumer contract is UNCHANGED:** `complete == (visibility == "full")`; anything
else ⇒ **REFUSE, never clear** (`scripts/maintenance/retire_stage_trees.sh:326-331`,
`:433` (held=unknown), `:437` (proc_reason), verdict `:446`; `scripts/maintenance/disk_reclaim_eligibility.py:1250-1258`, `:1383-1392`).

**The two axes are ORTHOGONAL and BOTH fail-closed** — closing one does not close the other.

| Axis | Source | Portable? | Consumer refusal |
|---|---|---|---|
| **OWNERSHIP** (KV) | `ENSEMBLE_WT_CENSUS` / `--census FILE` (`scripts/maintenance/retire_stage_trees.sh:96,109,282-293`); consumed at `scripts/maintenance/disk_reclaim_eligibility.py:1395,1383,1244-1258` | 🟢 **YES** — DB + JSON, no OS dependency | missing/empty ⇒ `OWNERSHIP_UNKNOWN` ⇒ **REFUSE** |
| **LIVENESS** (proc-shaped) | `CensusSource` → `ProcCensusSnapshot` via `PROC_ROOT` / `--proc-root` | 🔴 **NO** — the producer is platform-bound; the **interface** is portable | `visibility != "full"` ⇒ `held=unknown(...)` ⇒ **REFUSE** — and, per A7, the macOS `[PLATFORM]` oracle is `advisory`-only: it can never clear, it can only escalate |
| **LIVENESS on WINDOWS** | 🔴 **No `/proc`, no unprivileged equivalent.** `psutil` over `NtQuerySystemInformation` gives pid/cmdline; **another user's** processes need **elevation** (`OpenProcess` → `SeDebugPrivilege`) `[PLATFORM]`; **cwd/exe of arbitrary pids has NO unprivileged Windows equivalent** `[PLATFORM]`. ⇒ the Windows leg of B4 is a **REDESIGN**, not a port | 🔴 **NO** | as above |

> ⇒ **VERIFIED-BY-READ (2026-12-08, `4235f2083`) — the D2 proc-census helper has been READ, not
> grepped.** Files read at that sha: `scripts/protection/ensemble-proc-census.service` (`:1-332`),
> `scripts/protection/ensemble-proc-census.py` (`:1-1664` — `FIDELITY_VALUES` `:232-234`,
> `CensusSource` `:352`, `select_census_source()` `:382`, `list_fds()` `:659`,
> `LinuxProcCensusSource` `:924`, `MacosCensusSource` `:957`, `DEFAULT_TTL_S` `:269`),
> `scripts/protection/ensemble-proc-census.env` (`:1-41`), `ensemble-proc-census.sha256` (`:1`),
> `40-ensemble-proc-census.rules` (`:1-66`).
>
> **VERDICT: MATCH on the contract — DIVERGE on four particulars.**
>
> **MATCHES (receipts):** the named interface **`CensusSource`** (`:352`) — the script itself says
> *"kept as a named function per the seam map"* (`:403`, `:408`); **`source_fidelity` is a CLOSED
> VOCABULARY of EXACTLY `"blocking" | "advisory"`** (`:232-234`), **enforced in code** — a source
> declaring a third value is REFUSED (`:392-398`); the **three-way clear-gate** — *"the reclaim lane
> asserts BOTH `complete(rows=N)` AND `source_fidelity == "blocking"`"* (`:183-184`) **plus** the
> staleness TTL (`:269`, refuse check `census-stale` `:1437-1442`); the **UNKNOWN≠NONE discipline** —
> `occupancy_status` `"proven"|"unproven"` + `holders_known` (`:97-105`); the **macOS
> advisory-only-and-escalate** ruling — `MacosCensusSource` **refuses**, never samples (`:957-994`);
> and — **notably — this map's own D4 hash-dialect rule is SATISFIED as landed**: the pin is
> verified by **`python3` + `hashlib`, never a platform hash CLI** (`:289`, `:245-260`), with a
> non-circular verifier self-check that fails closed on exit 78 (`:290`).
>
> **🔴 DIVERGENCE 1 — TWO capabilities, not one.** This map said *"Capability: `CAP_SYS_PTRACE`*
> (minimal)"*. The landed unit grants **`CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`**
> (`AmbientCapabilities=` / `CapabilityBoundingSet=` `:307-308`), for a documented need:
> `listdir /proc/<pid>/fd` is `0500` owned by the TARGET uid, and `os.stat`/`os.statvfs` reach
> candidates behind `/home/nea`'s `0700` directories (`:127-135`). It is deliberately
> **`CAP_DAC_READ_SEARCH`, NOT `CAP_DAC_OVERRIDE`** (which would also grant write/truncate).
> ⇒ **the map's "one minimal capability" claim is SUPERSEDED.**
>
> **🔴 DIVERGENCE 2 — the helper walks `fd/*`, so §4 B4 S-1's "symmetric" blind spot is now
> ASYMMETRIC on the privileged path.** `list_fds()` (`:659-690`) readlinks **every**
> `/proc/<pid>/fd/N`, and the receipt carries `fd_count` / `fd_unreadable` / `fd_vanished` /
> `fd_special` / `fd_other` / `fd_dir_unreadable` (`:857-859`). S-1's statement — that the blind
> spot *"an open fd on the path that is neither cwd nor exe nor in the cmdline"* is *"SYMMETRIC
> across Linux and macOS TODAY"* — remains TRUE of the **in-tree unprivileged** census
> (`disk_reclaim_eligibility.py`), but the **landed privileged helper CLOSES it on Linux**.
> ⇒ **§8.6 property 1 (COMPLETENESS) is MET on Linux by the landed helper**, and the
> Linux↔macOS asymmetry is now REAL for the privileged path.
>
> **🔴 DIVERGENCE 3 — the output is a JSON RECEIPT, not a proc-shaped snapshot dir.** This map said
> the helper *"materializes a proc-shaped SNAPSHOT (dir + completeness stamp) consumed by the
> unprivileged retire lane via `PROC_ROOT` / `--proc-root`"*. The landed helper emits **ONE
> structured JSON receipt** (`:73-82`) to stdout (→ journal) AND `/run/ensemble-proc-census/`
> (tmpfs `RuntimeDirectory`, `RuntimeDirectoryPreserve=yes`), with the reclaim lane pointed at
> `/home/nea/.local/state/ensemble/proc-census.json` (`.env`). It does **NOT** consume
> `PROC_ROOT`/`--proc-root` — that seam belongs to the EXISTING unprivileged census
> (`retire_stage_trees.sh:97,110`). ⇒ **the map's transport description is SUPERSEDED.** The
> completeness **stamp** this map called *"PROPOSED, NOT PRESENT"* is now **PRESENT** — as receipt
> fields (`complete`, `occupancy_status`, `holders_known`, `rows`), not as a snapshot-dir artefact.
>
> **🔴 DIVERGENCE 4 — paths.** This map named `scripts/maintenance/ensemble-proc-census.py` and
> said *"No such unit exists today: `scripts/systemd/` …"*. The landed shape puts **everything under
> `scripts/protection/`** — `ensemble-proc-census.service`, `ensemble-proc-census.py`,
> `ensemble-proc-census-verify.py`, `ensemble-proc-census.sha256`, `ensemble-proc-census.env`,
> `40-ensemble-proc-census.rules` (host paths `/etc/systemd/system/…` and
> `/usr/local/lib/ensemble/…`). **Nothing landed under `scripts/systemd/` or
> `scripts/maintenance/`.** The original text is preserved below for provenance.

**Linux implementation — ⚠️ PROPOSED, NOT BUILT.** The helper is an **IMPLEMENTATION of
the interface, never the interface**. The named unit `ensemble-proc-census.service` —
root `Type=oneshot`, `CAP_SYS_PTRACE` — would materialize the **snapshot dir + the stamp**,
and the **unprivileged** retire lane would then run with `PROC_ROOT=<snapshot>`.
**No such unit exists today:** `scripts/systemd/` contains only `ensemble-daemon.service`
(plus the two `scripts/protection/*.service` oneshots). The D2 lane is building it.

**macOS seam (documented; TO BE COMMISSIONED — not built by this map):**
`ps -axo pid=` → per-pid `lsof -a -p PID -d cwd` (**cwd**), `lsof -a -p PID -d txt` or
`ps -o comm=` (**exe**), `ps -o command=` (**cmdline**) — **three members; the Linux oracle
reads the same three PLUS `stat` → `start_time`** (`disk_reclaim_eligibility.py:1848`) — four on
Linux, three on macOS, where `start_time` is **optional corroboration** (`ps -o lstart= -p PID`, the
idiom already used at `daemon/tools/service_spawner.py:342-349`). Cross-uid reads need root;
without it `visibility="partial"` ⇒ **REFUSE**.

> **S-1 — THE HELD ORACLE'S BOUNDARY, BOTH PLATFORMS, IN ONE PLACE.**
>
> The Linux census does **NOT** see *"any open fd pointing at the path"*. It reads
> `cmdline` (`:1811`), `cwd`+`exe` via readlink (`:1831-1834`) and `stat` (`:1848`) at
> `scripts/maintenance/disk_reclaim_eligibility.py`; the retention probe reads
> `cwd`/`exe`/`root`/`cmdline` at `scripts/upgrade/lib.sh:12044-12080`. The only walker of **another
> process's** `fd/*` is `daemon/services/port_holder.py:87-101` and it is **LISTENER
> ATTRIBUTION, not the census** (the `fd` readers at
> `daemon/services/resource_monitor/proc_readers.py:698-703` (`/proc/self/fd`) and
> `:542-549` (`/dev/fd`) are **self-scoped**).
> ⇒ **The blind spot "an open fd on the path that is neither cwd nor exe nor in the
> cmdline" is SYMMETRIC across Linux and macOS TODAY.** The real asymmetries are:

| Axis | Linux | macOS |
|---|---|---|
| **(i) COMPLETENESS SEMANTICS** | `os.listdir("/proc")` **is** a complete pid enumeration; a per-link readlink failure is caught (`unreadable_cwd` `:1837-1841` ⇒ `visibility="partial"` ⇒ **REFUSE**) | `ps -axo pid=` enumerates all pids, but a **cross-uid `cwd`/`exe` is UNREADABLE without root** ⇒ unreadable ⇒ `visibility="partial"` ⇒ **REFUSE** `[PLATFORM]` |
| **(ii) PRIVILEGE SHAPE** | a **named one-shot unit** with `CAP_SYS_PTRACE` — a narrow, auditable grant | **root-or-nothing** (a sudoers-scoped `/usr/sbin/lsof` + `ps` for a named script, or a root LaunchDaemon) — **no capability model to narrow it** `[PLATFORM]` |
| **(iii) COST** | per-pid `readlink` — cheap; the census is one walk | per-pid `lsof` — **measure**; retire runs off the hot path so seconds are acceptable, but **any LIVE sampler needs a cheaper probe** (≈300 pids × ~50 ms ≈ 15 s at a nest's real pid count) |

> **If fd-level parity is ever required, BOTH platforms widen** (Linux `fd/*` via the
> helper; macOS `lsof -p PID` all fds) — **a scope decision, not a default.**

> **S-3 — BLOCKING OR ADVISORY?** Under **A7** a macOS oracle is **`advisory` on current
> evidence**; it could become the **BLOCKING** axis **only if an oracle of proven-equivalent
> fidelity reaches `visibility="full"` for every pid** (coverage of all three members, with
> `start_time` as corroboration;
> completeness of the enumeration; cost at the nest's real pid count). **Recommendation:
> if it cannot reach "full" for every holder class, the macOS reclaim lane ESCALATES
> rather than clears** — it refuses with `held=unknown(proc-census-unavailable)`
> (`scripts/maintenance/retire_stage_trees.sh:433`) and **publishes an ESCALATION RECORD
> to the durable install-tree channel** ⚠️ **PROPOSED — `grep -c escalat scripts/maintenance/retire_stage_trees.sh`
> = 0; no escalation publisher exists in that script today** (job `2dff6155` — **IN FLIGHT,
> NOT IN TREE**;
> shared with the turn-budget trip) ⇒ the macOS observer/watchdog surfaces it to the
> operator (**notify-only, never a daemon restart**) ⇒ the operator reclaims by the named
> skill procedure (`agents/giter/skills-template/worktree-reclaim.md`; `reclaim-archive`
> is a **protected PATH + skill procedure, not a script**) **or** a macOS reclaim lane is
> commissioned. **Receiver:** the nest's operator via the durable channel + a board
> pointer; **the front door triages.** ⚠️ **THE RECEIVER LEG TERMINATES IN A GUI-SESSION
> SINK.** Delivery is `scripts/watchdog-watcher.sh:_notify()` (`:384-401`), whose default is
> `osascript display notification`, with a log-only fallback *"WARN: osascript notification
> failed (headless host?)"*. **For a 24/7 service nest this is the SAME headless assumption
> N-4 / P4 flags** — a `gui/` LaunchAgent session may not exist at all. ⇒ **The escalation
> sink MUST be headless-safe** (the durable install-tree channel + a file sink), **never a
> GUI notification**.

**Verdict: needs adapter** — the liveness axis needs a `CensusSource` producer per
platform; the ownership axis and the `ProcCensusSnapshot` transport are **portable-as-is**.

> ### 🔴 A10 — THE CLASS-1 SLICE HAS NO SANCTIONED ENUMERATION PATH
>
> `/tmp/shakedown-fleet-*` — **973 dirs / 1,851,035,648 B** *(front-door measurement, NOT
> independently re-verified by the architect)*. The **registration fence is the SOLE
> AUTHORITY for `/tmp` and REFUSES BY CONSTRUCTION** ⇒ **for that class the reclaim path
> DOES NOT EXIST YET — on macOS too, and on Linux.**
> *(Class defined at `scripts/maintenance/disk_class_budget.py` — the class
> `shakedown-fleet-tmp`; the fixture mint is
> `tests/unit/test_instance_read_shakedown_defects.py:788` with cleanup at `:795-804`.)*
> **This map names the gap and proposes NO mechanism.**

### B5. Log retention

```python
class LogRetention(Protocol):
    def usage_bytes(self) -> int | None: ...        # platform-native log usage
    def budget_bytes(self) -> int | None: ...
    def reclaim(self, target_bytes: int) -> int: ...  # returns bytes reclaimed
```

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Mechanism** | 🔴 **There is NO journald-retention code in the daemon or scripts. The absence is the finding.** Only an *advisory* budget entry: `scripts/maintenance/disk_class_budget.py:287-300` — `journald-vacuum-keep-1GiB`, measured 4,664,066,048 B over `/var/log/journal` (2026-12-05), `journalctl --disk-usage` 3.7 G (`:295`); `guard="none — outside every fence class"` (`:291`); `needs="one-time step — set SystemMaxUse=1G in /etc/systemd/journald.conf and restart systemd-journald; until then the 1 GiB budget is NOT enforced"` (`:292`); `executability=NEEDS_ONE_TIME_STEP` | unified logging (`log show`/`log stream`) + **newsyslog** rotation `[PLATFORM]` | **Event Log** (`wevtutil`, log size + retention config) `[PLATFORM]` |
| **Privilege** | **journald config only — root on the host, no daemon unit, no daemon privilege** | root for `/etc/newsyslog.conf` `[PLATFORM]` | admin for Event Log config `[PLATFORM]` |
| **Verdict** | **needs adapter** (a `LogRetention` reading platform-native usage + a reclaim action) — but the cost is **LOW** because the path is advisory-only today | needs adapter | needs adapter |

---

### B6. "Current release" pointer

> **Correction to the original hypothesis — the `current` symlink is NOT a macOS
> problem.** `scripts/upgrade/lib.sh:7283-7301` **already dispatches `uname -s`**:
> `mv -h -f` (BSD/macOS) vs `mv -T -f` (GNU/Linux). macOS is FINE.

```python
class ReleasePointer(Protocol):
    def current(self) -> str | None: ...        # read the pointer
    def flip(self, version: str) -> None: ...    # atomic pointer swap
    def is_drifted(self) -> bool: ...            # pointer vs releases/state.json
```

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Pointer** | `releases/<ver>` — a **relative symlink** (`scripts/upgrade/lib.sh:7308-7315`) | 🟢 **identical** — relative symlinks work `[PLATFORM]`; the `mv -h` vs `mv -T` dispatch already handles the BSD difference | 🔴 **the symlink is the problem.** `daemon/services/release_pointer_check.py:118-125` assumes `is_symlink()`/`os.readlink`. Windows `[PLATFORM]` symlinks need Developer Mode or `SeCreateSymbolicLinkPrivilege`; **directory JUNCTIONS (`mkLink /J`) do not** ⇒ the pointer can be a junction — **or** the pointer becomes a file (a pointer-file redesign) |
| **State contract** | 🟢 `releases/state.json` — a clean JSON contract (`lib.sh:1530-1545`: `current`/`previous`/`in_flight`/`rollback_window_count`/`cooldown_until`/`quarantined`/`history`) — **the LIVE PROD journal** (scope note: §7.2 O-4) | 🟢 identical | 🟢 identical |
| **Drift behaviour** | **Non-blocking by design** — warning token `release-pointer-drift` (`daemon/services/release_pointer_check.py:45`); it does **not** stop a drift | identical | identical |
| **Blast radius** | The release/rollback machinery is the house's **crown jewel**; a bad flip is unrecoverable | — | — |
| **Privilege** (per platform) | **NONE** — a symlink flip inside the operator-owned `releases/` tree (`lib.sh:7308-7315`); no unit, no capability, no elevation | **NONE** — the same `mv -h -f` flip under the operator uid; `launchctl` plays no part (`lib.sh:7296`) | **NONE for a junction** — `mkLink /J` needs no privilege `[PLATFORM]`; a *real* symlink would need Developer Mode or `SeCreateSymbolicLinkPrivilege` `[PLATFORM]` (§6.2) |
| **Verdict** | 🟢 **portable-as-is (across all three platforms)** for the *read* side; **needs adapter** on Windows `[PLATFORM]` | **portable-as-is** | **needs adapter** (junction or pointer-file) |

**⇒ Under the production-nest ruling the release pointer does NOT move from "can wait"
on the macOS side — it is already portable. Only the Windows leg is open, and Windows is
a future target.**

> **Filled by lane B (§B6 of the inventory).** The release/promote shell primitives beyond
> the pointer flip:

| Primitive | Sites (code lines) | Portable? |
|---|---|---|
| `stat -c` ↔ `stat -f` | **inside** uname dispatch: `lib.sh:4364` / `:12232`; **ladder**: `executor_family.sh:632/:634`; **UNCONDITIONAL / CHAINED**: `pointer-alias-repair.sh:78,86,113`; `scripts/protection/ensemble-promote:129-130` (`stat -c '%A'` / `'%U'`) | 🟡 **4 unconditional GNU-only sites** |
| `date -j` debt | `lib.sh:519-545` `_cooldown_until_iso` (two-arm); `lib.sh:961-973` `_iso_to_epoch`; `launcher.sh:618-627,2301-2315,4174-4179` | 🟢 **CLOSED** |
| `shasum` vs `sha256sum` | 🔴 **bidirectional** — see §4 B8.5 and the **hash-dialect rule** (§4 B8.5a) | 🔴 |
| `readlink -f` | `scripts/maintenance/retire_stage_trees.sh:121`; `scripts/protection/ensemble-promote:101` (the code avoids it elsewhere: `lib.sh:984-985` `_canon_dir`) | 🟡 **2 sites** |
| `timeout` | **AVOIDED** in the ceremony core by `_run_bounded` (`lib.sh:6680-6760`, *"Why NOT GNU timeout(1)"*) and `_js_run_bounded` (`launcher.sh:3199+`); used **unconditionally** in `disk_sweep_fence.sh:840,862,1087` (fail-closed when absent — `:865-873`, `:1080-1086`) and `security-audit/mirror-refresh.sh` | 🟡 |
| `flock` | `boot_smoke.sh:231` (`flock -x 9`), `protection/ensemble-install-snapshot.sh:64` (`flock -n 9`) — **both Linux-only**; the ceremony uses **mkdir-CAS** | 🔴 **2 sites** |
| `setsid` | `boot_smoke.sh:478`; Python `upgrade_journal.py:6479-6489` (`start_new_session=True` ≡ setsid) | 🟡 |
| `mv -h` / `-T` | `lib.sh:7296-7310`; `launcher.sh:3472-3489`; `pointer-alias-repair.sh:92-95` | 🟢 **dispatched** |
| `lsof` | `lib.sh:7023,8734,8738,9438,9778-9790` (`lsof -ti:$PORT -sTCP:LISTEN`); `stop-ensemble.sh:498,552,701,759`; `deploy.sh:209,221,438` | 🟡 present on both; **absent in minimal containers** |
| `getent` / `dscl` | `install-dir-guard.sh:551` (getent) → `:554` (dscl) → `:557` (`/home/<u>`) | 🟢 **3-way ladder** |
| `nohup` | `lib.sh:9506`; `deploy.sh:387,393` (fresh-install unsupervised) | 🟡 |
| `id -u` | `lib.sh:7519` (launchd `[PLATFORM]` domain `gui/$(id -u)`), `:8179`; `watchdog-watcher.sh:336` | 🟢 POSIX-ish |
| **locks in the ceremony** | **`flock` is ABSENT** from `scripts/maintenance/` (0) and from the ceremony path (`lib.sh:71`, `executor_family.sh:473,604` are comments saying NOT used); real locks are **mkdir-CAS**: `executor_family.sh:492-495,538-545` (ln CAS steal), `:614` (`kill -0`), `launcher.sh:3170`, `upgrade_tools.py:5628-5640` | 🟢 **portable** |
| **release layout** | `releases/<ver>/{ensemble-prod, agents/, frontend/dist/, launcher.sh, config.yaml, scripts/upgrade/*, daemon/plugin_subsystem/}` + provenance sidecars (`stage.sh:5-40`, `:685`, `:360-363`) | 🟢 **plain directories + symlinks** |
| **`state.json` schema** | `lib.sh:1527-1555`: `current` / `previous` / `in_flight` / `rollback_window_count` / `cooldown_until` / `quarantined[]` / `history[]`. **`previous` is a JOURNAL FIELD, not a symlink.** Retention `RETENTION_KEEP=3` (`lib.sh:422`) — **the LIVE PROD journal** (scope note: §7.2 O-4) | 🟢 **pure JSON** |
| **`current` + the second alias** | `atomic_flip` (`lib.sh:7293-7310`) → `ln -sfn "releases/$ver" "$INSTALL_DIR/current.new.$$"` (`:7308`) → `mv -h -f` / `mv -T -f`. Launcher carries a **byte-identical standalone twin** `_js_flip_current` (`launcher.sh:3467-3489`). A **SECOND alias `releases/current` is ceremony-owned**: `lib.sh:7326`, maintenance `:7320-7365`, repair CLI `pointer-alias-repair.sh` | 🟢 **macOS `[PLATFORM]` fine; Windows-only problem** |
| **bare `readlink` (no `-f`)** | reads use bare `readlink`: `lib.sh:4728,6240,7348,7373,12129,12132,12153,12750`; `rollback.sh:85`; `launcher.sh:4537,5039,5580` | 🟢 portable |
| **PyInstaller** | `ensemble.spec:132-152` — **ONE-FILE EXE**; `console=True` (`:146`), `upx=True` (`:142`), `runtime_tmpdir=None` (`:144`), `runtime_hooks=['rthook_tiktoken.py','rthook_ssl.py']` (`:114`), `binaries=[]` (`:8`), `hiddenimports=` (`:42-113`), `excludes=` (`:115-123`). **NO Linux-only artifact; NO arch gate** (0 hits for `uname -m` / `uname -p` / `dpkg --print-architecture`). Built **per-host, never cross-built** (`stage.sh:272`) | 🟡 **per-OS build, not per-OS code** |
| **frontend** | Node toolchain (`npm install && npm run build`, `Makefile:201-203`) → `frontend/dist/frontend/browser/`; stage refuses a UI-less release (`stage.sh:351-354`) | 🟢 portable |

**Verdict: portable-as-is on Linux and macOS** — the pointer flip is dispatched, the
journal is pure JSON, the layout is plain directories. **Windows needs the junction /
pointer-file adapter** (§4 B6 main table).

---

### B7. Scratch root + paths

```python
class PathRoots(Protocol):
    def data_root(self) -> Path: ...      # Linux today: ENSEMBLE_DATA_DIR / DATA_DIR -> ./data
    def config_path(self) -> Path: ...    # macOS: identical — the default is CWD-relative, not home-derived
    def archive_root(self) -> Path: ...   # Windows: identical — but NO resolver exists on ANY platform
# privilege: NONE — every root is env-override-first; the only privileged surfaces are the
#              archive root (NO resolver today) and the macOS home ladder (own user, no privilege)
# verdict:    needs adapter (small) — ~90 % portable already; the §4 B7 table below is the receipt
```

**Mostly filled by lane C. The path layer is the house's best-behaved seam.**

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Runtime roots** | 🟢 **Env-override-first, already portable.** `ENSEMBLE_DATA_DIR`/`DATA_DIR` → `./data` (`daemon/api.py:947-951`); `ENSEMBLE_CONFIG` → `./config.yaml` (`daemon/config.py:9570`); `INSTALL_DIR`/`UP_TARGET` (`scripts/upgrade/lib.sh:989-1031`); `ENSEMBLE_SELF_ENV`/`INSTALL_DIR` (`daemon/tools/upgrade_tools.py:394,407-440`); `DAEMON_LOG_DIR` (`daemon/logging_setup.py:81`); `PERSISTENCE_DB_PATH` (`daemon/config.py:1337`) | 🟢 identical — **the defaults are CWD-relative, not home-derived** | 🟢 identical, **except** the `Path.home()`-derived sites and the `os.getuid()` fallback |
| **The structural rule** | 🟢 **There is NO `Path.home()` default in the core config chain** — every root is env-override → CWD/script-location default. **Portability rests on CWD DISCIPLINE** (`launcher.sh:6102 cd $INSTALL_DIR`; `dev.sh:13-16 cd SCRIPT_DIR`). `Makefile:11-16,22` keeps `INSTALL_DIR` **EMPTY BY DEFAULT** (*"INERT BY DEFAULT, incident 2026-11-09"*) and refuses rather than guess — **a portability-positive precedent** | 🟢 — but `/tmp` → `/private/tmp` (symlink) `[PLATFORM]` means a **registered root ≠ a realpath** | 🟡 — no `/tmp`; `%TEMP%`/`GetTempPath` |
| **Archive root** | 🔴 **NO RESOLVER** (`RECLAIM_ARCHIVE`/`ARCHIVE_ROOT` = 0 hits repo-wide). The binding is **PROSE** in agent skill templates: literal `/home/nea/reclaim-archive` at `scripts/maintenance/disk_sweep_fence.sh:657-660` | 🔴 same — no resolver | 🔴 same |
| **Scratch root** | 🟢 `ENSEMBLE_PYTEST_SCRATCH_ROOT` already env-overridable — **but it is a TEST-HARNESS seam**: root `conftest.py:57-59` (`SCRATCH_ROOT_ENV`) and `:88-93` (`_scratch_root()`). 🔴 **`tests/conftest.py` does NOT read it** (0 hits; the cited `tests/conftest.py:50` is wrong) | 🟢 identical | 🟢 identical |
| **Temp on the runtime write path** | 🟡 **13 daemon modules** reach temp via `tempfile.gettempdir()`, so the **literal `/tmp` census UNDERCOUNTS**. Durable-artifact case: `daemon/services/context_tools.py:36` + `daemon/tools/knowledge_tools.py:537,625` → `<gettempdir()>/ensemble/context/<key>` — **NO TTL/cleanup** | 🟢 `gettempdir()` is portable **by definition** | 🟢 `gettempdir()` → `%TEMP%` |
| **The one POSIX-absolute runtime write** | 🔴 `daemon/services/port_ownership.py:142` → `Path(f"/tmp/ensemble-port-claims-{os.getuid()}")` — precedence `ENSEMBLE_PORT_CLAIMS_DIR` (`:135-137`) → `XDG_RUNTIME_DIR` (`:138-141`) → `/tmp/…` (`:142`). **TWO SEAMS IN ONE LINE: a POSIX path AND `os.getuid()`** (absent on Windows → `AttributeError`) | 🟡 the path is POSIX; `os.getuid()` **exists** on macOS `[PLATFORM]` ⇒ only the path needs changing | 🔴 **both** — path *and* `os.getuid()` |
| **Containment checks** | 🟢 **The house ALREADY OWNS a macOS/Windows-aware helper**: `_normed_contains` (`daemon/services/workspace_guard.py:121-131`, using `os.path.normcase`), and the temp allowlist already lists **`/tmp` AND `/private/tmp` AND `/var/tmp`** (`:136-138`) plus a Windows `SystemDrive`/`TEMP`/`TMP` branch (`:139+`). Also `daemon/tools/prompt_artifacts.py:223-233` (normcase + `relative_to`). Landed under `feature/windows-path-fix`, 2026-05-16 (`.agents/tester/LESSONS/windows-path-testing.md`) — **the gap is ADOPTION, not invention** | 🟢 — but `os.path.normcase` is a **no-op on Linux**, so macOS/Windows behaviour is only exercised on those hosts | 🔴 same |
| **🔴 A LIVE DEFECT IN THE PORTABLE CORE** | `daemon/tools/access_memory.py:210` — `str(filepath).startswith(str(memories_dir.resolve()))` — **a prefix-string check with NO trailing separator**. `/memories-other` **passes** a `/memories` root. This is an **escape fence**, and it is broken **on every platform today** | 🔴 same | 🔴 same |
| **Other containment sites** | ✅ component-aware already: `daemon/services/live_views.py:1334-1335`, `daemon/tools/view_write.py:437-438`, `daemon/tools/doc_write.py:147-149`, `daemon/tools/comment_edit.py:153` (`os.path.commonpath`), `daemon/tools/wedge_capture.py:247-248`, `daemon/tools/system_log_tools.py:165,202` (+`dir_fd`/`O_NOFOLLOW` TOCTOU defence `:239-249`), `daemon/services/workspace_guard.py:120-144`. ⚠️ prefix+sep (realpath, Linux-only derivation): `daemon/services/maintenance_task_verifiers.py:309-310`, `daemon/services/project_skill_source/manifest.py:197`, `daemon/routers/maintenance_reports.py:200-201` | ⚠️ prefix+sep sites are **case-sensitive assumptions** — APFS `[PLATFORM]` is case-insensitive by default ⇒ `normcase` is required, not optional | 🔴 same, plus NTFS case-insensitivity |
| **`/home/nea` hard-coding** | 🔴 **Materially overstated** — 4128 lines / 1044 files, but **only 121 lines / 29 files are production-path**, and `daemon/` functional hits = **0** (6 lines, all comments). The **one** genuinely hard-coded host path: `scripts/protection/ensemble-promote:83-84` (`INSTALL_DIR="/home/nea/agents-ensemble"`). Also `scripts/maintenance/disk_inflight_detector.py:612`, `scripts/upgrade/pointer-alias-repair.sh:10`, `scripts/protection/ensemble-install-snapshot.sh:50-51`, `scripts/protection/ensemble-layer1-unit-drop-in.candidate.conf:29`. ⚠️ **`agents/*/skills-template/*` are RUNTIME BEHAVIOUR, not documentation** (6 files / 42 lines) | 🟡 | 🟡 |
| **Other absolute-home assumptions** | `/Users/` is **macOS-aware production code** (`scripts/install-dir-guard.sh:554` — `dscl … /Users/$SUDO_USER NFSHomeDirectory`) + 🔴 one foreign-user hard-code (`scripts/e2e_pause_resume_test.py:84`); `/opt/ensemble` is the Stage-1 Mac relocation target (`install-dir-guard.sh:106,644,777`); `/opt/homebrew` is macOS node discovery (`launcher.sh:474`); a portable `/home/<user>` fallback chain (`install-dir-guard.sh:141,544,557` — getent → dscl → `/home/$SUDO_USER`) | 🟢 already handled | 🔴 `C:\` appears **only** in a docstring (`daemon/tools/filesystem.py:177`) — **no Windows resolver exists** |
| **Privilege** (per platform) | 🟢 **NONE.** Every path root is **env-override-first** (`daemon/api.py:947-951`; `daemon/config.py:9570`; `scripts/upgrade/lib.sh:989-1031`) and the daemon reads only **its own uid's** paths. The **archive root** has **no resolver today** (§4 B7 / §6) — a *binding* gap, not a privilege gap; the macOS **home-resolution ladder** (`scripts/install-dir-guard.sh:551,:554,:557` — `getent` → `dscl` → `/home/<u>`) reads **its own user's** home and needs no privilege | 🟢 **NONE** for the daemon's own roots — the ladder's `dscl` arm reads **its own user's** record. 🔴 A **cross-uid** path read (another user's home, or an archive root owned by another uid) needs **root** — macOS has **no capability model to narrow it** `[PLATFORM]` (§4 B4 :814, :1575-1576); without it the read is **`partial` ⇒ REFUSE**, never assume (§4 B4 :795-796) | 🟢 **NONE** for the daemon's own roots (env-override → CWD-relative). 🔴 **Another user's path or handle** needs **elevation** (`OpenProcess` → `SeDebugPrivilege`) `[PLATFORM]` (§4 B4 :781, `LIVENESS on WINDOWS`) |

**Verdict: needs adapter (small).** The path layer is ~90 % portable already; the
remaining work is (a) an `ARCHIVE_ROOT` resolver, (b) `os.getuid()` in
`port_ownership.py:142`, (c) adopting `_normed_contains` at ~10 sites **including the
live `access_memory.py:210` defect**, (d) converting the CWD-relative defaults into
explicit overridable roots. **Privilege verdict: privilege is NOT the blocker for B7** — all four items are adapter work under the daemon's own uid; the only elevation that ever appears is the **cross-uid / other-user** case, and that belongs to the **census** (§4 B4), not to the path layer.

---

### B8. Shell / tool vocabulary

**Filled by lane B.** Five findings here change what the map previously implied.

#### B8.1 🟢 CORRECTION C-3 — the agent-facing shell is `/bin/sh` (dash), **not** bash

`daemon/tools/bash.py` spawns in one of two shapes: `create_subprocess_exec` for a list
(`:1506`) and `create_subprocess_shell` for a string (`:1516`) — with **no `executable=`
override anywhere** (0 hits) and **no login shell**.

⇒ **The agent's shell is the platform's `/bin/sh`** (dash on Ubuntu). Therefore the
**bashism exposure is in the SCRIPTS the tool invokes, not in the tool's own command
grammar.** This is the opposite of the natural assumption and it changes the scoping: a
macOS nest does not need to teach the *tool* a different grammar — it needs the *scripts*
to be `sh`-clean, or to be invoked under bash explicitly.

#### B8.2 🔴 CORRECTION C-4 — the deny/intent guard has NO `launchctl` vocabulary

**There is no bash-tool allow-list.** 0 hits for `ALLOWED_COMMANDS` / `allowed_commands` /
`command_allowlist` / `shell_vocabulary` across `daemon/`. The vocabulary is a
**distributed deny/intent guard**: `daemon/tools/_systemctl_guard.py` — `LIVE_NAME_PATTERNS`
(`:202-209`), `MEANINGFUL_PATH_PATTERNS` (`:211-217`), `SYSTEMCTL_READONLY` (`:219-240`),
`SYSTEMCTL_MUTATING` (`:242-283`), `PROTECTED_WRAPPER_NAMES` (`:284`),
`SUPERVISION_MARKER_VAR` / `_MANAGED_PREFIX` (`:291` / `:294`), option grammars
(`:300-311`), tables (`:446-560`), `_WRAPPER_WORDS` (`:429`), `_SHELLS` (`:432`),
`_SCHEDULERS` (`:476`); plus the `pkill` overlay at `daemon/tools/bash.py:1388-1394,2053-2073`.

🔴 **`launchctl` appears ZERO times in `_systemctl_guard.py` (verified).** ⇒ **on a macOS
nest the guard has no launchd vocabulary at all** — and `launchctl bootout` is a
**MUTATING** operation with no guard entry.

**🔴 LIVE OBSERVATION (review round 2, the architect's own):** the guard is a **HYBRID,
not a pure pattern matcher** — the **kill legs are whole-command substring scans**
(`daemon/tools/_systemctl_guard.py:736-751`, `:745-747`), the **systemctl leg is structural** (the lexer
section at `daemon/tools/_systemctl_guard.py:755`; its structural legs are `_systemctl_segment_violation` at `:1917` and
`systemctl_violation` at `:2262`), and `overlay_violation`
(`daemon/tools/_systemctl_guard.py:2273-2278`) runs the **kill legs FIRST**. ⚠️ **Correction (review
round 3, residual 17): "PATTERN-based, not parse-based" over-generalised the guard.** The
consequence for the launchd port site is therefore **not** "write a parser" — it is
**extend the kill-leg patterns AND the mutating table** (`_systemctl_guard.py:242-283`),
in the same file and the same guard object. **The guard's read-only/mutating tables
(`:202-560`) are the port site, not an allow-list.** This is a **real gap** and a
**now-item** (§7, N-16).

#### B8.3 🟢 CORRECTION C-5 — the bash tool sets NO rlimits

`daemon/tools/bash.py` has **0 hits** for `preexec_fn` / `RLIMIT` / `resource.` / `prlimit`
/ `nice` / `ionice` (verified), and uses `start_new_session=True` **only when
`sys.platform != "win32"`** (`:1416-1418`).

⇒ **The RAM guard's spawn path has no rlimit layer today** — which is exactly why the
`MemoryEnforcer` leg must own the spawn (the branch's *"wrapper inside the handle"* rule,
§4 B2), and it bears directly on the **setsid escape**.

#### B8.4 🟢 CORRECTION C-6 — the house TARGETS bash 3.2 by design (portability-POSITIVE)

| Construct | Count | Receipt | Verdict |
|---|---|---|---|
| `declare -A` | **4** — **TEST HELPER ONLY** | `scripts/pytest_basetemp_proof.sh:538,539,857,858` | 🟢 not in production paths |
| `mapfile` / `readarray` / `coproc` / `local -n` / `wait -n` / `read -N` / `${x@Q}` / `${var,,}` | **0 each** | — | 🟢 |
| `BASHPID` | **11 lines — 9 use-lines + 2 comment lines** | see the refinement below | 🟡 |

**Refinement to lane B's C-6 (architect's own verification):** of the **11** `BASHPID`
lines (**9 use-lines + 2 comment lines**), **5** use the explicit degrading form `${BASHPID:-$$}`
(`scripts/upgrade/executor_family.sh:540,546,565,588,698`) — but **4 use bare `$BASHPID`**
in tmp-name mangling (`scripts/upgrade/lib.sh:1987,3855`; `launcher.sh:1519,1827` —
`"$jp.tmp.$$.$BASHPID.$RANDOM"`). On bash 3.2 `$BASHPID` is **unset** ⇒ it expands to the
**empty string** ⇒ the name becomes `"<jp>.tmp.<pid>..<random>"` — malformed but still
unique, **no crash**. ⇒ **bash 3.2 is accommodated, but 4 of the 11 sites degrade by
accident of unset-variable expansion rather than by the explicit idiom.** The conclusion
holds; the mechanism is uneven.

⇒ **A portability-POSITIVE finding: macOS's `/bin/bash` 3.2 is already accommodated by
design** (`lib.sh:984,:1000`; `launcher.sh:634,:2855,:3032`).

#### B8.5 🔴 CORRECTION C-7 — the `shasum` / `sha256sum` gap is **BIDIRECTIONAL**

| Direction | Sites | Receipt |
|---|---|---|
| **The ceremony hashes with `shasum -a 256`** — macOS-native, **no GNU fallback** | `_sha256()` at `scripts/upgrade/lib.sh:978`; batched `lib.sh:5080` (`xargs -0 -n 500 shasum -a 256`) | 🔴 `lib.sh:5288` says broader capability detection is a **follow-up** |
| **GNU `sha256sum` at 15 code sites** — absent on macOS | `pointer-alias-repair.sh:72,108`; `disk_sweep_fence.sh:1226-1227`; `run_disk_inflight_detector.sh:118,138`; `security-audit/{scan-offline:92,provision:45,mirror-refresh:63}` | 🔴 |
| **A minimal Ubuntu may lack `shasum`** | — | 🔴 |

⇒ **Neither platform is safe by default.** The fix is the **flag table** (B8.7).

#### B8.5a 🔴 D4 — THE HASH-DIALECT RULE: **NO EXTERNAL HASH TOOL IN THE VERIFICATION PATH OF A PINNED ARTEFACT**

**The inversion (the table above is the evidence; this is the RULE).** The **ceremony** hashes
with the **macOS-native** `shasum` — `_sha256()` at `scripts/upgrade/lib.sh:978` (BSD
`shasum -a 256`, **no GNU fallback**: the missing-tool branch is only a *comment* at `:5288`),
batched `xargs -0 -n 500 shasum -a 256` at `:5080` — while **15 code sites** use the
**GNU-only** `sha256sum` (enumerated in the table above). ⇒ **Neither platform is safe by
default**; the flag table (B8.7) is the vocabulary fix, and **this is the rule that says what
the flag table may contain**.

> **THE RULE (D4).** **NO EXTERNAL HASH TOOL IN THE VERIFICATION PATH OF A PINNED ARTEFACT.**
> Digests are computed **in Python (`hashlib`)**; the CLI (`sha256sum` / `shasum`) is a
> **FALLBACK ONLY** — never the primary.
>
> **WHY:** the D2 census helper's **entire safety argument is its sha256 pin** (§8.5 — *"a
> root-owned **sha256-pinned** census script for the Linux helper"*). A pin whose **verification
> tool is missing on a platform cannot be verified there** — the pin becomes *unverifiable exactly
> where it is needed*, and a digest that cannot be computed is indistinguishable from a digest
> that **mismatches**. `hashlib` is in the **standard library of every Python the daemon already
> requires** ⇒ it is present on every platform the daemon runs on, with no capability to install
> and no ladder to maintain.

**CONVERSION ORDER (fixed — do not reorder):**

1. **The D4 fence** — `scripts/maintenance/disk_sweep_fence.sh:1226-1227` (`:1226` is the
   `command -v sha256sum` probe, `:1227` the candidate-set digest itself). It already *degrades*
   when the tool is absent, but it **cannot produce a digest on macOS at all** ⇒ the digest is
   missing exactly where the fence is most needed.
2. **The D2 pin path** — **LOCATED, and NOT where the commission assumed.**
   ⚠️ `scripts/protection/ensemble-promote` and `scripts/protection/ensemble-install-snapshot.sh`
   contain **ZERO** `sha256` / `shasum` tokens (grep = 0) ⇒ **neither file is the pin path.**
   The in-tree sha256-**verification** paths are in `scripts/maintenance/`:
   `run_disk_inflight_detector.sh:118` (verifies a **pinned-commit blob's** sha256 **before
   executing it** — the closest thing in this tree to a pinned artefact's verification path) and
   `:138` (the staged script's sha256); plus the fence's own candidate-set digest
   (`:1226-1227`) and the envelope-receipt pin (`disk_sweep_fence.sh:373-374`).
   ⇒ **The D2 census helper itself is OUT OF THIS TREE** — `scripts/maintenance/ensemble-proc-census.py`
   (root-owned, `CAP_SYS_PTRACE`) lives on the D2 lane's branch, not at this commit — so **its
   sha256 pin is a NAMED-BUT-UNVERIFIED site**: the obligation is recorded here, the conversion
   belongs to the D2 lane, and **this map does not claim a receipt it did not read**.
3. **`scripts/upgrade/pointer-alias-repair.sh:72,:108`** (the journal's before/after digests).
4. **The remainder** — `run_disk_inflight_detector.sh:118,:138`, the three `security-audit/*`
   digest helpers (`scan-offline.sh:92`, `provision.sh:45`, `mirror-refresh.sh:63`) and the
   remaining sites enumerated in the B8.5 table above.

> ⇒ **VERIFIED-BY-READ (2026-12-08, `4235f2083`).** The D2 census helper is **no longer out of
> tree** — it landed at `scripts/protection/ensemble-proc-census.py` (**not**
> `scripts/maintenance/` — DIVERGENCE 4), and **its sha256 pin IS verified by `python3` +
> `hashlib`, never a platform hash CLI** (`ensemble-proc-census.service:289`, `:245-260`) ⇒
> **this section's hash-dialect rule is SATISFIED as landed.** Conversion-order item 2 is
> **CLOSED for the landed helper**; the in-tree `scripts/maintenance/` sites named above remain
> open. Full verdict in §4 B4. The original text is preserved above for provenance.

**⚠️ THE TENSION, stated honestly — D4 is NOT free.** The ceremony's `shasum` is **NOT already
portable via `hashlib`**: it **shells out** (`lib.sh:978`), so "just use hashlib" is a *change*,
not a *port*. And `launcher.sh` is **python3-free BY DESIGN** — the file says so itself:
*"launcher.sh is SELF-CONTAINED — it does NOT source lib.sh, has ZERO python3 dependency"*
(`launcher.sh:2927-2928`), *"DO NOT add a python3 dep here — launcher purity is a hard
constraint (R-08)"* (`:2940-2941`), and *"There is NO curl / wget / nc / lsof / python3 anywhere
in this file's executable text"* (`:2946`) ⇒ **`hashlib` is NOT an option inside the launcher.**
⇒ **The answer is per-file, and the map says so rather than pretending one rule fits both:**

- **inside `launcher.sh`** ⇒ a **`sha256sum`/`shasum` ladder** (probe, then fall through) — the
  ladder shape the house already owns (§4 B8.7 L3/L4). The rule is **relaxed here and only
  here**, because the file's purity is a hard constraint.
- **inside `lib.sh` and the maintenance scripts** ⇒ **`hashlib`** through the existing
  `python3` probe (`lib.sh:854`, `:2166-2167`), with the CLI as the **fallback only**.

#### B8.6 The `uname -s` dispatch idiom — the house's own portability precedent (13 sites)

`case "$(uname -s)" in Darwin|*BSD*|*bsd*) <BSD> ;; Linux|GNU*|*GNU*) <GNU> ;; *) refuse ;; esac`

`lib.sh:524` `_cooldown_until_iso` · `:961` `_iso_to_epoch` · `:4362` `_lock_mtime_epoch` ·
`:7296` `atomic_flip` · `:12230` retention mtime · `launcher.sh:618` `_js_iso_to_epoch` ·
`:2301` `_js_count_rollback` · `:3322` mtime · `:3472` `_js_flip_current` · `:4174`
epoch→ISO · `pointer-alias-repair.sh:92` · `adopt-unit.sh:232` · `stop-ensemble.sh:770` ·
`install-dir-guard.sh:503` · `promote.sh:177`.

**The rationale is in-code and is why the idiom is load-bearing** (`lib.sh:7287-7292`,
verified): *"We dispatch on `uname -s` rather than chaining `mv -h -f X Y || mv -T -f X Y`:
on BSD a REAL -h failure … would otherwise hit an invalid -T and surface a wrong-platform
error, hiding the real cause. Unrecognized platforms refuse (fail-closed; we never guess)."*

⚠️ **3 surviving CHAINED forms** (outside the ceremony core): `pointer-alias-repair.sh:78,86,113`
(`stat -c … || stat -f …` — GNU-first, so GNU is correct and BSD falls through; noisy but
functional). `executor_family.sh:630-641` is a **LADDER**, not a chain (BSD `stat -f %m`
first, numerically validated, GNU fallback) — 🟢 safe.

#### B8.7 The ONLY missing artifact — the per-platform FLAG TABLE

The house already has **four** portable-vocabulary layers:

| Layer | Pattern | Receipts |
|---|---|---|
| **L1** | `*_BIN` env-override → PATH-default | `SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-systemctl}"` (`lib.sh:7469`; twins `stop-ensemble.sh:742`, `adopt-unit.sh:95`); `LAUNCHCTL_BIN` (`:7495`); `SYSTEMD_RUN_BIN` (`:12956`) — in-code rationale at `:7491-7493`: *"PATH-resolved default so a PATH-injected stub drives scripted sequences (the mac-side test seam)"* |
| **L2** | fixture PATH shim (emulator) | `tests/test_release_journal.sh:326-327,437,608,611-613` — a real `launchctl` emulator; the **real** `_supervision_launchd_detect` gate decides |
| **L3** | inline `command -v` probes | **93** across `scripts/upgrade` + `maintenance` + `launcher` (34 in `lib.sh`) — e.g. `lib.sh:854` (python3), `:1847` (awk→rc 2), `:5049` (pgrep), `:7023`/`:9778` (lsof), `:9899` (ps), `:13291`/`:13425` (systemd-run→"degrading to containment"), `install-dir-guard.sh:551`/`:554` (getent/dscl) |
| **L4** | capability LADDER (degrade, don't fail) | `disk_sweep_fence.sh:199-204` (realpath→readlink hoisted) + `:414-422`; `executor_family.sh:630-641`; `lib.sh:985-986` `_canon_dir` (*"no readlink -f on stock macOS"*); `lib.sh:6680-6760` `_run_bounded` + `launcher.sh:3199+` `_js_run_bounded` (replaces GNU `timeout`) |
| **data file** | 🔴 **NONE — no allow-list / per-platform flag set exists** | 0 hits for any allow-list symbol; no `shims/`, `bin/`, `wrappers/`, `platform/` dir; no platform knob in `config.py` / `settings_tools.py` |

**Sketch — the flag table (≈10 lines, no implementation):**

```python
# probe once, hoist, cache — ONE row per primitive × platform
FLAGS = {  #   linux           |  darwin            |  win32
    "timeout":     "gnu-timeout"   | "gtimeout"         | "python-wrapper",
    "sha256":      "sha256sum"     | "shasum -a 256"    | "hashlib",
    "stat_mtime":  "stat -c %Y"    | "stat -f %m"       | "os.stat",
    "mv_nofollow": "mv -T -f"      | "mv -h -f"         | "os.replace",
    "flock":       "flock(1)"      | "mkdir-CAS"        | "msvcrt.locking",
    "proc":        "/proc"         | "ps arm"           | "UNAVAILABLE→refuse",
    "portowner":   "/proc/net/tcp" | "lsof -ti:"        | "UNAVAILABLE→refuse",
    "supervisor":  "systemd"       | "launchd"          | "none (launcher self-contained)",
}
# collapse every GNU/BSD dialect in scripts/ + packs/ to:
#   stat_mtime() sha256() bounded() atomic_symlink_flip()
#   read_current_pointer() proc_cwd_of() port_holders()
```

**⇒ The ONLY missing artifact for a portable vocabulary is the per-platform FLAG TABLE
(one row per primitive × platform).** Everything else — the `*_BIN` seam, the shim pattern,
the probe idiom, the ladder, the uname dispatch — **already exists in-tree**.

#### B8.8 🟢 CORRECTION C-1 — the macOS promote seam EXISTS and is a FULL PARALLEL SEAM

**The map must not imply the ceremony is Linux-only. It is not.**

| Leg | macOS receipt |
|---|---|
| `supervision_classify` yields `LAUNCHD_MANAGED` for launchd/auto | `lib.sh:10095-10110`, `:10130-10135` |
| On Darwin `script` / `nohup` is **REFUSED fail-closed** | `lib.sh:10023-10028`, `:10037-10039` — *"Darwin is fail-closed: declare 'launchd' (or 'auto') … preflight must refuse (78)"* (verified) |
| Hand-back start arm = `_supervision_launchd_bootstrap` | `lib.sh:9228-9270` |
| Pre-flip stop = `_supervision_launchd_bootout` | `lib.sh:7587-7680` |
| The executor **SELF-DETACHES** into a transient one-shot LaunchAgent | `promote.sh:177-192`; `lib.sh:8170-8300` |
| **Detection contract** | `launchctl list` 3-col dump (`:7556`) → per-label `launchctl print` (`:7568`) → **whole-dump substring match** on the install path (`:7527-7535`) ⇒ **exactly ONE job** ⇒ `LAUNCHD_MANAGED:<label>`; zero / multiple / unresolvable ⇒ **rc 1 refuse** |
| Drained predicate | `_supervision_launchd_drained` (`:7019-7045`) + `_supervision_launchd_job_pid` (`:9805-9810`); a crash-looping job answers `pid=4294967295` (`:9800`) |

#### B8.9 🔴 CORRECTION C-8 — two more daemon-side Linux-only seams

| Seam | Receipt | Behaviour off-Linux |
|---|---|---|
| **`port_holder.py` — `/proc/net/tcp{,6}` ONLY, no non-`/proc` arm** | `daemon/services/port_holder.py:105-176`; `:5` **documents** the deliberate absence of `ss`/`lsof`; `:163`, `:176` log `"… absent … — degrade"` | 🟡 **Degrades LOUDLY** (WARNING) but **loses all listener-holder discovery** — there is **no `lsof` / `ss` fallback** |
| **`stdio_wrapper.py` — `_PROC_ROOT=Path("/proc")`** | `daemon/mcp/stdio_wrapper.py:96`; `:205-215`, `:783` | 🔴 **Degrades SILENTLY** — `scan_mcp_child_pids` returns `[]` when `/proc` is absent (*"a missing /proc (macOS/Windows) yields `[]`"* `[PLATFORM]`), then `registry.register` no-ops |
| **`bash.py`'s own `/proc` reads** | `/proc/<pid>/stat` f22 (`:439-470`), `/proc/<pid>/status` VmHWM (`:482-500`) | 🟡 return `None` on macOS/Windows (`:1353-1358`) `[PLATFORM]` — **the tool degrades but the registry loses start-time / HWM** |

#### B8.10 The agent-facing tool's platform arms (already present)

| Arm | Receipt |
|---|---|
| Windows kill branch (`taskkill /F /T /PID`) | `daemon/tools/bash.py:735-745` |
| `start_new_session` gate | `daemon/tools/bash.py:1416-1418` |
| Darwin / FreeBSD `ps` arms | `proc_tools.py:857-863` (`ps eww`), `:897-903` (`ps -o command=`); `service_spawner.py:342-349` (`ps -o lstart=`), `:443-450` (`ps -o stat=`); `bash_spawn_reaper.py:326-345`, `:496-530`; `resource_monitor/proc_readers.py:410,469-500,507,523,541,600-640` |
| Windows `NotImplementedError` | `service_spawner.py:268-270` (`get_process_start_time`) |
| **repo-wide `taskkill` / `wmic` / `powershell` / `cmd.exe`** | **only** `bash.py:741` + `workspace_guard.py:140` |

**Privilege story per platform (the sixth element for B8):**

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Privilege** (per platform) | 🟢 **NONE** — the vocabulary is text/pattern-based (the deny/intent guard, the `uname -s` dispatch, the `*_BIN` ladder): the daemon's own port probe `lsof -ti:$PORT` (`lib.sh:7023,8734,8738,9438,9778-9790`) reads the host port table, and `os.killpg` targets a **pgid the daemon owns** (`ram_guard/ladder.py:252,499,627,649`) ⇒ no elevation and no capability | 🟢 **NONE for the daemon's own scope** — **own-process `lsof` needs no elevation** (`lsof -ti:$PORT` finds the daemon's own listener). 🔴 **Cross-uid reads need root**: `lsof -p PID` for **another user's** process requires root, and macOS has **no capability model to narrow it** `[PLATFORM]` (§4 B4 :814, :1575-1576) ⇒ a partial read must **REFUSE**, never assume (§4 B4 :795-796) | 🟢 **NONE** for the daemon's own processes (a Job Object it owns — §4 B2; `taskkill /F /T /PID` on its own pid — `daemon/tools/bash.py:735-745`). 🔴 **Another user's** handles/paths need **elevation** (`OpenProcess` → `SeDebugPrivilege`) `[PLATFORM]` (§4 B4 :781) |

**⇒ Privilege verdict for B8: the SHELL VOCABULARY itself needs NO privilege on any platform.** The only elevation that ever appears is the **cross-uid / other-user** case, and that belongs to the **census** (§4 B4) and the **stop** path — not to the vocabulary. ⇒ **The B8 blocker is the missing per-platform FLAG TABLE (§4 B8.7) and the guard's absent `launchctl` vocabulary (§4 B8.2) — NOT elevation.**

**Verdict: needs adapter — and the adapter is the FLAG TABLE plus the guard's launchd
vocabulary, not a rewrite.** The vocabulary is already distributed across `*_BIN` seams,
`command -v` probes, ladders, and uname dispatches; what is missing is **one flag table**
that collapses the dialects, plus **`launchctl` in the guard** (B8.2).

---

### B9. Boot identity — **already portable**

```python
class BootIdentity(Protocol):
    def boot_epoch(self) -> datetime | None: ...   # DB clock, captured once per daemon process
    def capture(self) -> datetime | None: ...
```

| Aspect | Linux today | macOS | Windows |
|---|---|---|---|
| **Mechanism** | `daemon/services/boot_epoch.py:91-133`: `SELECT now()` (PG) / `SELECT CURRENT_TIMESTAMP` (SQLite) from the daemon's **own database** (`:106-110`); stored as a naive-UTC process-global `_boot_epoch` (`:67`); **`None` = never captured** ⇒ every consumer falls back to stricter pre-amnesty behaviour (`:42-45,115-124`) | 🟢 **identical** — a DB clock | 🟢 **identical** |
| **What it is NOT** | 🔴 **It is NOT a host-boot identity.** It changes on **every daemon restart** — the source is a DB clock read at *daemon process start*, **not** `/proc/sys/kernel/random/boot_id`, not `$INVOCATION_ID`, not `/proc/uptime`, not a PID start time. Capture sites: `daemon/api.py:1197-1199` (lifespan) and `daemon/manager.py:1778-1783` (before the boot wipe). The docstring says *"Process-wide daemon boot epoch"* (`boot_epoch.py:1`) and *"the FIRST successful capture wins (the epoch of a process is fixed at its boot)"* (`:99-100`) | 🟢 **identical** — still **NOT** a host-boot identity: the source is a DB clock read at *daemon process start* | 🟢 **identical** |
| **Consumers** | Readiness `queue_freshness` (pre-epoch beats invisible, `:23-25`); StaleTaskRecovery clamps the stale clock to `max(beat, boot) < threshold` (`daemon/repositories/task/repository.py:6573,5037`); the auto-continue boot pass skips on `boot_epoch=None` (`auto_continue_boot_pass.py:568-572`); `mark_task_auto_continued(task_id, boot_epoch)` CAS-stamps `auto_continued_at` (`daemon/repositories/task/repository.py:2346-2400`); the boot-wipe preservation arms (`daemon/manager.py:1782-1826,1949`); the restart min-uptime rail (`daemon/tools/upgrade_tools.py:1666-1681`) | identical | identical |
| **Privilege** | **NONE** — a DB read inside the daemon process | **NONE** — *n/a: the boot identity has no OS facility on any platform* | **NONE** — *n/a* |
| **Verdict** | **PORTABLE-AS-IS** | portable-as-is | portable-as-is |

**⇒ This is the one seam in the whole map that is *already* portable end-to-end.** It is
also the **scope key** for the boot-recovery work (§7).

---

## 5. C. PLATFORM-ONLY TOOLING

> **The bash+systemd scripts a Windows nest would replace with Python.**
> **Filled by lane B.** Shebang census of the 24 files tabulated below: **16 `#!/bin/bash` · 3 `#!/usr/bin/env bash` ·
> 1 `#!/bin/sh` (`disk_sweep_fence.sh` — POSIX syntax, `dash -n`-clean; runtime audit OPEN) · 4 `#!/usr/bin/env python3`. ZERO Windows arms anywhere.**

| File | Shebang | Purpose | Platform primitives (receipts) | `uname` dispatch |
|---|---|---|---|---|
| `scripts/upgrade/promote.sh` | `#!/bin/bash` :1 | ceremony driver | Darwin executor self-detach `:177`; systemctl via `lib.sh:123` | **YES** `:177` |
| `scripts/upgrade/lib.sh` | `#!/bin/bash` :1 | shared lib (13,514 lines) | systemctl ×16 · systemd-run ×2 · launchctl ×6 · lsof ×7 · `/proc/` ×10 · nohup `:9506` · `id -u` `:7519,:8179` · shasum `:978` | **YES** `:524 :961 :4362 :7296 :12230`; host guards `:7484-7488` (Linux+systemd), `:7512-7514` (Darwin) |
| `scripts/upgrade/stage.sh` | `#!/bin/bash` :1 | stage a release into `releases/` | `mv -f` `:1368,:1387`; python3 `:472,:870,:1321`; readlink | no (delegates) |
| `scripts/upgrade/rollback.sh` | `#!/bin/bash` :1 | manual rollback | readlink `:85`; systemctl via `lib.sh:58` | no |
| `scripts/upgrade/restart.sh` | `#!/bin/bash` :1 | execute an armed `pending_restart` | readlink `:239,:361`; via `restart_via_launcher` (`lib.sh:9218`, called `:279`) | no |
| `scripts/upgrade/status.sh` | `#!/bin/bash` :1 | report current/previous | readlink `:98,:117`; lsof via `lib.sh:11201` | no |
| `scripts/upgrade/adopt-unit.sh` | `#!/bin/bash` :1 | adopt the systemd unit | `daemon-reload` `:568` · `enable --now` `:578` · **Linux-only REFUSE** `:232-235` | **YES** `:232` |
| `scripts/upgrade/executor_family.sh` | `#!/bin/bash` :1 | executor transient-unit family | `stat -f %m` `:632` → `stat -c %Y` `:634` (**numeric-validated ladder, not uname**) | no |
| `scripts/upgrade/boot_smoke.sh` | `#!/usr/bin/env bash` :1 | boot smoke in a cgroup | `systemctl --user` ×5 (`:385,:389,:426,:441,:447`) · `systemd-run --user` `:438` · `flock -x 9` `:231` · setsid `:478` · `/proc/$PID/cgroup` `:445,:450` | no |
| `scripts/upgrade/_build_frontend.sh` | `#!/bin/bash` :1 | `npm run build` + sidecar | npm PATH-resolved `:66,:85` | no |
| `scripts/upgrade/pointer-alias-repair.sh` | `#!/usr/bin/env bash` :1 | repair `releases/current` | chained `stat -c … \|\| stat -f` `:78,:86,:113` · `sha256sum` `:72,:108` · `mv` `:92-95` | **YES** `:92` |
| `scripts/upgrade/journal_read.py` · `journal_splice.py` · `ledger_check.py` | `#!/usr/bin/env python3` :1 | journal read / atomic splice / ledger check | `os.replace` `:708` (portable) | n/a |
| `scripts/stop-ensemble.sh` | `#!/bin/bash` :1 | ownership-scoped stop | `is-active` `:753` · `show -p MainPID` `:757` · `stop` `:794` · `kill` `:820` · `lsof` `:498,:552,:701,:759` · `pgrep -f` `:479-481` · `ps -axo` `:489` | **YES** `:770` |
| `scripts/install-dir-guard.sh` | `#!/bin/bash` :1 | install-dir guard | `getent` `:551` → `dscl` `:554` → `/home/<u>` `:557` · Darwin case-fold `:503` | **YES** `:503` |
| `launcher.sh` | `#!/bin/bash` :1 | supervisor wrapper (6,177 lines) | awk ×81 · `/dev/tcp` `:3047+` · `date -u` `:587,:598` · `stat -f`/`-c` `:3323-3324` · `date -j`/`-d` `:620,:623,:2303,:2306,:4176,:4179` · `mv -h`/`-T` `:3472` | **YES** `:618 :2301 :3322 :3472 :4174` |
| `dev.sh` | `#!/bin/bash` :1 | local dev server | venv + uvicorn `:159` | no |
| `scripts/bump_version.py` · `bump-pipeline-floor.sh` | python3 / bash | version bump | `subprocess uv` `:117` · git `:135,:148,:149`; `sed -i.bump-tmp` `:111,:119` | no |
| `scripts/deploy.sh` | `#!/bin/bash` :1 | install a release tree | `lsof` `:209,:221,:438` · nohup `:387,:393` · `mv -f` `:284` | no |
| `scripts/watchdog-watcher.sh` | `#!/bin/bash` :1 | out-of-band watchdog | `id -u` `:336` · `mv -f` `:369,:446` | no |
| `scripts/maintenance/retire_stage_trees.sh` | `#!/usr/bin/env bash` :1 | retire stage trees | `PROC_ROOT="/proc"` `:97` · `readlink -f` `:121` · `os.listdir` `:301-303` · `os.readlink cwd/exe` `:1829-1846` · `<pid>/stat` `:1868-1885` · `git worktree remove` `:582` | no |
| `scripts/maintenance/disk_sweep_fence.sh` | **`#!/bin/sh`** :1 — **POSIX syntax: parses clean under `dash -n`**; its only `[[` tokens are the POSIX classes `[[:space:]]` at `:954`,`:956`,`:957`; runtime audit under dash OPEN (see the ruling-item below) | disk sweep fence | `timeout` `:840,:862,:1087` (fail-closed rc=124 if absent `:865-873,:1080-1086`) · `sha256sum` `:1226-1227` · realpath/readlink ladder `:199-204` | no |
| `reclaim-archive` | **NOT A SCRIPT** | — | a protected PATH + a skill procedure | n/a |
| `ensemble.spec` | no shebang | PyInstaller spec | see §4 B6 | n/a |

**⚠️ OPEN RULING-ITEM — the D4 fence's `/bin/sh` status (closure pass, C-2).** The front door
was told that `scripts/maintenance/disk_sweep_fence.sh` is a `#!/bin/sh` **defect** (*"USES
`[[ ]]`"*). **The tree says the syntax premise is false:** the file's only `[[` tokens are the
POSIX character classes `[[:space:]]` (`:954`, `:956`, `:957`), and `dash -n` parses it **clean**.
**The honest residue — syntax-clean ≠ runtime-portable:** bash-only RUNTIME behaviour (`local`,
`+=`, `echo -e`, `source`, arrays, `function`) is invisible to `dash -n`. In this file the code
lines carry `local` (11 lines) and `$(( ))` arithmetic (22) and none of `+=` / `echo -e` /
`source` / `function` / `declare -a` / `pipefail` — but whether each construct behaves
identically under dash at **runtime** was NOT exercised (read-only mandate) ⇒ **the runtime
audit under dash remains OPEN**. ⇒ **On the current evidence the fence is NOT a re-arm
pre-condition of the disk-patrol re-arm** — that placement rested on the disproved syntax
premise; the front door re-rules once a runtime audit exists. (The fence's `sha256sum` site at
`:1226-1227` is a SEPARATE, real finding — the hash-dialect rule, §4 B8.5a.)

**Boot-criticality — the load-bearing split:** `launcher.sh` invokes **ZERO**
systemctl / systemd-run / journalctl / launchctl. Its port probe is a bash builtin
(`/dev/tcp`, `:2944-3047`); liveness is `kill -0` (`:3251-3290`); symlink resolution is a
**readlink loop, not `readlink -f`** (`:164-176`); locking is **mkdir-CAS** (`:3170`).
**⇒ All restart policy lives inside the launcher — the supervisor adds a second policy
layer only.** That is what makes the launcher portable and the supervisor swappable.

**The `systemctl` / `systemd-run` / `launchctl` call-site inventory** (executed counts:
`lib.sh` systemctl 16 · systemd-run 2 · launchctl 6 · journalctl **0** (6 log-string
mentions) · loginctl **0**; `boot_smoke.sh` systemctl 5 · systemd-run 6;
`stop-ensemble.sh` systemctl 5; `adopt-unit.sh` systemctl 4; **0 each** for
promote/rollback/restart/status/executor_family/install-dir-guard/launcher/watchdog-watcher/protection/deploy):

| file:line | verb | owning path | boot-critical |
|---|---|---|---|
| `lib.sh:7166` | `show -p MainPID --value` | pre-stop MainPID capture | no |
| `lib.sh:7869` | `show -p ActiveState -p SubState -p MainPID` | hand-back unit-state probe | no |
| `lib.sh:8509` | `show -p ControlGroup --value` | unit cgroup lookup | no |
| `lib.sh:8560` / `:8565` | `stop` / `start` | unit stop/start around the pointer flip | **YES (promote)** |
| `lib.sh:8899` / `:8951` | `reset-failed` / `is-active` | hand-back pre-start / liveness | no |
| `lib.sh:9054` | `start` | hand-back service restore | **YES (post-flip)** |
| `lib.sh:9412` / `:9464` | `is-active` / `start` | `restart_via_launcher` no-op detect / scope-arm start | **YES (restart)** |
| `lib.sh:10480` | `$@` (`_df_systemctl`) | supervision dual-fight probe | no |
| `lib.sh:10744` | `show -p ControlGroup` | preflight self-cgroup containment | no |
| `lib.sh:11434` / `:11444` | `show -p MainPID` / `ControlGroup` | gate attribution | no |
| `lib.sh:13111` / `:13346` / `:13386` / `:13395` | probe read / timer stop / timer start / transient cleanup | watchdog timer | no |
| `adopt-unit.sh:568` / `:578` | `daemon-reload` / `enable --now` | adopt-unit | no |
| `stop-ensemble.sh:753` / `:757` / `:794` / `:820` | `is-active` / `show -p MainPID` / `stop` / `kill` | stop + SIGKILL escalation | no |
| `boot_smoke.sh:385,389,426,441,447` | `--user show -p ExecMainStatus` / `--user stop` / `--user is-active` / `--user show -p MainPID` | smoke | no (test) |
| `systemd-run` `lib.sh:13298` / `:13428` | `--on-active=<ttl> --unit=<u>` | watchdog-hold timer arm / restore | no |
| `systemd-run` `boot_smoke.sh:438` | `--user --unit=…` | smoke cgroup | no (test) |
| `systemd-run` `upgrade_journal.py:6017-6060` | `[--user] --unit=<u> --wait --collect [--uid/--gid] --property=Restart=no --property=StandardOutput=append:<log> --setenv=K=V -- <argv>` | **upgrade executor** (self-service promote) | **YES (tool lane)** |
| `systemd-run` `upgrade_journal.py:5927-5928` | `--user --unit=<probe> /bin/true` | executor probe | no |
| `launchctl` `lib.sh:7556` | `list` | `_supervision_launchd_detect` label dump | no |
| `launchctl` `lib.sh:7568` | `print gui/<uid>/<label>` | per-job program-ownership probe | no |
| `launchctl` `lib.sh:7603` | `bootout <domain>/<label>` | `_supervision_launchd_bootout` (**pre-flip stop**) | **YES (Darwin promote)** |
| `launchctl` `lib.sh:7927` | `bootstrap <domain> <plist>` | `_supervision_launchd_bootstrap` (**post-flip start**) | **YES (Darwin hand-back)** |
| `launchctl` `lib.sh:7992` / `:8214` / `:8247` / `:8285` | `print` / `command -v` / `bootout` / `bootstrap` | live plist-path probe / executor detach resolve / detach teardown / detach launch | no |
| `launchctl` `lib.sh:9805-9810` | `print` | `_supervision_launchd_job_pid` | no |
| `journalctl` `upgrade_journal.py:5516-5540` | `--no-pager --output=short-iso -n N [-u <unit>]` | arm-time evidence capture (`shutil.which` probe; `None` if absent) | no |
| `loginctl` | **0 OCCURRENCES TREE-WIDE** 🟢 | — | — |

**The unit ↔ plist mapping, line for line** (the deployment doc's §4 table, with receipts):

| systemd (`scripts/systemd/ensemble-daemon.service`) | launchd (`scripts/com.ensemble.prod.plist`) | Delta |
|---|---|---|
| `Type=simple` / `ExecStart` `:103-106` | `ProgramArguments=[/bin/bash, <INSTALL>/launcher.sh]` `:105-109` | same shape |
| `Restart=on-failure` `:109` | `KeepAlive{SuccessfulExit=false, Crashed=true}` `:120-125` | equivalent |
| `RestartSec=10` `:110` | `ThrottleInterval=10` `:129-130` | equivalent |
| `RestartPreventExitStatus=78` `:110` | **NO ANALOG** (plist `:59-65` documents it) | **GAP-1** |
| `SuccessExitStatus=143` `:111` | **INVERTED** (143 nonzero ⇒ restart) | **GAP-2** (stop = bootout, never bare SIGTERM) |
| `TimeoutStopSec=90` `:112` | **no knob** | **GAP-3** (budget carried by `CHILD_STOP_WAIT_S=70`) |
| `KillMode=mixed` `:112` | launchd default TERM→KILL | equivalent |
| `StandardOutput/Error=journal` `:113-114` | `StandardOutPath` / `StandardErrorPath` `:134-138` | **file, not journal** |
| `Environment=` (zero-env contract `:20-26`) | `EnvironmentVariables{PATH=…}` `:111-115` | **macOS must POSITIVELY SUPPLY PATH** |
| `WantedBy=multi-user.target` `:116` | `RunAtLoad=true` `:117-118` | **session-scoped, no boot catch-up** |
| — | watchdog `com.ensemble.watchdog.plist` `StartInterval=300` `:71-72`, `RunAtLoad=true` `:73-74` | macOS-only twin |

**⇒ The platform-only tooling is irreducibly Linux today** — but note that the
**macOS equivalents already exist in-tree** for the service manager and the logs, and the
ceremony is already a **full parallel seam** (§4 B8.8). The Windows column is entirely
greenfield.

| Tool / artifact | Where | What it does | macOS equivalent | Windows equivalent | Blast radius |
|---|---|---|---|---|---|
| `systemctl` | `scripts/upgrade/adopt-unit.sh:568,578`; `scripts/stop-ensemble.sh:753,757,783,819`; `scripts/upgrade/lib.sh:7166,8509,10744,8560,8565,9054,9464,8899,9412,8951,13111,13346,13386`; `scripts/upgrade/boot_smoke.sh:385,389,426,441,447`; `daemon/tools/upgrade_journal.py:4876`; `daemon/services/upgrade_journal_sweep.py:805,857` | unit lifecycle, `MainPID`, `ControlGroup`, `enable --now`, `reset-failed` | `launchctl bootstrap/bootout/kickstart/print` — **already in use** (`docs/deployment.md:87-88,118-120`) | SCM (`sc.exe` / pywin32) — **greenfield** | The service manager is the deployment's root of trust |
| `systemd-run` | `scripts/upgrade/boot_smoke.sh:438-439` (`--user --collect --unit=… -p WorkingDirectory=…`); `daemon/tools/upgrade_journal.py:5927-5928` (bus probe), `:6017-6092` (`build_service_argv` — the **executor cgroup**: `--unit=`, `--wait`, `--collect`, `--uid/--gid`, `--property=`) | transient units — the **enforcement** substrate | `launchctl` has **no** transient-unit primitive ⇒ the macOS enforcer must be `RLIMIT_AS` | `CreateJobObject` | **Boot-critical** (`boot_smoke.sh`) |
| `journalctl` | `daemon/tools/upgrade_journal.py:5520,5529,5563` (`shutil.which` + bounded excerpt); `docs/deployment.md:1004` (`journalctl -u ensemble-main`) | log capture + `journalctl --disk-usage` (`scripts/maintenance/disk_class_budget.py:295`) | `log show` / `log stream` (unified logging) | `wevtutil` | Log access only |
| `loginctl` | **ZERO call sites** | — | — | — | none |
| `adopt-unit.sh` (the unit **generator**) | `scripts/upgrade/adopt-unit.sh:36-47` (naming `ensemble-<slug>.service`), `:295` (`User=`), `:401-419` (splice), `:413` (torn-substitution guard), `:247-277` (polkit blocker) | generates the systemd unit from a template — **the daemon unit is a GENERATED artifact** | needs a **plist generator** (the plists use `INSTALL_DIR_PLACEHOLDER` substitution, staged by `make install`) | needs a **service-install generator** | The generated unit is **root-owned 0600** and carries `POSTGRES_*` env — a Windows service install would need a different secret-carrying mechanism |
| `boot_smoke.sh --user manager` | `scripts/upgrade/boot_smoke.sh:385-447` | staged boot smoke against the **user** bus | `launchctl` has no equivalent of a **user** manager with transient units | — | **Boot-critical** — and the **bus split** is load-bearing: `boot_smoke.sh` uses `--user`, the daemon's own units live in the **system** manager, and `systemctl --user` cannot see them |
| `systemd` protection oneshots + timers | `scripts/protection/ensemble-treecheck.service:11-13`, `ensemble-install-snapshot.service:11-13` (both root-by-default, **no /proc reads**); `.timers` with `OnCalendar=*:0/30` + `Persistent=true`, `OnBootSec=60` / `OnUnitActiveSec=60` | the **existing containers** for the census helper unit | launchd `StartInterval` / `StartCalendarInterval` (no `Persistent=true` catch-up) | Task Scheduler | **This is the template the D2 census helper copies** |

**⇒ The platform-only tooling is irreducibly Linux today** — but note that the
**macOS equivalents already exist in-tree** for the service manager and the logs. The
Windows column is entirely greenfield.

---

## 6. D. DEPLOYMENT-LEVEL CLOSURES

> **The Emperor's addition:** *"At code level or deployment level (group, account,
> permission) is okay."* ⇒ for each seam, the closure may be **CODE** (a platform
> adapter) or **DEPLOYMENT** (an account, a group, a capability, a unit setting).
> **A deployment-level closure is often portable in a way code-level work is not.**
> For every seam: (1) can it be closed by **DEPLOYMENT** — name the unit/account/
> capability — and is that closure portable **in principle**? (2) or must it be closed
> by **CODE** — name the adapter and its maintenance cost? (3) or is it platform-only
> tooling (§5)? Plus **the blast radius of the deployment-level closure** — *which unit
> holds the privilege*.

### 6.1 The four closures lane A found (plus the artifact names)

| # | Seam | Deployment closure — **THE ARTIFACT** | Portable in principle? | Code closure (adapter + cost) | Platform-only? | **BLAST RADIUS — which unit holds the privilege** |
|---|---|---|---|---|---|---|
| **D-1** | **P3 / P1 unit directives** | A **systemd drop-in**: `/etc/systemd/system/ensemble-main.service.d/30-memory-bounds.conf` (the free slot; other drop-ins: `10-zero-env-reset.conf`, `20-core-capture.conf`, and `50-layer1-user.conf` — ⚠️ **only a repo CANDIDATE** (`scripts/protection/ensemble-layer1-unit-drop-in.candidate.conf`), **not an installed drop-in**). Content: `OOMPolicy=`, `MemoryMax=`, `MemoryHigh=`, `MemoryAccounting=`, and (for P1) `WatchdogSec=` + `Type=notify`. Root-owned; the existing operator path. | 🟢 **YES** — every OS has an equivalent knob (`KeepAlive` on macOS, SCM recovery on Windows). | 🟡 **YES**: `ServiceLifecycle.notify()` (an `sd_notify` client) — cost **MEDIUM** (one adapter per OS + a test seam). `OOMPolicy=` needs **NO code** — drop-in only. | `systemctl` | **The daemon unit is the FENCED, GENERATED artifact** — `scripts/systemd/ensemble-daemon.service` is a *template*; the generated unit is root-owned 0600. The drop-in install needs **root in `/etc/systemd/system/`**; **the daemon process needs NO new privilege**. The `WatchdogSec` leg does add `sd_notify` **inside the daemon process** — that is the one code blast. |
| **D-2** | **The census helper unit** | A **new named one-shot unit** — **`ensemble-proc-census.service`** — modelled on `scripts/protection/ensemble-treecheck.service:11-13` / `ensemble-install-snapshot.service:11-13` (root `Type=oneshot`). It enumerates `/proc` read-only and materializes a **proc-shaped SNAPSHOT (dir + completeness stamp)** consumed by the unprivileged retire lane via `PROC_ROOT` / `--proc-root` — i.e. it implements the **`CensusSource`** interface (§4 B4), **NOT** the `--census FILE` seam (that is the **ownership** axis). Injectable roots: `scripts/maintenance/disk_reclaim_eligibility.py:1778`; `scripts/maintenance/retire_stage_trees.sh:97,110`; `scripts/upgrade/lib.sh:12090 ENSEMBLE_RETENTION_PROC_ROOT`. **Capability: `CAP_SYS_PTRACE`** (minimal, but it also grants `ptrace()` — a materially larger surface than a plain read; **no in-repo precedent** `[REASONING]`). **`source_fidelity` (A9):** the Linux `/proc` helper is the **ONLY** producer admissible as `blocking`; the snapshot it emits carries `source_fidelity="blocking"`, the tri-state `member_state` (**known \| unknown \| absent** — "unknown ≠ absent") and a `stale` flag (**the staleness predicate is D2-OWNED-OPEN — not invented here**). A macOS producer may only emit `source_fidelity="advisory"` (A7) ⇒ it can never clear the lane. Invocation gated by the **existing polkit pattern** (`docs/runbooks/systemd-adoption.md:423-441` — `manage-units`/`manage-unit-files`/`reload-daemon`, regex `^ensemble-[0-9A-Za-z@._-]+\.service$`, group **`ensemble-admins`**, local subjects only). | 🟢 **The PRINCIPLE is portable** — *a destructive reclaim must prove no live holder*. The **mechanism** (procfs+ptrace) is not. macOS equivalent: `ps -axo` + `lsof -a -p PID -d cwd` (already in `scripts/stop-ensemble.sh:489,498`); Windows: `psutil`/handle enumeration (needs elevation for other users' processes). | 🟢 **NO new adapter needed** — the injectable seams suffice; the work is **wiring** (LOW). | procfs | **A NEW named one-shot helper unit — NOT the daemon unit.** `scripts/systemd/ensemble-daemon.service:103-121` stays `User=__USER__` and capability-free. The helper is **read-only** and **never mutates**; it emits one file. ⇒ *"the daemon itself stays unprivileged."* |
| **D-3** | **The RAM-guard transient-unit authority** | A **polkit rule** granting `org.freedesktop.systemd1.manage-units` scoped to a **named unit family regex** (e.g. `^ens-ramguard-[0-9A-Za-z@._-]+\.service$`) to the **local group `ensemble-admins`**, `subject.local`, on the **system bus** (the user bus is unavailable). The **payload is pinned to the daemon's uid/gid** (the default is **root**). | 🟢 **YES in principle** — "the parent enforces the limit" maps to `RLIMIT_AS` on macOS and to "the creating process owns the Job Object" on Windows. **Neither needs root.** | 🟡 **YES**: `MemoryEnforcer` (the branch's `platform/linux_cgroup.py`) — cost **HIGH** (the wrapper must live **inside** the handle, never outside it; the kill becomes a `force` **boolean**, not a signal; the reason vocabulary and envelope are pinned by exact-set tests). Mostly **policy**, not code — reuse `build_service_argv` (`daemon/tools/upgrade_journal.py:6017-6092`) rather than re-implement. | `systemd-run` | **Transient-unit authority on the system bus, granted to the daemon's service account (never root); the payload pinned to the daemon's uid/gid; a NEW named one-shot unit — NOT the daemon unit.** The daemon unit needs **no `Delegate=`, no `MemoryMax=`, no edit** (it is a generated artifact). |
| **D-4** | **Log retention** | **`/etc/systemd/journald.conf`** → `SystemMaxUse=1G` (plus a `systemd-journald` restart). ⚠️ **This was applied on 2026-12-08 as a HOST MUTATION by the maintenancer, not a repo mechanism** — recorded at `.agents/maintenancer/RESULTS/evidence/journald-cap-20261208T035155Z/` ⚠️ **OUT-OF-TREE** — that path is **not in this worktree** (ENOENT); it is a live-host artefact, unreadable from this tree (journald 3.8 G → 997 M, volume 98 % → 97 %); **there is no repo artifact that applies it**. | 🟢 **YES** — every OS has a log-retention knob (macOS: `newsyslog`; Windows: Event Log size/retention). | 🟡 **YES**: a `LogRetention` adapter reading platform-native usage + a reclaim action — cost **LOW** (advisory-only today; no mutation path to port). | `journalctl --disk-usage`, `journald.conf` | **journald config only — root on the host, no daemon unit, no daemon privilege.** ⚠️ *Live-host context (2026-12-08): journald was at 3.8 G with the volume at 98 %; `SystemMaxUse` was commented out; it was set to 1G by the maintenancer → 997 M. That was a **host mutation, not a repo mechanism** — the `LogRetention` adapter has **no in-repo home**.* |

> ⇒ **VERIFIED-BY-READ (2026-12-08, `4235f2083`) — the D-2 row is SUPERSEDED IN FOUR
> PARTICULARS.** (1) the capability grant is **`CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`**, not
> the single `CAP_SYS_PTRACE` this row names (DIVERGENCE 1); (2) the output is a **JSON receipt**
> under `/run/ensemble-proc-census/`, **not** a proc-shaped snapshot dir consumed via
> `PROC_ROOT`/`--proc-root` (DIVERGENCE 3); (3) the files live under **`scripts/protection/`**,
> not `scripts/maintenance/` or `scripts/systemd/` (DIVERGENCE 4); (4) the unit is `User=root`,
> `Type=oneshot`, `RemainAfterExit=no`, `Restart=no`, **no `[Install]` section**
> (`ensemble-proc-census.service:285-305`) — **as this row describes**. The **contract** this
> row asserts (`CensusSource`, the closed `source_fidelity` vocabulary, the blocking-only Linux
> producer, the advisory-only macOS producer) **MATCHES as landed**. Full verdict in §4 B4.

### 6.2 The remaining seams — deployment vs code

| Seam | Deployment closure (artifact) | Portable in principle? | Code closure (adapter + cost) | Platform-only? | Blast radius |
|---|---|---|---|---|---|
| **Service account / group** | **`User=ensemble` + `Group=ensemble`** — the in-repo candidate drop-in `scripts/protection/ensemble-layer1-unit-drop-in.candidate.conf`; the macOS analogue is a **per-operator LaunchAgent uid**; Windows a **service account**. | 🟢 **YES** | none | — | **One named account/group per host.** The daemon is **never root** by default (`adopt-unit.sh:295`). |
| **Per-service log sink** | systemd `StandardOutput=journal` (`ensemble-daemon.service:113-114`) ⇒ the unit's journal; macOS `StandardOutPath`/`StandardErrorPath` → `data/launcher.log` / `data/launcher.err.log` (`com.ensemble.prod.plist`); Windows → the Event Log or a file. | 🟢 **YES** — each platform's own log subsystem | none | — | **None** — it is the platform's own subsystem. |
| **Scratch root** | **`ENSEMBLE_PYTEST_SCRATCH_ROOT`** (already exists — `conftest.py:57-59,88-93`); `ENSEMBLE_PORT_CLAIMS_DIR` (already exists — `port_ownership.py:135-137`); `TMPDIR`/`TEMP`/`TMP` env | 🟢 **YES** | 🟢 **Tiny** — `ScratchRoot` adapter (S) + **fix the `os.getuid()` fallback** at `port_ownership.py:142` | — | **None** (env only). ⚠️ But `context_tools.py:36`/`knowledge_tools.py:537,625` write **durable artifacts into temp with NO TTL/sweep** — an unbounded-growth risk on a long-lived daemon, **independent of platform**. |
| **Runtime path roots** | The env-override chain **already exists** (`ENSEMBLE_DATA_DIR`/`DATA_DIR`/`ENSEMBLE_CONFIG`/`INSTALL_DIR`/`ENSEMBLE_SELF_ENV`) | 🟢 **YES — ALREADY DONE** | 🟢 **S** — a `Paths` resolver object (1 module, ~10 call sites) | — | **None** — a host can relocate everything by env today. ⚠️ CAVEAT: the *defaults* are CWD-relative ⇒ a daemon started from the wrong cwd silently writes a second `./data` tree. |
| **Archive root** | 🔴 **NO resolver exists** (`RECLAIM_ARCHIVE`/`ARCHIVE_ROOT` = 0 hits repo-wide); the binding is **prose** in `agents/*/skills-template/*` | 🟢 **YES in principle** — but the binding is prose, and prose is not a deployment artifact | 🟡 **S** — an `ARCHIVE_ROOT` resolver + rewrite `scripts/maintenance/disk_sweep_fence.sh:657-660` + the 3 skill templates ⇒ **crosses code↔prompt ⇒ a seal/re-pin is owed** | — | **Reclaim/archive is a SAFETY surface** — a wrong archive root means deletes land in the wrong place. Low frequency, high consequence. |
| **File locking** | The *principle* ("exclusive lock on a sibling file") is portable | 🟢 **YES** | 🟢 **S** — a `FileLock` adapter over **4** `fcntl.flock` sites: `daemon/tools/doc_write.py:176`, `daemon/tools/comment_edit.py:179`, `daemon/tools/inner_soul.py:491`, `daemon/services/retry_scheduler.py:45`. **No third-party lock lib in-tree** (`portalocker`/`filelock`/`fasteners` = 0) | 🟡 **Windows-only** problem (no `fcntl`); macOS fine | **Silent on Windows = lost mutual exclusion on memory/doc writes.** Blast radius = **correctness under concurrency**, not availability. |
| **Containment checks** | None (this is code) | 🟢 **YES** — the helper **already exists** | 🟢 **S mechanically** — adopt `_normed_contains` at ~10 sites, **including the live defect** at `daemon/tools/access_memory.py:210` | — | **Containment is an ESCAPE FENCE.** `access_memory.py` is the memories-dir fence; a prefix match lets `/memories-other` pass a `/memories` root. ⚠️ `os.path.normcase` is a **no-op on Linux** ⇒ macOS/Windows behaviour is only exercised on those hosts. |
| **P1 watchdog (systemd)** | `WatchdogSec=` + `Type=notify` in the **drop-in** | 🟢 **YES** | 🟡 `ServiceLifecycle.notify()` — MEDIUM | — | **Daemon process + one unit directive.** The unit directive alone does nothing without the code. |
| **P1 watchdog (macOS)** | A `LaunchAgent` for the watcher **already exists** (`com.ensemble.watchdog`) — it must be **extended to read the durable channel** (see §2.4) | 🟢 **YES** | 🟡 — a channel reader in `scripts/watchdog-watcher.sh` | 🟡 | **The watcher must NOT become a restarter** — restart authority flows through `launchctl kickstart`, never a self-kill race with `KeepAlive` (the 2026-11-14 hand-back incident). |
| **P3 OOM (macOS)** | **No native OOM.** The closure is a **supervisor component** observing memory — i.e. the macOS `MemoryEnforcer` leg (RLIMIT_AS) plus a restart via `KeepAlive`. | 🟢 **YES in principle** (the parent enforces the limit; the service manager restarts) | 🔴 **HIGH** — the macOS enforcer is **unimplemented** (`platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac`) | — | **None** — `RLIMIT_AS` needs no privilege; `KeepAlive` restarts. |
| **Process census (macOS)** | A **root LaunchDaemon** (or a sudoers-scoped `/usr/sbin/lsof` + `ps` for a named script) running the **macOS `CensusSource` producer** — `ps -axo pid=` → per-pid `lsof -a -p PID -d cwd` / `-d txt` / `ps -o command=` — materializing the **same `ProcCensusSnapshot` + completeness stamp** | 🟢 **YES** — the `CensusSource`/`ProcCensusSnapshot` interface and the completeness rule are platform-neutral | 🟡 **M** — the **producer** is the platform-bound half; the interface is shared | 🔴 **no capability model on macOS — root-or-nothing** `[PLATFORM]` | **A named one-shot root helper, same shape as the Linux census unit — but with NO `CAP_SYS_PTRACE` narrowing available.** |
| **`current` pointer (Windows)** | A **directory junction** (`mkLink /J`) instead of a symlink — **junctions need no privilege** | 🟢 **YES** | 🟡 — `daemon/services/release_pointer_check.py:118-125` assumes `is_symlink()`/`os.readlink` | 🟡 **Windows-only** | **The release/rollback machinery is the crown jewel**; a bad flip is unrecoverable. Non-blocking by design (`release-pointer-drift` warning, `:45`). |
| **Frozen binary** | PyInstaller is **build-host == target-OS** — it **cannot cross-compile** (`pyproject.toml:91`; frozen entry `run_app.py`; hooks `rthook_tiktoken.py`/`rthook_ssl.py`; `ensemble.spec:114`) | 🟢 **YES** — but it means **one build per OS** | none (a build matrix, not an adapter) | 🔴 | **Release layout + per-OS artifacts** — a deployment concern. |

### 6.3 The deployment-document ownership split

> **The Emperor:** *"if that is deployment (not code) you will need update project
> deployment document (example update how to deployment on linux/ubuntu doc), i remember
> we have that doc in project already."*

**THE DEPLOYMENT DOCUMENT IS: `docs/deployment.md`** (136,634 B; revision 4, 2026-11-10;
canonical; commission `wi-52666630`). Confirmed by hunt — `docs/` contains exactly one
deployment document (`docs/deployment.md`); there is no `docs/install*.md`, no
`INSTALL*` at the repo root; the neighbouring artefacts are **runbooks**
(`docs/runbooks/*`, 32 files) and `README.md`. The Makefile deployment targets are
`install`, `uninstall`, `install-deps`, `stop`, `stop-by-port`, `plist-install`,
`watchdog-install`, `deploy-demo`, `deploy-live`, `stage-demo`, `upgrade-stage`,
`upgrade-promote`, `upgrade-rollback`, `upgrade-status` (`Makefile:257-552`).

> ⇒ **VERIFIED-BY-READ (2026-12-08, `4235f2083`).** The D2 deployment **has LANDED** — the package
> carries `docs/deployment.md` (+310 lines) and `docs/runbooks/ensemble-proc-census-install.md`
> (+682 lines) beside the unit, script, pin, verifier, env and polkit rule (11 files, +4,139).
> The ownership split below therefore describes an **already-landed** edit, not an in-flight one;
> its constraint still stands — this map **references**, never restates, D2's stanza. The
> original text is preserved below for provenance.

**⚠️ THE DOCUMENT IS UNDER ACTIVE CHANGE** — the D2 deployment (one named one-shot helper
unit with ONE capability for the stage-tree census + a pinned script + a devops handover +
the doc edit) is being written into it by a **separate lane**, approved by the Emperor.

**Ownership split (so the two edits do not contradict):**

| Section of `docs/deployment.md` | Owner | What lands there |
|---|---|---|
| §4 launchd ↔ systemd mapping table (`:317-345`) and the topology table (`:232-243`) | 🗺️ **PORTABILITY (this map)** | the **stability-contract matrix** (§2.1), the **per-platform adapter columns** (§4), and the **deployment-artifact names per seam** (§6) |
| §2 "who may touch live" / the no-touch rule (`:267-276`) | 🗺️ **PORTABILITY** | the per-service account/group statement (D-table row "service account") |
| A **new** stability-contract section (P1–P4) | 🗺️ **PORTABILITY** | the four properties, the proof gate per property, the supervisor-component callouts |
| The **helper-unit stanza** (a new unit section beside the existing `ensemble-treecheck.service` / `ensemble-install-snapshot.service` oneshots) | 🔧 **D2 DEPLOYMENT lane** | the `ensemble-proc-census.service` stanza, the `CAP_SYS_PTRACE` grant, the pinned census script, the devops handover |
| The **capability-grant / polkit** stanza | 🔧 **D2 DEPLOYMENT lane** | the polkit rule text and the group name |
| The **RAM-guard transient-unit** grant stanza | 🗺️ **PORTABILITY (proposes)** / 🔧 **lands THIRD — after D2, and only once `fix/ram-guard-tool-level` is rebased + merged ⇒ NOT in D2's edit** | see the sequencing note below (item 3) |

**⇒ THE ONE SHARED / ADJACENT REGION: the unit-file inventory.** The D2 lane adds a
**third** root one-shot unit (`ensemble-proc-census.service`) next to the two existing
protection oneshots; the portability lane proposes a **named transient-unit family**
(`ens-ramguard-*.service`) governed by a **polkit rule**. Both are "a named unit +
a scoped capability in `docs/deployment.md`".

**Proposed sequencing (the front door sequences this — it needs the path + section
names):**

1. **D2 lands first** — it is approved and in flight. It establishes the *shape* of a
   named one-shot helper unit in the document.
2. **Portability follows, as a NEW SECTION, not an edit to D2's stanza** — the
   stability-contract section + the stability matrix + the adapter columns + the
   D-table artifact names. The portability lane **references** D2's helper unit; it does
   not restate or re-word it.
3. **The RAM-guard transient-unit grant** lands as a **third** stanza, after D2, and
   **only when** the enforcement leg (`fix/ram-guard-tool-level`) is rebased and merged —
   because the grant's regex (`ens-ramguard-*.service`) and the daemon's actual unit
   names are not known until the enforcer exists.

**Paths the front door needs:** `docs/deployment.md` — new section after §4 (the
launchd↔systemd mapping) for the stability contract; §4 itself for the per-platform
adapter columns; a new subsection beside the existing `ensemble-treecheck.service` /
`ensemble-install-snapshot.service` oneshots for the RAM-guard grant.

---

## 7. WHAT MUST BE DECIDED NOW vs WHAT CAN WAIT

### 7.1 MUST BE DECIDED NOW

| # | Now-item | **Does today's landing lock in a Linux-only shape?** | Receipt / reasoning |
|---|---|---|---|
| **N-1** | **The stability contract (P1–P4)** — the four properties, the per-platform native-vs-supervisor split, the proof gate per property | 🟡 **CONDITIONAL.** The contract itself is **OS-neutral** (it names properties, not mechanisms). It locks in a Linux-only shape **only** if P1 is closed as "add `sd_notify` + `WatchdogSec=`" with **no** portable `ServiceLifecycle.notify()` seam and **no** macOS supervisor-component requirement. **Decide the seam now**; the Linux implementation may still be a unit directive. | §2.1/§2.3; `docs/deployment.md` is silent on P3 and macOS-only on P1 (`:126,191,352,680`); unit `scripts/systemd/ensemble-daemon.service:122` |
| **N-2** | **The macOS OOM leg = a SUPERVISOR COMPONENT** (P3 has no native equivalent) | 🟡 **CONDITIONAL.** Locks in a Linux-only shape **only** if the OOM observation is wired into the **Linux cgroup** path instead of behind a portable observer. **The macOS enforcer leg is already named in the branch** (`MemoryEnforcer`), so the shape is portable — it is simply **unimplemented**. | `daemon/api.py:5547-5551` (guard inert off Linux ⇒ **a macOS nest today has NO memory ceiling at all**); `platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac` |
| **N-3** | **GAP-1 (`RestartPreventExitStatus` has no launchd analog) + GAP-2 (`SuccessExitStatus=143` inverted)** | 🟢 **NO** — these are **launchd-specific semantic gaps**, and the mitigation (a refuse-marker the watcher reads) is **portable code**. ⚠️ But the GAP-1 mitigation **did not ship** (`docs/deployment.md:352-354`) — so today the macOS nest has an **unsignalled** config-refusal loop. **Decide now.** | `docs/deployment.md:346-348` (GAP-1 stanza), `:327` (mapping row), `:328` (GAP-2 row), `:343` (exit-code row), `:352-354` ("did not ship"); unit `:110-111` |
| **N-4** | **LaunchDaemon-or-auto-login for P4 on macOS** | 🟢 **NO** — a deployment choice, not a code shape. Today the Mac's P4 is **login-scoped, not boot-scoped** (`RunAtLoad` under `gui/$(id -u)`); the Stage-2 root LaunchDaemon is named but not shipped. | `docs/deployment.md:335`, `:237` |
| **N-5** | **The lane-death channel + the P1′ distinction ("daemon absent" vs "lane dead")** | 🟢 **NO.** The channel is **durable, on the install tree, outside the daemon** — the observer survives the daemon's death. The rule that must be carried: **a lane death must NEVER become a daemon exit.** | §2.4; `scripts/watchdog-watcher.sh:7,90` (its **HTTP** probe is `/livez` only; it also runs **four daemon-independent file-watch sources** at `:632-635` — see §2.4); `daemon/api.py:7509-7523` (the `/livez` handler = zero DB, zero component checks; `:7484-7499` is the MCP kb mount + `/` UI route); measured 11 occurrences / 11 instances in 6 days |
| **N-6** | **The RAM-guard ACCOUNTING vs ENFORCEMENT interface** (`MemoryAccount` / `MemoryEnforcer`, reusing the branch's names) | 🟢 **NO — and this is the good news.** The accounting package imports **zero** Linux-only modules (only `os`/`signal`/`sys`); the single `sys.platform` gate is `ram_guard/ladder.py:195-196`, shared by boot and registration so it cannot drift (`daemon/api.py:5546`). The branch's `platform/base.py:49-68` already states the portable principle. **The interface travels; the mechanism is per-platform.** | `daemon/services/ram_guard/` (8 modules); `ladder.py:195-196`; `platform/base.py:49-68@fix/ram-guard-tool-level:70600d6ac` |
| **N-7** | **The fleet aggregate budget** | 🔴 **YES — this is the open gap.** In tree, *every concurrent execution gets the same resolved ceiling*; **the sum is unbounded**; there is **no fleet-wide aggregate budget anywhere**. The branch's `daemon/services/ram_guard/budget.py` is the fix. **Without a budget in the interface, the Linux shape (a per-execution cgroup) gets baked in.** | `daemon/services/ram_guard/guard.py:364`; `daemon/models/resource_monitor.py:41` (`resource_limit_policy` empty by design in v1); `daemon/services/ram_guard/budget.py:8-14@fix/ram-guard-tool-level:70600d6ac` |
| **N-8** | **`resolve_enforcer` refusing non-Linux** | 🟡 **CONDITIONAL.** The refusal is **fail-closed and correct** — but it is the difference between "the seam exists" and "the seam works". Today: **the interface exists; two of three platforms are unimplemented.** | `platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac` |
| **N-9** | **Host-memory source: `MemTotal` (in tree) vs `MemAvailable` (branch)** | 🟢 **NO.** Both are *values behind the `MemoryInfo` seam*; the branch's own rationale is *"MemTotal … is the machine's WORST case"*. The **interface** is what must be portable; the *default* may differ per platform. | in tree `ram_guard/ceiling.py:72-92`; branch `platform/memory_info.py:8-10@fix/ram-guard-tool-level:70600d6ac` |
| **N-10** | **The retire census's /proc dependency** | 🟢 **NO — provided the closure is the helper unit.** The **LIVENESS** seam is the **`CensusSource`** interface — a proc-shaped snapshot consumed via `PROC_ROOT` / `--proc-root` (**§4 B4**) — and `--census FILE` / `ENSEMBLE_WT_CENSUS` is the **OWNERSHIP (KV) axis**, a different contract; the *producer* is platform-bound and lives in a **named one-shot unit**, so the daemon stays unprivileged and portable. ⚠️ The **live state** is *"NOTHING CLASSIFIES RETIRE ON THIS HOST TODAY (`retire=0`)"* — **224 of 283** `/proc/*/cwd` links are unreadable to the service user (`disk_reclaim_eligibility.py:1784-1787`). **The decision is the closure shape, not the code.** | `scripts/maintenance/disk_reclaim_eligibility.py:1777-1865,1784-1788`; `scripts/maintenance/retire_stage_trees.sh:96,109,282-293`; `scripts/upgrade/lib.sh:12090`; `docs/runbooks/systemd-adoption.md:423-441` |
| **N-11** | **Persist the 2026-12-08 boot-recovery design** (write-side heartbeat + bounded 20-min exemption; classifier class 1c) | 🟢 **NO — the scope key is ALREADY portable.** It is a **DB-clock daemon-start epoch**, not a host-boot id: `SELECT now()` / `SELECT CURRENT_TIMESTAMP` from the daemon's own DB (`daemon/services/boot_epoch.py:91-133`, `:106-110`), stored process-globally (`:67`), changing on **every daemon restart** (capture at `daemon/api.py:1197-1199`, `daemon/manager.py:1778-1783`). **BUT THE DESIGN ITSELF IS UNPERSISTED** — 🔴 `git log --all -S 'class_1c'` ⇒ **empty**; `git log --all -S 'class 1c'` ⇒ **empty**; the in-tree classes are **1a / 1b / 2 / 3** (`daemon/repositories/task/repository.py:64-82`; `daemon/services/auto_continue_boot_pass.py:1262,1364-1366`). The nearest precursor is in-tree but deferred: the Δ3/D24 "extend `mark_task_auto_continued` to also stamp `last_heartbeat_at = :boot_epoch`", currently a **SHOULD, deferred** (`.agents/shared/planning/auto-continue-running-after-restart/risk-register.md:26`; `decisions.md:244`) with a leader-ratified flip-condition. **The 2026-12-08 ruling exists only in project history — no plan file, no ref, no commit.** ⇒ **Persisting it is a now-item.** | leader decision D4; lane A A7 |
| **N-12** | **The macOS leg of the tool vocabulary, the scratch root, and the paths** | 🟡 **CONDITIONAL.** The paths/scratch layer is **mostly portable already** (§4 B7) — the open items are the `ARCHIVE_ROOT` resolver, the `os.getuid()` fallback at `port_ownership.py:142`, and adopting `_normed_contains`. **The tool vocabulary leg is now closed by lane B** (§4 B8): the agent shell is **`/bin/sh` (dash)**, the substrate **already targets bash 3.2**, the `uname` dispatch idiom is in place at **13 sites**, and the **only missing artifact is the per-platform FLAG TABLE** (N-17) — plus the **launchd guard vocabulary** (N-16). | §4 B7, §4 B8; `daemon/tools/bash.py:1516`; `port_ownership.py:135-142`; `workspace_guard.py:121-144`; `access_memory.py:210` |
| **N-13** | **RECOMMENDATION (not implementation) — the three cheapest high-value closures** (lane C's recommendation; this map recommends, it does not implement — the commission is read-only) | 🟢 **NO** — all three are **ADOPTION or small adapters** over existing portable code, and all three are **platform-neutral improvements that also fix live Linux defects**: **(a)** adopt the **existing** `_normed_contains` helper at the ~10 remaining containment sites — **including the LIVE DEFECT at `daemon/tools/access_memory.py:210`** (a prefix-string `startswith` without a trailing separator; `/memories-other` passes a `/memories` root — **an escape fence**); **(b)** a **`FileLock` adapter** over the 4 `fcntl.flock` sites (`doc_write.py:176`, `comment_edit.py:179`, `inner_soul.py:491`, `retry_scheduler.py:45`); **(c)** a **`Paths`/`ReleasePointer` adapter** to convert the CWD-relative defaults and the symlink pointer into explicit, overridable roots. | `daemon/services/workspace_guard.py:121-131`; `daemon/tools/access_memory.py:210`; the 4 `fcntl` sites; `daemon/api.py:947-951`, `daemon/config.py:9570`, `scripts/upgrade/lib.sh:7308-7315` |
| **N-14** | **The two latent defects in the portable core** | 🟢 **NO** — both are one-line, platform-neutral fixes. **D-1** `auto_continue_boot_pass.py:1432` omits `encoding=` ⇒ locale-dependent (a Windows code page would raise); **D-2** `ensemble_config.py:35-36` CWD-relative SQLite defaults ⇒ a daemon started from the wrong cwd silently writes a **second `./data` tree**. | §3.3 |
| **N-15** | **The step-budget / recursion-limit class (measured 11 occurrences / 11 instances / 6 days)** | 🟢 **NO.** The house rule *"recursion_limit must never be the only terminator"* is **UNENFORCED** for this class. The fix is a per-turn **STEP BUDGET** whose trip **publishes to the durable channel** ⇒ **the RAM guard's channel and the turn-budget trip are ONE stability surface, not two.** A macOS nest hits it at the same rate. | front-door addendum #1; live corroboration: a wanderer lane died with recursion limit 300 during this commission; current mitigation is revive-once-from-checkpoint |
| **N-16** | **The launchd arm of the DENY/INTENT GUARD** | 🟢 **NO** — it is *missing*, not *Linux-shaped*. `launchctl` appears **0 times** in `daemon/tools/_systemctl_guard.py` (verified), so on a macOS nest the guard has **no launchd vocabulary at all** — and `launchctl bootout` is a **MUTATING** operation. **The guard's read-only/mutating tables (`:202-560`) are the port site** (there is **no allow-list** to extend: 0 hits for `ALLOWED_COMMANDS`/`command_allowlist`/`shell_vocabulary`). | §4 B8.2; `daemon/tools/_systemctl_guard.py:202-560`; `daemon/tools/bash.py:1388-1394,2053-2073`. **TEST/PIN BLAST RADIUS:** the guard's tables are pinned by **`tests/unit/tools/test_systemctl_intent_guard.py`** (988 lines; e.g. `test_unknown_verb_fails_closed` `:143`, `test_literal_ensemble_unit_still_refused` `:100`, `test_unresolvable_operand_fails_closed` `:134`) ⇒ **a launchd vocabulary MUST land with its own pin tests in that file, or the existing pins will not notice its absence** |
| **N-17** | **The per-platform FLAG TABLE** (the ONLY missing artifact for a portable vocabulary) | 🟢 **NO** — the `*_BIN` seam, the fixture-shim pattern, the 93 `command -v` probes and the capability ladders **already exist**; only the collapsing table is missing. | §4 B8.7; `lib.sh:7469,7495,12956`; `tests/test_release_journal.sh:326-327,437,608,611-613` |
| **N-18** | **The `stat -c` unconditional sites + the bidirectional `shasum`/`sha256sum` gap** | 🟢 **NO** — both are *vocabulary* defects, and the flag table (N-17) closes them. 🔴 **Neither platform is safe by default**: the ceremony hashes with `shasum -a 256` (macOS-native, **no GNU fallback**, `lib.sh:978`; broader capability detection is a **follow-up** per `:5288`) while **15 GNU `sha256sum` sites** exist; a **minimal Ubuntu may lack `shasum`**. Unconditional GNU-only `stat -c` sites: `pointer-alias-repair.sh:78,86,113`; `scripts/protection/ensemble-promote:129-130`. | §4 B8.5, §4 B6; `lib.sh:978,5080,5288` |
| **N-19** | **The reclaim-archive SKILL-procedure GNU idioms** | 🟢 **NO** — but ⚠️ **the SKILLS are the unported surface, not the scripts.** The scripts already solve it (`executor_family.sh:630-641`, `lib.sh:4358-4366`); the **skill templates** still use `xargs -0 -I{} stat -c %Y` + `find -newermt` (`agents/giter/skills-template/worktree-reclaim.md:112`) and `find -newermt` (`agents/maintenancer/skills-template/lane-disk-sweep.md:162`). ⇒ **fixing the skills crosses code↔prompt ⇒ a seal/re-pin is owed.** | lane B §B5-5; `worktree-reclaim.md:112`; `lane-disk-sweep.md:162` |
| **N-20** | **⚠️ GOVERNANCE, NOT PORTABILITY: the Option B spec-vs-code divergence + the unenforced `locked` refusal** | 🟢 **NO** — and this item is **explicitly a GOVERNANCE finding, not a portability one**. *Option B "remove-at-stage-success" is SPEC-ONLY*: 0 code hits for `Option B\|remove-at-stage-success\|stage-success` in `scripts/`, `upgrade_tools.py`, `upgrade_journal.py`, `test/packs/` — the spec lives at `docs/runbooks/stage-tree-lifecycle.md:1,12,417-421`, `docs/runbooks/disk-stage-tree-retire.md:154,165-177`, and `agents/ari/skills-template/resource-threshold-response.md:164,285` ("UNIMPLEMENTED"). The `locked` refusal is **parsed** (`scripts/maintenance/retire_stage_trees.sh:484-485`) and **recorded** (`:458`) but **appears in NO `reasons.append`** (`:412-445`) ⇒ **parsed-but-unenforced**. Also: **ARM-CLEAN is a MISNOMER** — the token exists only in prose; the real check is `git merge-base --is-ancestor` (`daemon/tools/upgrade_tools.py:5139-5140`) and there is **no architecture probe anywhere** (0 hits for `uname -m`/`uname -p`). | lane B §B4, §B11.2, §B11.4 |

### 7.2 WHAT CAN WAIT

| # | Later-item | Reason it can wait | **The condition that would promote it to "now"** |
|---|---|---|---|
| **W-1** | **The promote ceremony scripts** (`scripts/upgrade/promote.sh` + `lib.sh`) | 🔴 **The macOS path is ALREADY COVERED by the existing deployment document** — the promote lane is **launchd-aware** (D2a, 2026-11-11): bootout (the barrier) → stop drains with **no second TERM** → `launcher_swap($VERSION)` → atomic flip → `launchctl bootstrap` → post-bootstrap verify (provenance → pid≠pre-stop) → health gate in the CODE order `livez → readyz → version → soak`; the classifier **AUTO-probes launchd** (gui domain) and verifies exactly one job whose `launchctl print` dump contains the `<install>/launcher.sh` path. | A macOS promote that must survive **the boot-time gap** (see W-4), or the day the **durable channel** (N-5) needs to be published *by the promote*. |
| **W-2** | **The journald class / log-retention *code*** | There is **no retention code today** — only an **advisory** budget entry whose own `needs` says the 1 GiB cap is **not enforced** (`scripts/maintenance/disk_class_budget.py:287-300`). The **deployment closure** (`SystemMaxUse=1G`) is a one-line host config, **already done live on 2026-12-08** (3.8 G → 997 M). | The daemon needs to *measure or reclaim* logs itself (not merely advise) — i.e. when a `LogRetention` adapter is needed for the macOS/Windows columns. |
| **W-3** | **The release layout + the `current` pointer** | The `current` pointer is **already macOS-portable** — `scripts/upgrade/lib.sh:7283-7301` **already dispatches `uname -s`** (`mv -h -f` BSD vs `mv -T -f` GNU). `releases/state.json` is a clean JSON contract (`lib.sh:1530-1545`). The Windows symlink problem is a **future-target** problem. | Windows is promoted from "future" to "in flight" — then the pointer must become a **junction** or a **pointer file** (`daemon/services/release_pointer_check.py:118-125` assumes `is_symlink()`/`os.readlink`). |
| **W-4** | **The frozen-binary per-OS build matrix** | PyInstaller is **build-host == target-OS** and **cannot cross-compile** (`pyproject.toml:91`; `ensemble.spec:114`) — but a per-OS build is a **release** concern, not a seam. | A macOS nest is actually stood up — then a macOS frozen binary becomes a release-lane item. |
| **W-5** | **The `Persistent=true` catch-up semantics on macOS** | The deployment doc names it as the delta (*"missed timer windows during sleep are skipped"*, `docs/deployment.md:335`); launchd has **no** equivalent. The protection oneshot timers (`OnCalendar=*:0/30` + `Persistent=true`, `OnBootSec=60`) are a **Linux-side** construct whose macOS analogue is `StartInterval`/`StartCalendarInterval`. | A macOS nest runs the **periodic** protections (treecheck / install-snapshot) and the missed-window gap becomes material. |
| **W-6** | **The `mcps_client` / Remote Hand GOOS matrix** | The daemon **never execs** Go — the seam is a **WebSocket protocol** (`/api/mcps-gateway/ws`, `daemon/services/mcps_gateway/config.py:12`), portable by construction; the daemon-side gateway is pure Python. The hand's own build matrix is **UNPROVEN** — **a cross-repo question** (no goreleaser, no GOOS list in this repo; evidence is macOS-leaning: LaunchAgent install, `.app` bundle, `~/Library/Application Support` config). **Do not repeat the hypothesis that it is already cross-platform.** | A macOS nest must run the Remote Hand — then the hand's build matrix becomes a **release** dependency of the macOS deployment. |

> ### 🔴 CROSS-LANE COUPLING — THE JOURNAL ROLE FIELDS ARE RESTORED; THE INTEGRITY PREFLIGHT
> MUST RE-RUN AGAINST THE FINAL TIP (O-4)
>
> 1. **THE JOURNAL ROLE FIELDS ARE RESTORED — this precondition is SATISFIED (measured, not
>    relayed).** The **LIVE PROD journal** is `/home/nea/agents-ensemble/releases/state.json`:
>    **`current='v0.32.38'`, `previous='v0.32.35'`, `in_flight=None`** — **restored at 00:57:43Z**
>    by the sanctioned single writer under `lock_acquire`; the pre-repair backup is
>    `releases/state.json.pre-role-repair.20261209T005741Z.bak`; the **`journal_role_restore`
>    event was appended verbatim**; the lock was released; the `current` symlink was **untouched**;
>    **14 top-level keys**; **history length 319**. Independently corroborated by the reclaim
>    lane's **sonic-leader at 01:01:30Z**, and measured across **every** `state.json` on the host
>    at **2026-12-09T02:36:27Z** (front door). ⇒ **The journal is no longer a blocker; this map's
>    earlier "the restore is a hard precondition" statement is SUPERSEDED.**
>    · **PROVENANCE OF THIS DOCUMENT'S OWN EARLIER CLAIM — do not read this map's earlier wording
>    as a measurement:** *this map carried the `v6`/`v5` value as a **SECONDHAND** assertion
>    relayed in the front door's 2026-12-08 message and **never read by this lane** (the install
>    dir was outside its read constraint); corrected **2026-12-09** against the live journal
>    (front-door measurement **02:36:27Z**; sonic-leader corroboration **01:01:30Z**).*
>    · **The `v6`/`v5` pair survives ONLY inside the PRE-REPAIR SNAPSHOT**
>      `.install-snapshots/snap-20261208T210001Z/…` — **the SNAPSHOT's value, NOT the live
>      journal's**, exactly where a pre-repair snapshot should keep it. The post-repair snapshot
>      `snap-20261209T013001Z` carries the **restored** roles.
>    · ⚠️ **SCOPE WARNING — the DEMO nest's journal is a SEPARATE LEDGER.**
>      `/home/nea/agents-ensemble-demo/releases/state.json` carries **`current='v0.16.3'`,
>      `previous='v0.16.2-demo-e2e'`** — **prod roles must NEVER be restored into it.** Every
>      journal reference in this document is scoped to the **LIVE PROD** journal path above.
>    · ⇒ **THE RECLAIM VERDICT IS DELIVERED — AND IT FAILED** (recorded as received, not as pending):
>      **REVIEW: PASS + TEST: FAIL ⇒ SONIC-VERDICT: FAIL** (front door, 2026-12-09 — *relayed as
>      received; this map cites no verdict-artefact path of its own for it*). ⇒ **the subject
>      `8bd60490c` DOES NOT LAND** — it exists locally as a commit and **will not enter `latest`**.
>      ⇒ **the SEAM FENCE is still OPEN**, and it must now be provided by **the finisher's branch on
>      its own gate** (the drill-gate commit exists locally as one file of version-shaped role
>      tokens, but **the parity pin is still unpinned** and the fence did not clear).
>      **This map's earlier "the verdict is outstanding" wording is SUPERSEDED** — the correction's
>      own lineage: this item previously named the verdict as the outstanding release condition;
>      the verdict came in and FAILED, so **what is outstanding is the FENCE, not the verdict**.
>      · **The consequence, stated honestly: the open fence does NOT block THIS document** — its
>      tree touches exactly **three paths, none under `scripts/`** — **it blocks the FINISHER'S lane.**
> 2. **THE SECOND PRECONDITION STANDS, SHARPENED.** The staged **v0.32.40**'s `source_commit`
>    (`310ec5ec6`) **no longer matches the tree it was cut from** (tip **`4235f2083`**) ⇒ **the
>    staged release's integrity preflight MUST BE RE-RUN against the FINAL TIP.** And the sharpest
>    form of the hazard: **a preflight that asserted a stale role value would fail for the WRONG
>    REASON** — the worst way to fail. The roles are restored, so a preflight failure now means
>    **the tip moved**, not that the journal is corrupt. The **owner's ceremony to order.**
> 3. **THE D2 PROC-CENSUS HELPER — LANDED at `4235f2083` AND READ (2026-12-08).** It landed
>    **after this tree was gated**, so it is **NOT in our base `db0c61521`**; the sync will bring
>    it in. **The four read obligations are CLOSED:** **unit name** ✅ `ensemble-proc-census.service`
>    (as named here); **capability grant** ✅ **but TWO capabilities** — `CAP_SYS_PTRACE` +
>    `CAP_DAC_READ_SEARCH` (DIVERGENCE 1); **census-file contract** ✅ **but a JSON receipt**, not
>    a proc-shaped snapshot dir (DIVERGENCE 3); **`source_fidelity` emission** ✅
>    `linux-proc`/`"blocking"`, `macos-unimplemented`/`"advisory"` (**MATCH**). Full verdict in
>    §4 B4. **The LANDED-vs-PENDING split stands:** LANDED is a fact about the REMOTE (the D2
>    helper); PENDING are **now TWO** facts about the PLAN — **the finisher's fence** and **this
>    document's own re-gate against the final merged tree**. *(Corrected 2026-12-09: it was three
>    — the reclaim lane's grammar-gate subject `8bd60490c` was the third, and it is no longer
>    pending because it **FAILED** its one-shot verdict (**REVIEW: PASS + TEST: FAIL ⇒
>    SONIC-VERDICT: FAIL**) and does not land.)*

---

> ### 🔵 MERGE PLAN (RELEASED 2026-12-09 — lanes merge on their own gates) — merge base, two-sided merge, re-gate on the MERGED tree
>
> **Measured read-only, locally** (`git merge-base`, `git merge-base --is-ancestor`,
> `git diff --name-only`, `git log`; **no fetch, no checkout, no build**):
>
> 1. **MERGE BASE = `db0c61521`** — `git merge-base dd149e48c 4235f2083` =
>    `db0c61521dd5e889d5449f7710cd5fb3ff1adc0a`. **Both sides diverge from it:** our tip
>    `dd149e48c` does **NOT** contain `4235f2083` (`--is-ancestor` ⇒ exit 1), and `4235f2083` does
>    **NOT** contain the reclaim lane's reviewed subject `8bd60490c` (exit 1) ⇒ this is a **genuine
>    TWO-SIDED merge, not a fast-forward**. ⇒ **any diff range measured against a base that is not
>    an ancestor of our tip is a DIFFERENT range from the one that was gated.** ⚠️ *That ancestry
>    fact is still true, but it is **no longer a pending landing**: `8bd60490c` **FAILED** its
>    one-shot verdict (**REVIEW: PASS + TEST: FAIL ⇒ SONIC-VERDICT: FAIL**, front door,
>    2026-12-09) ⇒ **it does NOT land and will not enter `latest`.*** **This merge-base reading
>    and the three-path claim below both go in the merge receipt.**
> 2. **THE CODE SIDE IS SAFE.** Our tree (`db0c61521..dd149e48c`) touches **exactly three paths** —
>    `seam-map.md`, `inventories.md` and the approver's tracking ledger — and **does NOT touch
>    `scripts/upgrade/lib.sh`**, so merging against a moved tip cannot conflict there.
>    *(Verified: `git diff --name-only db0c61521 dd149e48c` = 3 paths, none under `scripts/`.)*
> 3. **BUT THE GATE MUST BE RE-RUN ON THE MERGED TREE.** The **18-check mechanical gate ran on a
>    tree lacking the finisher's fence** — and the reclaim lane's grammar check (`8bd60490c`)
>    **will never land at all**, because it **FAILED** its one-shot verdict (**REVIEW: PASS +
>    TEST: FAIL ⇒ SONIC-VERDICT: FAIL**, front door, 2026-12-09) ⇒ **the gate's result does not
>    transfer to the merged tree.** ⇒ **RE-GATING THE MERGED TREE IS A GATE PRECONDITION**,
>    **distinct from the promote's own integrity preflight** (O-4 items 1–2). ⚠️ *Superseded:* an
>    earlier draft of this item asked whether `4235f2083`'s own `scripts/upgrade/lib.sh` change
>    collides with anything **the reclaim lane's subject carries** — **that question is now MOOT and
>    is withdrawn**, because the subject does not land. Whether `4235f2083`'s `lib.sh` change
>    collides with **the finisher's fence** remains a **merge-time check**, not a read available
>    in this tree.
> 4. **LANDING ORDER — CORRECTED (2026-12-09):** (i) **the finisher's branch on its own gate** →
>    (ii) **THIS DOCUMENT LAST, RE-GATED against the final merged tree.**
>    · **The previous order is SUPERSEDED, and the reason is worth recording: an order whose first
>    step cannot happen misleads the next owner.** It read *reclaim's grammar check → the finisher's
>    fence as a patch onto a base already carrying it → this document last* — but the reclaim
>    subject **FAILED** (**REVIEW: PASS + TEST: FAIL ⇒ SONIC-VERDICT: FAIL**, front door,
>    2026-12-09) ⇒ **there is no grammar check to land, and therefore NO base carrying it for
>    anyone to patch.** The finisher's fence is applied **on its own gate**, not onto that base.
>    · **THIS DOCUMENT IS NOT BLOCKED BY THE FINISHER.** Its tree touches **exactly THREE paths** —
>    `seam-map.md`, `inventories.md` and the approver's tracking ledger — **none under `scripts/`**
>    ⇒ it may merge **independently** of the finisher's lane.
>    · **THE 18-CHECK GATE MUST STILL BE RE-RUN AGAINST THE MERGED TREE** — the gated range is not
>    the merged range. **This precondition is unchanged and load-bearing.**
>    · **THE MERGE-BASE READING `db0c61521` AND THE THREE-PATH CLAIM STAY** — both go in the merge
>    receipt.

## 8. THE TWO SCOPING QUESTIONS

### 8.1 The questions, the ruling, and the consequences

> **(i) Is macOS a SUPPORTED PRODUCTION NEST or a DEVELOPER LAPTOP only?**
> **(ii) Is Windows a real near-term target or a "do not hard-code Linux" hedge?**

**THE RULING (front door, 2026-12-08):** *macOS — right now — and Windows — in the future —
is **NOT** a developer laptop. It runs at **SERVICE LEVEL, 24/7, WITH ITS OWN DEPLOYMENT**.
The reason is **STABILITY**: the system needs a watchdog, auto-restart, OOM restart, and
survival of a hardware reboot. Windows carries the same bar **when it arrives**. (The
stability features themselves need not be fully covered now.)*

**Consequences of the ruling:**

| Consequence | Detail |
|---|---|
| **The service-lifecycle seam is the TOP seam** | §2 — a stability contract with P1–P4, per-platform, with the property that has no native equivalent (macOS OOM) marked as requiring a **SUPERVISOR COMPONENT**. |
| **The macOS leg of tool vocabulary / scratch root / paths moves from "can wait" to "decide now"** | §7 N-12, N-13, N-14. |
| **The promote ceremony, journald class and release layout stay "can wait"** — **only insofar as the existing macOS deployment path already covers them** | **Precisely what that path covers:** ✅ the **promote** — launchd-aware (bootout → swap → bootstrap → verify → health gate, `docs/deployment.md:584-611`); ✅ the **service install** — `make install` → `make plist-install` → `~/Library/LaunchAgents/` → `launchctl bootstrap` (`Makefile:358-379,426-455`); ✅ the **stop/restart** — `launchctl bootout` / `kickstart` (`:118-120`); ✅ the **log surface** — `data/launcher{.,err}.log` via `StandardOutPath`/`StandardErrorPath`; ✅ the **rollout** — `deploy-live` / `stage-demo` (`Makefile:486-510`); ✅ the **installation directory guard** — `scripts/install-dir-guard.sh` (macOS home resolution via `dscl`, `/opt/ensemble` relocation). ❌ **NOT covered:** the **journald/log-retention class** (Linux-specific; the macOS analogue is `newsyslog`), the **`Persistent=true` timer catch-up**, the **`current`-pointer semantics under a Windows-style junction**, and — **critically** — the **stability properties P1 (lane-death), P3 (OOM) and P4 (per-boot) are not satisfied by the existing macOS path**. |
| **Windows carries the same bar when it arrives** | ⇒ the adapters must be **named and shaped** now even if unimplemented: `ServiceLifecycle`, `MemoryInfo`, `MemoryEnforcer`, `ProcessTable`/`CensusSource`, `LogRetention`, `ReleasePointer`, `ScratchRoot`, `Paths`, `FileLock`. |

### 8.2 What the alternative readings would have changed

**Reading A — macOS as a DEVELOPER LAPTOP only:**

- ❌ **No stability contract.** §2 collapses; the macOS column becomes "does it run?", not "does it stay up?". **GAP-4 (OOM) and GAP-5 (per-boot P4) vanish** — a laptop that sleeps and logs in later does not need an OOM supervisor or a LaunchDaemon.
- ❌ **No supervisor component.** The `MemoryEnforcer` macOS leg drops to **LOW priority** — a laptop OOM is the user's problem, and the guard is already inert off Linux (`daemon/api.py:5547-5551`).
- ❌ **The tool vocabulary becomes a developer convenience, not a production gate** — `du -b`/`stat -c`/`find -printf`/`timeout` gaps would be worked around per-command rather than closed by an adapter.
- ✅ **The path/scratch layer drops back to "can wait"** — a dev box writes into `~/agents-ensemble` and nobody cares.
- **Net effect: the map would be ~60 % smaller, and the house would arrive at a macOS nest with no stability story at all.**

**Reading B — Windows as a "do not hard-code Linux" HEDGE only:**

- ❌ **The obligation shrinks to a single sentence:** *no new Linux-only assumption in the daemon's logic.* That is **already satisfied** by N-6/N-9/N-11/N-14 (§7) — and the map's §4 would collapse to "name the interfaces, do not build them".
- ❌ **The macOS column would still be the same work** — macOS is the *real* near-term target under any reading; Windows changes nothing about §2, §6, or the N-list.
- ⚠️ **The Windows column would still need to be NAMED** (the interfaces), because a hedge that names nothing is not a hedge — it is a hope.
- **Net effect: §4 B1–B9's Windows columns become sketches, not obligations; §7's now-list is unchanged; the risk is that "Windows" quietly becomes a permanent excuse.**

### 8.3 The plain statement the map must make

**Windows is a REDESIGN, not a port.** The single reason: process containment is defined
as a Linux/cgroup mechanism — `ram_guard/ladder.py:188-196` gates on
`platform.startswith("linux")`, `guard.py:184` reads `Path("/sys/fs/cgroup")`,
`tree_reader.py:166-252` parses `/proc/<pid>/stat`, `ladder.py:499,627,649` uses
`os.killpg`. `/proc/<pid>/stat` parsing and cgroup v2 paths have **no portable
equivalent**; a Windows target needs **Job Objects** and macOS needs a **different
cgroup story entirely**. **⇒ The Windows target is the biggest single blast radius in
this map, and a Windows nest is a redesign of the containment layer, not a port of the
daemon.** The daemon's *logic* is portable (§3); its *containment* is not.

**macOS is the near-term target under the ruling** — and it is a **different containment
story**, not a smaller one: no cgroups ⇒ `RLIMIT_AS` (no privilege) + a per-pid kill leg
for the `setsid` escapee, and **no native OOM** ⇒ a supervisor component.

### 8.4 🔴 A NEW FACT DISCOVERED AFTER THE RULING — THE RECLAIM CAPABILITY

> **S-4 (front door).** The owner's ruling (macOS = supported production nest, service
> level, 24/7) was made on **STABILITY** grounds. **This is a NEW fact discovered
> afterwards — a scope REFINEMENT, not an overturning.** The map states it plainly and
> leaves the ruling to the owner.

**The premise (receipts).** Ownership is **pure KV**; D4 / unpushed / dirty are
**pure git**; the **`/proc` "held" check is the ONLY *platform-bound* blocking axis** (lane B §B5) — the ownership gate also REFUSEs at `:441`, and D4/unpushed/dirty refuse at `:417-422`.
⇒ On macOS the retire lane is **PERMANENTLY REFUSE for every non-keep tree**
(`scripts/maintenance/retire_stage_trees.sh:433` (held=unknown), `:437` (proc_reason), verdict `:446`) ⇒ **the reclaim/retire capability DOES
NOT EXIST on that platform** ⇒ **a macOS nest's disk is a ONE-WAY RATCHET** (≈1.16 GB
per stage worktree per release — source: POK `disk-churn-03-stage-worktree-per-release`, *"Each promote adds a ~1.16 GB registered stage worktree and none retire: census 15 present ~17.3 GB"*, last verified 2026-12-03); **nothing can be reclaimed
safely.** `reclaim-archive` is a **protected PATH + skill procedure, not a script**;
`scripts/maintenance/disk_class_budget.py` is **advisory**; the retire lane REFUSEs.

**THREE READINGS — the owner picks. Reading (a) in its ORIGINAL form is REFUTED (D2 lane, job
`90d5e723` — A7/A8); the map's position is the REVISED shape in row (a′) and in A8 below.**

| Reading | What it means | Consequences | Cost |
|---|---|---|---|
| **(a) 🔴 REFUTED (original form) — "the per-platform oracle joins the NEST ADMISSION BAR"** | *"The capability that lets a 24/7 nest reclaim its own disk is part of being a nest that may serve."* — read as: a macOS `CensusSource` producer must exist, and must be a **blocking** oracle, before a macOS nest may serve. | **REFUTED (D2 lane, job `90d5e723`; A7/A8).** A bar clause that **no macOS oracle can satisfy** would **exclude macOS**, so it cannot be the shape of the bar; and a `lsof -d cwd` oracle can **miss a live holder** (a non-CWD fd), so it is at best **`advisory`** — it can never be the blocking axis. **No macOS oracle may be `blocking`; no oracle joins the admission bar.** | — (not actionable in this form) |
| **(a′) ✅ ADOPTED (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override) — THE MAP'S POSITION (REVISED, A8): the bar names a RECLAIM PATH, not an oracle** | The nest admission bar requires **a way for a nest to reclaim its own disk safely**. It does **not** specify an oracle, and does **not** require any oracle to be `blocking`. | **Linux clears today** — the `/proc` helper is the **blocking** producer (`source_fidelity == "blocking"`), so the lane can **clear**. **macOS is ADVISORY + OPERATOR-ESCALATED** until an oracle of proven-equivalent fidelity exists: the lane **REFUSES and ESCALATES** to the operator via the durable channel and **never clears** — so a macOS nest's retire lane is a **PERMANENT NO-OP absent such an oracle** (§8.6 now ANSWERS what one would require — the four-property spec). That is still *a* reclaim path — a conservative one with the operator in the loop — so the bar is satisfied **in principle**; whether operator-in-the-loop reclamation is acceptable for a 24/7 nest is the owner's call (§8.5; the cleanup/retire story in §8.4a/D6). | **M** — the escalation leg (durable channel + a headless-safe sink, §2.4) and an operator procedure. A proven-equivalent oracle, if ever commissioned, is a **separate lane** (§8.5) with its own cost to validate (≈300 pids × ~50 ms ≈ 15 s). |
| **(b) reclaim stays Linux-only; the macOS disk is reclaimed by a NAMED other means** | **NO such tooling exists today** — `reclaim-archive` is prose + a protected path; `disk_class_budget.py` is advisory; the retire lane REFUSEs. ⇒ **(b) is an OPERATOR DUTY WITH NO TOOLING**, unless a macOS reclaim lane is commissioned. | The macOS nest fills until an operator intervenes; the failure mode is a full volume, discovered late. | **LOW now, HIGH later** — the cost is deferred, not avoided, and it lands as an outage on a 24/7 service. |
| **(c) — the consequence of (b): the macOS nest is, in consequence, not a service-level nest after all** | It cannot self-maintain; its disk only fills; an operator must intervene before the volume fills. | This **contradicts the ruling's own rationale** (a service-level nest with no self-maintenance is not service-level). It is the honest logical consequence of (b). | — |

**The map's position: (a′) — the REVISED shape (lineage in A8 below; the original (a) is REFUTED) — ✅ ADOPTED.**
**The reclaim-path bar is ADOPTED as revised: the bar names a reclaim PATH, not an oracle; macOS is ADVISORY + OPERATOR-ESCALATED; and a macOS nest's retire lane is a PERMANENT NO-OP absent a proven-equivalent oracle.**
**Rationale (front door, quoted):** *"this removes an unsatisfiable precondition from the Linux path and puts macOS in an honest posture instead of a fake one."*
**Provenance:** front-door ruling, delegated authority, 2026-12-08 — the Emperor may override.
If the owner prefers (b), the map records that the macOS nest's disk is **operator-managed with no
tooling**, and that is a *stated* limitation, not an accident.

> ### ⚠️ A8 — THE RECOMMENDATION IS **REVISED**
>
> **LINEAGE:** *recommendation (a): "the oracle joins the nest admission bar"* →
> **REFUTED** (D2 lane, job `90d5e723`) → **REVISED**.
>
> **Why (a) is refuted:** a bar clause that **no macOS oracle can satisfy** would
> **EXCLUDE macOS** — so it cannot be the *shape* of the bar. (A) also asserted that the
> oracle could be *blocking* on macOS; per **A7** it cannot: a `lsof -d cwd` oracle can
> **miss a live holder** (a non-CWD fd), so it is at best **`advisory`**.
>
> **THE REVISED SHAPE — the bar names a RECLAIM PATH, not an ORACLE:**
>
> 1. **The nest admission bar requires a RECLAIM PATH** — a way for a nest to reclaim its
>    own disk safely. It does **not** specify an oracle, and does **not** require the
>    oracle to be `blocking`.
> 2. **On Linux**, the reclaim path exists today: the `/proc` oracle is `blocking`
>    (`source_fidelity == "blocking"`), so the lane can **clear**.
> 3. **On macOS**, the reclaim path is **ADVISORY + OPERATOR-ESCALATED** until an oracle
>    with **proven-equivalent fidelity** exists: the lane **REFUSES** and **ESCALATES**
>    to the operator via the durable channel. **It never clears.** That is still **a
>    reclaim path** (a conservative one), so the bar is satisfied *in principle* — with
>    the operator in the loop.
> 4. **THE PROVEN-EQUIVALENT ORACLE — THE SPEC IS NOW ANSWERED (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override).** §8.6 states
>    the **four-property spec** a proven-equivalent macOS oracle must meet and orders the four
>    candidate seams against it.
>
> **Consequence for the owner:** the ruling is **restated in a satisfiable form** and has
> **been made** (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override): *may a nest serve if it can reclaim its disk only by
> escalating to an operator?* — **the map ANSWERS it in §8.6** (the four-property spec), and
> the reclaim-path bar as revised is **ADOPTED**.
>
> **⇒ ADOPTED (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override).**

> ### D6 — THE CLEANUP/RETIRE CARRY-TO-macOS ANSWER (three compounding reasons)
>
> **The question this answers:** the owner's macOS ruling assumes a nest whose disk can be
> reclaimed. **Does the cleanup/retire capability carry to macOS at all?** The answer compounds
> **three** independent reasons — of which only the last is platform-specific.
>
> **(i) THE D4 FENCE IS NOT A PRE-CONDITION TODAY (per the OPEN RULING-ITEM, §5).** The fence
> `scripts/maintenance/disk_sweep_fence.sh` is `#!/bin/sh`, parses **clean** under `dash -n`
> (its only `[[` tokens are the POSIX character classes `[[:space:]]` at `:954`, `:956`, `:957`),
> and the **runtime** audit under dash remains **OPEN**. ⇒ **On the current evidence the fence
> is NOT a re-arm pre-condition of the disk-patrol re-arm** — that placement rested on the
> disproved *"USES `[[ ]]`"* premise, and the front door re-rules once a runtime audit exists.
> ⇒ **The fence therefore does not, today, block the carry — but it is NOT a clearance either:**
> the runtime audit is still open, and the fence's own `sha256sum` site (`:1226-1227`) is a
> **live** hash-dialect finding (§4 B8.5a).
>
> **(ii) THE "HELD" AXIS BLOCKS THE RETIRE LANE PERMANENTLY ON macOS.** There is **no `/proc`**
> ⇒ `held=unknown` (`scripts/maintenance/retire_stage_trees.sh:433`), `proc_reason` (`:437`),
> and the verdict is **REFUSE** (`:446`) ⇒ **nothing ever classifies as RETIRE there** ⇒ **a
> macOS nest's disk is a ONE-WAY RATCHET** (≈1.16 GB per stage worktree per release — POK
> `disk-churn-03-stage-worktree-per-release`).
>
> **(iii) LANE WORKTREES HAVE NO RULED DISK CLASS — AND THIS ONE IS NOT PLATFORM-SPECIFIC.**
> Reclaiming a lane worktree runs through the **skill procedure**
> (`agents/giter/skills-template/worktree-reclaim.md`); `reclaim-archive` is a **protected PATH +
> skill procedure, not a script**; `scripts/maintenance/disk_class_budget.py` is **advisory
> only**. ⇒ **A nest's own lane-worktree reclamation is a PROCEDURE, not a tool, on every
> platform** — on Linux as much as on macOS, even though Linux's *stage-tree retire* lane is
> automated.
>
> **⇒ WHAT IS PLATFORM-SPECIFIC.** Reason (iii) is **NOT** platform-specific — the procedural gap
> is identical on Linux. What **IS** platform-specific is that **on macOS there is ADDITIONALLY
> NO AUTOMATED PATH AT ALL**: on Linux the retire lane can still **clear** a tree (the `/proc`
> oracle is `blocking`, §8.4 row (a′)); on macOS it can only **REFUSE and ESCALATE**.
>
> **⇒ THE ONE RULING THAT MUST COVER BOTH PLATFORMS — the question the map leaves to the
> owner:** *"may a nest that cannot reclaim its own disk serve at all?"* On Linux the answer is
> *yes, with a named procedure for the lane-worktree class*; on macOS it is *yes only with the
> operator permanently in the loop*. **The map does not answer it** — §8.4 rows (a′)/(b)/(c) and
> §8.6 carry it — **but the cleanup/retire capability does NOT carry to macOS unchanged**, and a
> macOS ruling that assumes it does is assuming a tool that does not exist.

### 8.5 S-5 — THE macOS ORACLE IS AN IMPLEMENTATION LANE OF ITS OWN

**The D2 grant is Linux-scoped** (one named one-shot helper unit, one capability, a
root-owned **sha256-pinned** census script for the Linux helper). The **macOS oracle is
a separate implementation lane** with a **different privilege shape** (root-or-nothing —
no capability model to narrow it) and a **different cost profile** (per-pid `lsof`).

⇒ **This map delivers the SEAM, the FIDELITY TARGET and the MEASUREMENT** — the
`CensusSource` interface, the completeness rule (`complete == (visibility == "full")`,
else REFUSE), the three members the oracle must see (cwd, exe, cmdline), the boundary
symmetry (§4 B4, S-1), the blocking-vs-advisory ruling (S-3), and the cost estimate — so
that the **D2 lane and a future macOS lane agree on the interface and the rule** rather
than each inventing one. **The macOS oracle lane is RECOMMENDED AS A SEPARATE
COMMISSION; this map does not implement it.**

### 8.6 ✅ ANSWERED (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override) — A11 — **WHAT WOULD A PROVEN-EQUIVALENT macOS ORACLE REQUIRE?**

**✅ THE QUESTION IS ANSWERED (front-door ruling, delegated authority, 2026-12-08 — the Emperor may override).**
The question was in one line: **what would a macOS oracle have to observe to be
PROVEN-EQUIVALENT to the Linux `/proc` oracle** — i.e. to cover the **non-CWD file
descriptor** class that `lsof -d cwd` misses (A7) — and **what does each candidate cost in
privilege?**

**THE FOUR-PROPERTY SPEC — what a proven-equivalent macOS oracle must meet:**

1. **COMPLETENESS** — every open fd of the target process, not a sampled or truncated view.
2. **ATTRIBUTION** — each fd maps back to the lane's own process identity (pid + executable path + uid), so the reclaim path can distinguish *"this fd belongs to the lane I am retiring"* from *"this fd belongs to something else"*; **PATH-RESOLVED, never inode-resolved**.
3. **SELF-SERVICEABILITY** — obtainable by the daemon user **WITHOUT an entitlement only Apple can grant**.
4. **DETERMINISM UNDER THE FENCE** — the same read can be taken twice and compared, so *"the lane closed everything"* is a **CHECK**, not a claim.

| Candidate | What it observes | Privilege story | Cost / constraint |
|---|---|---|---|
| **(a) A DIFFERENT MECHANISM — a containment layer** (per-lane sandbox observable BY CONSTRUCTION) | Every lane process runs **inside a per-lane sandbox** whose open-file set is **observable BY CONSTRUCTION** | Depends on the sandbox primitive — no host-wide read privilege | **The only candidate that changes the PROBLEM rather than the PRIVILEGE** `[REASONING]` |
| **(b) `proc_pidinfo` / libproc** (`PROC_PIDLISTFDS` + `proc_pidfdinfo`) | **The same information without shelling `lsof`** — the fd list and per-fd info, natively | 🔴 **still needs root / an entitlement for OTHER users' processes** `[PLATFORM]` | A native-API path (no subprocess per pid) — cheaper than (a), same privilege class `[REASONING]` |
| **(c) `lsof` AS ROOT over every pid's FULL fd set** | **Covers the non-CWD fd class** — the hole A7 identifies. `lsof -p PID` (all fds), not `lsof -d cwd` | 🔴 **root-or-nothing** — no capability model to narrow it `[PLATFORM]`; a **root-equivalent read over every process** — **materially larger than `CAP_SYS_PTRACE` on a named one-shot unit** | Slow (per-pid); the privilege surface is the whole host's process table `[REASONING]` |
| **(d) The EndpointSecurity family** (`ES_EVENT_TYPE_NOTIFY_OPEN`/`CLOSE` or `AUTH_OPEN`) | **Sees opens BY CONSTRUCTION** — an event stream, not a snapshot; it is the *strongest* fidelity candidate | 🔴 needs an **Apple-granted entitlement** (`com.apple.developer.endpoint-security.client`) that is **NOT self-serviceable** | **A distribution / SIP problem, not a code problem** `[PLATFORM]` — it cannot be solved by this nest's own engineering |

**THE FOUR CANDIDATES, ORDERED AGAINST THOSE PROPERTIES:**

| Candidate | Against the four properties |
|---|---|
| **(a) per-lane sandbox observable BY CONSTRUCTION** | **STRONGEST** — no privilege needed, and the observable **IS** the isolation boundary |
| **(b) `proc_pidinfo` / libproc** | per-process, **PARTIAL ATTRIBUTION** (no cross-process listing without privilege) ⇒ **FAILS property 1** for other processes |
| **(c) `lsof` as root over full fd sets** | the **CLOSEST ANALOGUE** to `/proc`, complete-enough, but a **SNAPSHOT** with a race window and a separate tool invocation ⇒ must be **PAIRED WITH A SECOND READ** for the before/after proof (property 4) |
| **(d) EndpointSecurity** | **EXCLUDED FROM THE SELF-SERVICE LANE** — it is a **monitoring API rather than an enumeration API**, and its entitlement is **not self-serviceable**; it may serve the **OPERATOR-ESCALATED** lane only |

**⇒ CONSEQUENCE (verbatim):** a macOS nest's retire lane stays a **PERMANENT NO-OP until properties 1+2+3+4 are all demonstrably met.** "Not yet" is the honest verdict — a permanent no-op, never a fake green.
---

## 9. COULD NOT DETERMINE

**Consolidated from all lanes (lane A's ten items, lane C's nine items, lane B's ten
items, and the architect's own).** *(closure pass C-4c: lane C's former item 13 — the
code-only hit counts — is NOT a could-not-determine: §3.1 determines them exactly under a
published filter; it was removed and the list renumbered.)*

### From lane A (lifecycle / containment / census / memory / boot-epoch)

1. **Which polkit rule authorized the `probe-ramguard*` probe** — `/etc/polkit-1/rules.d` was unreadable to an unprivileged observer; the in-repo rule does not match the probe's unit name.
2. **Whether the transient-unit authorization is persistent** across reboot / session change / polkit change (explicitly unproven on the branch).
3. **Whether the host's `NOPASSWD:ALL` for `nea` is intended or a drift** — corroborated live today (`sudo -n -l`), but its provenance is out-of-repo.
4. **The `MemoryOOMGroup=` atomic-group-kill guarantee** — unsupported by this systemd 255.4 build, so untestable.
5. **The per-call overhead of the transient-SERVICE path** (only the scope path was timed, ~43 ms).
6. **Which mechanism produced the Dec-7 OOM population** — a `setsid` wrapper, an unregistered spawn path, and a restart orphan are all consistent.
7. **The live unit's current `MemoryMax`** — the runbook records `infinity` as of 2026-11-11; **no `systemctl` was run** (read-only mandate).
8. **Whether `wt.active.*`/`wt.claim.*` DB rows are bridged to the census file** — the bridge does not exist in-repo.
9. **The exact owner of the 2026-12-08 class-1c ruling** — it exists only in project history; no plan file, no ref, no commit.
10. **Whether the branch's macOS/Windows enforcers are planned or aspirational** — `base.py:61-64` names them, `platform/__init__.py:131-143` refuses them.

### From lane C (paths / temp / census / portable core / deps / Go)

11. **`mcps_client`'s GOOS matrix / goreleaser targets** — the client repo is not on this host; only planning-doc evidence (`.agents/shared/planning/mcps-gateway-interop/`). **The one real question — DOES THE REMOTE HAND BUILD AND RUN ON macOS/Linux/Windows — IS UNANSWERED.**
12. **Windows feasibility, exhaustively** — beyond the `C:\` refusal-guard docstring (`daemon/tools/filesystem.py:177`) and `service_spawner.py:268 NotImplementedError`, no exhaustive Windows sweep was run. **Absence of evidence is not proof of absence.**
13. **`O_CLOEXEC` exposure** — never used explicitly; whether any FD leaks across exec was not audited (subprocess uses `close_fds=True`).
14. **The exact count of DB `with_for_update` sites** — a representative list only (~12 files).
15. **`metrics_textfile_dir`'s `$INSTALL_DIR` token resolution** — the exporter site at `daemon/config.py:917-921` was not read down.
16. **Whether `disk_class_budget.py`'s `shakedown-fleet-tmp` reclaim actually executes in production** — the class definition is mapped, the execution path was not traced.
17. **RUNTIME BEHAVIOUR on non-Linux hosts** — nothing was executed, imported, or installed (read-only mandate). **macOS/Windows semantics are INFERRED from source + upstream library behaviour, not observed.**
18. **`dev.sh` / `dev_with_mock.sh` / `scripts/deploy.sh`** — not read in full; `deploy.sh` shows no direct `systemctl` use (grep) but its delegation was not traced.
19. **Sibling-lane overlap** — the RAM-guard / /proc / boot-epoch and upgrade-shell facets are owned by the sibling lanes.

### From the architect's own verification

20. **Whether the macOS nest's *boot-time* gap is acceptable.** The deployment doc's own position — *"gui agent logs in with the user … equivalent in practice"* (`docs/deployment.md:335`) — is a **single-operator** assumption. Whether the production-nest ruling accepts it, or requires a LaunchDaemon, is the owner's call (N-4). **The map does not assume.**
21. **The `Windows` service-hosting product** (pywin32 / nssm / winsw) is **not chosen** — no `winsw`/`nssm`/`.wxs` artifact exists anywhere in the tree. Under the ruling Windows is a future target, so this is **not** a now-item.
22. **The exact accounting for the *fleet aggregate budget*** — no in-tree data exists to size it against (the ceiling is per-execution and the sum is unbounded, `guard.py:364`); the sizing method is part of the N-7 decision.
23. **The durable budget-snapshot channel's on-disk format and its consumer contract** — **THE CHANNEL IS NAMED, IN FLIGHT (job `2dff6155` — commission-sourced, no in-tree record), NOT IN TREE.** (1) `grep budget_snapshot|snapshot_publisher|publish_budget` over `daemon/` + `scripts/` ⇒ **0 hits** — no such publisher exists in this tree; (2) the only in-tree RAM-guard channel is `daemon/services/ram_guard_events.py` — an **in-process event-bus emitter** with **explicit DROP semantics** (`ram_events_dropped`, `:51`, `:116-117`) — **not durable, not outside the daemon**; (3) `scripts/protection/ensemble-install-snapshot.service` is a **root hardlink snapshot** — a **DIFFERENT mechanism**. The map **names** the channel as the macOS lane-visibility surface (§2.4) but does **not** specify it. **A macOS-nest builder must NOT conclude lane visibility is already covered.**
24. **Whether the `turn-budget` step counter's trip signal lands on the *same* channel artifact** — the front door states it is told to ride the same channel; **not verified in-tree**.

### From lane B (shell substrate + tool vocabulary)

25. 🔴 **The Go build surface** — no Go code in this tree; `llm-supervisor-proxy` lives outside the worktree.
26. 🔴 **Windows** — no prior art beyond `daemon/tools/bash.py:741` (`taskkill`) and `daemon/services/workspace_guard.py:140` (`os.name == "nt"`).
27. 🟡 **Whether the missing `locked` refusal is deliberate or a defect** (parsed at `scripts/maintenance/retire_stage_trees.sh:484-485`, absent from every `reasons.append` `:412-445`).
28. 🟡 **Whether an Option B promote-success hook exists outside this repo** (scheduler / timer / ari turn instruction).
29. 🟡 **Which "3 exclusions" was meant** — the 3-member protected set, the 5-item S3 list (`docs/runbooks/stage-tree-lifecycle.md:304-312`), or the 6-item RULE-3(c) list (`agents/giter/skills-template/worktree-reclaim.md:112`); all three are reported.
30. 🟡 **What "D14" denotes** — every hit is the tool-layer/repository boundary; there is no worktree-lane D14.
31. 🟡 **`disk_inflight_detector.py` /proc** — 36 "proc" substring hits are job-state vocabulary; the absence was recorded on a **partial** read.
32. 🟡 **The D4 × dirty-tree interaction** — D4 is computed from the porcelain HEAD sha (`scripts/maintenance/retire_stage_trees.sh:404-406`) while dirtiness is a separate axis (`:391,:422`); the interaction is unstated in code.
33. 🟡 **Per-pack GNU counts are substring-based**; the code-line recount (12/24/13/3) is the stricter figure.
34. 🟡 **DISPATCH DISCREPANCY: `tests/packs/run_tests_scrubbed.sh` does NOT exist** — the scrubbed runner is **`scripts/run_tests_scrubbed.sh`** (370 lines). Flagged as a dispatch discrepancy, not a gap.

### The two content axes carried as `single-author-unverified` (O-2)

*These are NOT could-not-determine items in the ordinary sense — they are **content claims this
map refuses to assert**, because only a **READ** (not a grep) can settle them. They are carried
**unchanged** from §0 and restated here so that §9 is complete. **"Not found by grep" and
"proven absent" are SEPARATE COLUMNS** and are never merged.*

| # | Content axis (unchanged) | Status | Not found by grep | Proven absent |
|---|---|---|---|---|
| **(a)** | **D4-latent — the D4 teach into the sweeper artifact**: whether `agents/maintenancer/skills-template/lane-disk-sweep.md` actually carries the **D4 refusal rule** | `single-author-unverified` | **YES** — `grep -c 'D4'` on that file = **0** | **NO** — the file **DOES** carry a canonical refusal-clause scheme (`:32`, `:37-38`, `:43`, `:60-62`); whether the D4 rule is taught **under another name** requires a **READ**, not a grep |
| **(b)** | **The attestation deny-cap on the api path**: whether `ATTESTATION_RUN_DENY_CAP` is actually **installed on the api path** | `single-author-unverified` | **YES** — `grep -c 'ATTESTATION_RUN_DENY_CAP' daemon/api.py` = **0** (8 hits in `daemon/graph.py`: the class-var install `:5483`, the gate `:5908`) | **NO** — `daemon/config.py:971-973` states the cap is *"installed at boot by the daemon entry points"*, i.e. the install may run through `daemon/__main__.py` rather than literally inside `api.py`; **the install path was not traced** |

**Two of the owner's decisions rest on unverified axes** — (a) and (b) above are
`single-author-unverified`.

**Cross-lane coupling (O-4):** the journal's `current` / `previous` role fields are **RESTORED**
(`current='v0.32.38'`, `previous='v0.32.35'`, `in_flight=None` — measured 2026-12-09 **02:36:27Z**,
front door; corroborated **01:01:30Z**, sonic-leader) ⇒ that precondition is **SATISFIED**. The
live journal is `/home/nea/agents-ensemble/releases/state.json`; the **DEMO** nest's
`/home/nea/agents-ensemble-demo/releases/state.json` is a **SEPARATE LEDGER**
(`current='v0.16.3'`, `previous='v0.16.2-demo-e2e'`) into which **prod roles must NEVER be
restored**. The reclaim lane's one-shot verdict is **IN and it FAILED** (**REVIEW: PASS + TEST:
FAIL ⇒ SONIC-VERDICT: FAIL**, front door 2026-12-09) ⇒ the subject `8bd60490c` **does NOT land**
and **the SEAM FENCE is still OPEN** — to be provided by the finisher's branch on its own gate
(it does **not** block this document: three paths, none under `scripts/`). What remains
outstanding is **the fence** and the **integrity preflight re-run against the FINAL TIP** — a
preflight asserting a stale role value would fail for the **WRONG REASON**. This map's earlier
"the verdict is outstanding" wording is **SUPERSEDED**. Full statement in §7.2.

**Lane B is fully appended** (verbatim in `inventories.md` under "Lane B — shell substrate
+ tool vocabulary", between the `<!-- LANE-B-BEGIN -->` / `<!-- LANE-B-END -->` markers).

---

## 10. RECEIPTS INDEX

**Key anchors, grouped by seam.** The raw inventories are in
`.agents/shared/planning/portability-seam-map/inventories.md`.
Branch-relative receipts carry the `@fix/ram-guard-tool-level:70600d6ac` stamp and
**must be re-stamped after a rebase** (leader decision D1).

### R-S1 — Service lifecycle / stability contract (§2, B1)

| Anchor | What it proves |
|---|---|
| `scripts/systemd/ensemble-daemon.service:104-125` | The unit **template**: `Type=simple`, `User=__USER__`, `Restart=on-failure`, `RestartSec=10`, `RestartPreventExitStatus=78`, `SuccessExitStatus=143`, `KillMode=mixed`, `StandardOutput/Error=journal`, `TimeoutStopSec=90`, `Environment=MALLOC_ARENA_MAX=2`, `WantedBy=multi-user.target`. **Verified: no `WatchdogSec`, no `OOMPolicy`, no `MemoryMax`, no `Delegate`, no `Group`.** |
| `scripts/systemd/ensemble-daemon.service:77-79,122` | *"NO WatchdogSec — deferred by design"* — P1 is a **deferred** choice, not an oversight |
| `scripts/upgrade/adopt-unit.sh:36-47,295,401-419,413` | The unit is a **GENERATED artifact**; naming rule `ensemble-<slug>.service`; `User=` never root by default; torn-substitution guard |
| `scripts/upgrade/adopt-unit.sh:247-277` | The polkit blocker (🔴) — the unit-management grant is **enforced**, and `probe-ramguard*` **does not match** the in-repo regex |
| `scripts/upgrade/adopt-unit.sh:568,578` | `systemctl daemon-reload`; `systemctl enable --now` (**P4**) |
| `scripts/com.ensemble.prod.plist:121-130` | `RunAtLoad=true`; `KeepAlive{SuccessfulExit=false,Crashed=true}`; `ThrottleInterval=10` |
| `scripts/com.ensemble.prod.plist:95-125` | `Label=com.ensemble.prod`; `ProgramArguments=/bin/bash <INSTALL>/launcher.sh`; the **explicit `PATH`** (launchd supplies a minimal default) |
| `scripts/com.ensemble.watchdog.plist:50-85` | `Label=com.ensemble.watchdog`; `StartInterval=300`; **no `KeepAlive`**; `RunAtLoad=true`; logs → `data/watchdog.log` |
| `scripts/watchdog-watcher.sh:6-15,404-407` | The P1 observer: probes **`/livez` only**, every 300 s, alerts after 600 s, **never restarts, never signals** |
| `scripts/watchdog-watcher.sh:7,90` | The 300 s interval and the 600 s absence threshold |
| `daemon/api.py:7509-7523` | The **`/livez` handler** — a trivial event-loop probe (*"zero database access, zero component checks"*) ⇒ **a dead lane does not dim it**. ⚠️ `:7484-7499` is the MCP kb mount + the `/` UI route, **not** the probe |
| `daemon/api.py:7509,7525` | `/livez` + `/readyz` route lines |
| `daemon/services/readiness.py` | The readiness composite |
| `docs/deployment.md:126,191,352,680` | The macOS watchdog is specified as **notify-only**; the GAP-1 latch **did not ship** |
| `docs/deployment.md:326` | The **P2** mapping row (systemd ↔ launchd) |
| `docs/deployment.md:328` | **GAP-2** — `SuccessExitStatus=143` is **INVERTED** on launchd |
| `docs/deployment.md:329` | **GAP-3** — no `TimeoutStopSec`; the budget is `CHILD_STOP_WAIT_S=70` |
| `docs/deployment.md:335` | The **P4** mapping row — *"gui agent logs in with the user … no `Persistent=true` catch-up"* |
| `docs/deployment.md:237` | The topology row: supervisors per environment; the Stage-2 root **LaunchDaemon** path |
| `docs/deployment.md:232-243` | The unified topology table |
| `docs/deployment.md:317-318` | *"The VM's systemd unit is the canonical model; the Mac's launchd jobs are a direct port with three mapped gaps"* + the one-supervisor-model rule |
| `docs/deployment.md:584-611` | The **launchd-aware promote lane** (D2a) — bootout → swap → bootstrap → verify → health gate |
| `docs/deployment.md:970` | The VM's blanket `NOPASSWD:ALL` (out-of-repo provenance) |
| `docs/deployment.md:1004` | `journalctl -u ensemble-main` — the VM log surface |
| `docs/runbooks/systemd-adoption.md:423-441` | The polkit rule: `manage-units`/`manage-unit-files`/`reload-daemon`, regex `^ensemble-[0-9A-Za-z@._-]+\.service$`, group **`ensemble-admins`**, local subjects only |
| `docs/runbooks/systemd-adoption.md:683-686,691-693` | `WatchdogSec` deferred; `StartLimitBurst` defaults 5/10s relied upon |
| `docs/runbooks/ram-guard-and-unit-bounds.md:146-159` | **6 real kernel OOM deaths**, each a different PID ⇒ the unit demonstrably restarted each time (**P3 proof**) |
| `docs/runbooks/ram-guard-and-unit-bounds.md:177-180` | *"the documented three-layer protection has only its inner layer built"* |
| `docs/runbooks/ram-guard-and-unit-bounds.md:238-239` | The runbook's own arithmetic: **no unit cap is feasible on this host** at any `C`, any `R` |
| `docs/runbooks/ram-guard-and-unit-bounds.md:132-134` | Live effective `MemoryMax/MemoryHigh/MemorySwapMax` = `infinity` (as of 2026-11-11) |
| `docs/incidents/2026-11-14-macos-launchd-handback-halt.md` | The real macOS production incident (dual-supervisor race, `EADDRINUSE`, bootout hand-back failure) |
| `Makefile:358-379,426-455` | The macOS deployment path: `make install` → `make plist-install` → `~/Library/LaunchAgents/` → `launchctl bootstrap gui/$(id -u)` |
| `Makefile:11-16,22` | `INSTALL_DIR` **EMPTY BY DEFAULT** (*"INERT BY DEFAULT, incident 2026-11-09"*) — refuses rather than guesses |
| `launcher.sh:52-59` | `CRASH_BACKOFF_BASE_S=10`, factor 2, cap 300; `BUDGET_MAX_CRASHES=5`/600 s (the in-loop supervisor) |
| `launcher.sh:6102` | `cd $INSTALL_DIR` — the **CWD discipline** that makes the path defaults work |

### R-S2 — Process containment / RAM guard (§4 B2, B3)

| Anchor | What it proves |
|---|---|
| `daemon/services/ram_guard/` (8 modules) | The guard is **in tree** at `db0c61521` |
| `daemon/services/ram_guard/ceiling.py:72-92` | The host-memory source: `/proc/meminfo` → **`MemTotal`** (not psutil, not `os.sysconf`, not `MemAvailable`) |
| `daemon/services/ram_guard/ceiling.py:171-193` | Effective total = `min(MemTotal, cgroup_limit)` |
| `daemon/services/ram_guard/ceiling.py:196-199`, `:45`, `:48` | Ceiling = `max(64 MiB, 70 %)` — floored, never upper-clamped |
| `daemon/services/ram_guard/ceiling.py:51,226-235` | The 3072 MiB fallback + exactly one WARN, never raises |
| `daemon/services/ram_guard/guard.py:202-211` | The ceiling is resolved **once** at `RamGuard.__init__` |
| `daemon/services/ram_guard/guard.py:364` | 🔴 **Every concurrent execution gets the same ceiling — the sum is unbounded. NO fleet budget exists in tree.** |
| `daemon/services/ram_guard/guard.py:354-355,384-387` | The exemption posture (absent leader ⇒ no record; unreadable leader ⇒ measure-only) |
| `daemon/services/ram_guard/verdict.py:278-285` | The kill threshold is `total >= ceiling` (**inclusive**) |
| `daemon/services/ram_guard/verdict.py:291-305,308-320` | The **re-arm ratchet**; the +128 MiB re-confirm governor |
| `daemon/services/ram_guard/tree_reader.py:129-146` | The **`setsid` escapee** shape — *"`members_unreachable`, never in `members_killable`"* |
| `daemon/services/ram_guard/tree_reader.py:454-467` | The PSS confirm from `smaps_rollup`, **kill path only** |
| `daemon/services/ram_guard/ladder.py:195-196` | `platform_supported()` — **the only** `sys.platform` gate, shared by boot and registration |
| `daemon/services/ram_guard/ladder.py:188-196` | The gate is `platform.startswith("linux")` ⇒ **the guard is Linux-only by construction** |
| `daemon/services/ram_guard/ladder.py:499,627,640-646,649` | `os.killpg`: SIGTERM → grace → rescan → SIGKILL; `killpg(pgid,0)` as a liveness probe |
| `daemon/api.py:5546,5547-5551` | The guard is **INERT off Linux** ⇒ **a macOS nest today has NO memory ceiling** |
| `daemon/models/resource_monitor.py:41` | `resource_limit_policy` is **empty by design** in v1 |
| `daemon/config.py:1278-1290` | An explicit ceiling is validated `[64, 65536]` MiB and **aborts boot while ON** |
| `tests/tools/test_auto_kill_integration.py:1821-1831,1837-1911,1918-1970` | The **setsid** escape, tested (*"`killpg` cannot reach a setsid escapee"*) |
| `daemon/services/ram_guard/platform/base.py:49-68@fix/ram-guard-tool-level:70600d6ac` | The **portable seam itself**: `MemoryInfo` + `MemoryEnforcer`, the wrapper-inside-the-handle rule, and *"the privilege required is a property of the DEPLOYMENT … never of the code"* |
| `daemon/services/ram_guard/platform/memory_info.py:8-10@fix/ram-guard-tool-level:70600d6ac` | The `MemTotal` → **`MemAvailable`** reversal and its rationale |
| `daemon/services/ram_guard/platform/__init__.py:131-143@fix/ram-guard-tool-level:70600d6ac` | `resolve_enforcer` **REFUSES** non-Linux (fail-closed) |
| `daemon/services/ram_guard/budget.py:8-14@fix/ram-guard-tool-level:70600d6ac` | The fleet-budget ledger and the defect it names |
| `daemon/services/ram_guard/platform/linux_cgroup.py@fix/ram-guard-tool-level:70600d6ac` | The Linux transient-sibling-service enforcer |
| `daemon/services/ram_guard/platform/linux_proc.py@fix/ram-guard-tool-level:70600d6ac` | The proc-backed enforcer (+`by_sid`) |

### R-S3 — Process / file census (§4 B4)

| Anchor | What it proves |
|---|---|
| `scripts/maintenance/disk_reclaim_eligibility.py:1777-1865` | `read_process_table()` — the liveness scan |
| `scripts/maintenance/disk_reclaim_eligibility.py:1784-1787` (docstring: **224 of 283** `/proc/*/cwd` links unreadable to `nea`) + `:1787-1788` (the fail-closed RULE) | ⇒ *"NOTHING CLASSIFIES RETIRE ON THIS HOST TODAY"* |
| `scripts/maintenance/disk_reclaim_eligibility.py:1800-1801,1837-1841` | `ProcessTable(visibility="partial")` / `unreadable_cwd` — **fail closed** |
| `scripts/maintenance/disk_reclaim_eligibility.py:1146-1151,1341-1357` | The **REFUSE** decisions (`LIVENESS_UNKNOWN`, `OWNERSHIP_UNKNOWN`) |
| `scripts/maintenance/disk_reclaim_eligibility.py:1778` | The injectable **`proc_root`** seam |
| `scripts/maintenance/disk_reclaim_eligibility.py` | **Zero** platform-specific imports — the purest module in the seam |
| `scripts/maintenance/retire_stage_trees.sh:96,109,282-293` | The **OWNERSHIP** axis (`--census FILE` / `ENSEMBLE_WT_CENSUS`) — *not* the liveness seam. The **LIVENESS** seam is `CensusSource` via `PROC_ROOT` / `--proc-root` (`:97,110`) |
| `scripts/maintenance/retire_stage_trees.sh:97,110`, `scripts/upgrade/lib.sh:12090` | The injectable `proc_root` on the shell side |
| `scripts/maintenance/retire_stage_trees.sh:302-303,344-365` | `proc-census-unreadable:<Exc>` + `unknown-held` refusal — **fail closed** |
| `scripts/upgrade/lib.sh:12044-12080,12046-12047,12326-12333` | The release-dir liveness holder ⇒ **rc 2** ⇒ `retention_refuse reason=live-process-holding-release` |
| `scripts/upgrade/lib.sh:12056-12057` | The per-link blind spot (a per-link readlink failure ⇒ `target=""` ⇒ skipped, **not** completeness-gated) |
| `daemon/services/port_holder.py:87-101,200-204` | The only fd-walker; **fail open** by design (`:9-12`) |
| `daemon/services/port_ownership.py:358-413,361-362` | Foreign-owner refusal **on positive proof only** (`:3-6`); **fail open** |
| `daemon/services/port_ownership.py:135-142` | The **one POSIX-absolute runtime write** — `/tmp/ensemble-port-claims-{os.getuid()}`; **two seams in one line** |
| `daemon/repositories/shared_meta_kv/models.py:49`, `daemon/tools/shared_meta_kv_tools.py:49` | The KV census store and its only writer |
| `scripts/protection/ensemble-treecheck.service:11-13`, `ensemble-install-snapshot.service:11-13` | The **two existing root one-shot units** — the template for the census helper (they do **no /proc reads**) |

### R-S4 — Log retention (§4 B5)

| Anchor | What it proves |
|---|---|
| `scripts/maintenance/disk_class_budget.py:287-300` | The **advisory-only** `journald-vacuum-keep-1GiB` entry; `guard="none"` (`:291`); `needs="… until then the 1 GiB budget is NOT enforced"` (`:292`) |
| `scripts/maintenance/disk_class_budget.py:295` | `journalctl --disk-usage` = 3.7 G |
| `daemon/tools/upgrade_journal.py:5520,5529,5563` | `shutil.which("journalctl")` + a bounded excerpt |

### R-S5 — Paths, temp, containment (§4 B7)

| Anchor | What it proves |
|---|---|
| `daemon/api.py:947-951` | `ENSEMBLE_DATA_DIR` > `DATA_DIR` → `./data` |
| `daemon/config.py:9570` | `ENSEMBLE_CONFIG` → `./config.yaml` (CWD-relative) |
| `daemon/ensemble_config.py:25,130` | The DB URL: TCP `postgresql+asyncpg://…`, default host localhost, **no unix-socket default** |
| `daemon/ensemble_config.py:33-36` | The **CWD-relative SQLite defaults** (defect **D-2**) |
| `daemon/ensemble_config.py:55-69` | `ensemble.json` inherits the data dir |
| `daemon/logging_setup.py:81` | `DAEMON_LOG_DIR` → `./data/logs` |
| `daemon/loader.py:445-449`, `daemon/manager.py:5483-5488` | `agents/` definitions are `__file__`/exe-relative — **not** home-derived |
| `scripts/upgrade/lib.sh:989-1031,1030` | `INSTALL_DIR`/`UP_TARGET`; `$HOME/<name>` default (home-derived) |
| `daemon/tools/upgrade_tools.py:394,407-440,376,496-510` | The daemon-side install-dir resolver; canonical names; the **frozen** `exe.parent.parent.parent` derivation |
| `launcher.sh:163-195` | `resolve_install_dir()` — `ENSEMBLE_INSTALL_DIR` first |
| `scripts/maintenance/disk_sweep_fence.sh:657-660` | The literal `/home/nea/reclaim-archive` — the **archive root has NO resolver** |
| `scripts/protection/ensemble-promote:83-84` | The one genuinely hard-coded host path in the tree (`INSTALL_DIR`, `DEV_LANE`) |
| `daemon/services/workspace_guard.py:121-131` | `_normed_contains` — the **existing** macOS/Windows-aware containment helper (`os.path.normcase`) |
| `daemon/services/workspace_guard.py:135-143` | The temp allowlist: `/tmp` **and** `/private/tmp` **and** `/var/tmp` + a Windows `SystemDrive`/`TEMP`/`TMP` branch |
| `daemon/tools/prompt_artifacts.py:223-233` | normcase + `relative_to` — the second normcase user |
| `daemon/tools/access_memory.py:210` | 🔴 **THE LIVE DEFECT** — a prefix-string `startswith` with **no trailing separator** |
| `daemon/services/live_views.py:1334-1335`, `daemon/tools/view_write.py:437-438`, `daemon/tools/doc_write.py:147-149`, `daemon/tools/comment_edit.py:153`, `daemon/tools/wedge_capture.py:247-248`, `daemon/tools/system_log_tools.py:165,202,239-249` | The **component-aware** containment sites already in place |
| `daemon/services/maintenance_task_verifiers.py:309-310`, `daemon/services/project_skill_source/manifest.py:197`, `daemon/routers/maintenance_reports.py:200-201` | The **prefix+sep** sites (realpath, Linux-only derivation) |
| `daemon/services/context_tools.py:36,39`, `daemon/tools/knowledge_tools.py:537,625` | The durable-artifact-in-temp case — **no TTL/sweep**; the `Path("/unknown")` fallback (Windows drive-root hazard) |
| `root conftest.py:57-59,88-93` | `ENSEMBLE_PYTEST_SCRATCH_ROOT` — **already** env-overridable (a harness seam; `tests/conftest.py` does **not** read it) |
| `tests/unit/test_instance_read_shakedown_defects.py:788,795-804` | `/tmp/shakedown-fleet-*` — a **test-fixture** class with cleanup |
| `scripts/install-dir-guard.sh:141,544,554,557` | The portable home-resolution chain: `getent` → `dscl` → `/home/$SUDO_USER` (macOS-aware) |
| `scripts/install-dir-guard.sh:106,644,777` | `/opt/ensemble` — the Stage-1 Mac relocation target |
| `launcher.sh:474` | `/opt/homebrew` — macOS node discovery |
| `daemon/tools/filesystem.py:177,1740` | `C:\` (docstring only) and the **darwin case flag** `_LOCK_KEY_CASE_INSENSITIVE` |
| `daemon/services/file_change_monitor.py:19-20` | The **only** `watchdog`-library import in the daemon — the noun trap |
| `daemon/tools/doc_write.py:176`, `daemon/tools/comment_edit.py:179`, `daemon/tools/inner_soul.py:491`, `daemon/services/retry_scheduler.py:45` | The **4 `fcntl.flock` sites** (the `FileLock` adapter's target) |

### R-S6 — Boot identity (§4 B9)

| Anchor | What it proves |
|---|---|
| `daemon/services/boot_epoch.py:91-133,106-110` | The DB-clock capture — `SELECT now()` / `SELECT CURRENT_TIMESTAMP` — **already portable** |
| `daemon/services/boot_epoch.py:1,67,99-100,42-45,115-124` | *"Process-wide daemon boot epoch"*; process-global; first-capture-wins; `None` ⇒ stricter fallback |
| `daemon/api.py:1197-1199`, `daemon/manager.py:1778-1783` | The capture sites (lifespan; before the boot wipe) |
| `daemon/repositories/task/repository.py:64-82,6573,5037,2346-2400` | The classifier classes **1a/1b/2/3** (no 1c); the stale-clock clamp; the CAS stamp |
| `daemon/services/auto_continue_boot_pass.py:568-572,1262,1364-1366` | The boot-pass skip on `boot_epoch=None`; the class list |
| `daemon/services/auto_continue_boot_pass.py:1432` | 🔴 **Defect D-1** — `write_text` without `encoding=` |
| `.agents/shared/planning/auto-continue-running-after-restart/risk-register.md:26`, `decisions.md:244` | The Δ3/D24 precursor — a **SHOULD, deferred**, with a leader-ratified flip-condition |

### R-S7 — Release pointer (§4 B6)

| Anchor | What it proves |
|---|---|
| `scripts/upgrade/lib.sh:7283-7301` | 🟢 The **`uname -s` dispatch** — `mv -h -f` (BSD/macOS) vs `mv -T -f` (GNU/Linux). **macOS is FINE; the symlink problem is Windows-only.** |
| `scripts/upgrade/lib.sh:7308-7315` | The `current` pointer — `releases/<ver>`, a **relative symlink** |
| `scripts/upgrade/lib.sh:1530-1545` | The `releases/state.json` contract |
| `daemon/services/release_pointer_check.py:118-125,45` | Assumes `is_symlink()`/`os.readlink`; the `release-pointer-drift` warning is **non-blocking** |

### R-S8 — Platform-specific call sites (§5, and the A8 table)

| Anchor | What it proves |
|---|---|
| `daemon/services/upgrade_journal_sweep.py:805,857,812` | `systemctl_bin` default; `<pid>/cgroup` |
| `daemon/tools/upgrade_journal.py:4876,5520,5563,5916,5927-5928,6017-6092` | The systemctl / journalctl / systemd-run call sites; **`build_service_argv`** — the executor cgroup |
| `scripts/upgrade/boot_smoke.sh:385-447,438-439` | The **`--user` manager** and the transient-unit boot smoke (**boot-critical**) |
| `scripts/stop-ensemble.sh:479-552,489,498,731,753-819` | `pgrep`/`ps`/`lsof` — **no `/proc` at all** (header `:731`: avoids "/proc or /run/systemd reads on ANY platform") |
| `scripts/upgrade/lib.sh:12056-12057` | The `root` reader (the repo's only) |
| `daemon/services/resource_monitor/proc_readers.py:52,54,575-577` | A **guarded** `import resource` (Windows-safe) |
| `daemon/services/wedge_capture/collector.py:57` | A **bare, unguarded** `import resource` — a real (lazy) Windows import-time blocker, reached via `daemon/services/metrics_query/wiring/w1.py:535` |
| `daemon/tools/bash.py:736,740,827,841-852` | The Windows branch (`taskkill`, `is_unix = sys.platform != "win32"`) — the house already has **one** Windows fork |
| `daemon/__main__.py:967-975,598-600,856` | The uvicorn config (no `loop=`, no `workers=`, TCP only); the pre-bound listener handover; *"uvicorn handles SIGTERM and SIGINT automatically"* — **zero `signal.signal` handlers in `daemon/`** |
| `daemon/repositories/factory.py:226` | SQLite WAL (`PRAGMA journal_mode=WAL`) — assumes a local FS |

### R-S9 — Shell substrate + tool vocabulary (§4 B8, §5)

| Anchor | What it proves |
|---|---|
| `scripts/upgrade/lib.sh:7469,7495,12956` | The **`*_BIN` env-override → PATH-default** seam — `SYSTEMCTL_BIN`, `LAUNCHCTL_BIN`, `SYSTEMD_RUN_BIN`; rationale `:7491-7493` (*"PATH-resolved default so a PATH-injected stub drives scripted sequences (the mac-side test seam)"*) |
| `scripts/stop-ensemble.sh:742`, `scripts/upgrade/adopt-unit.sh:95` | The `SYSTEMCTL_BIN` twins |
| `scripts/upgrade/lib.sh:7287-7292` | The **`uname` dispatch rationale** — *"Unrecognized platforms refuse (fail-closed; we never guess)"* |
| `scripts/upgrade/lib.sh:524,961,4362,7296,12230` + `launcher.sh:618,2301,3322,3472,4174` + `pointer-alias-repair.sh:92` + `adopt-unit.sh:232` + `stop-ensemble.sh:770` + `install-dir-guard.sh:503` + `promote.sh:177` | The **13 `uname -s` dispatch sites** (families SELECTED, never `\|\|`-chained) |
| `scripts/upgrade/pointer-alias-repair.sh:78,86,113` | The **3 surviving CHAINED** GNU-first forms (noisy but functional) |
| `scripts/upgrade/executor_family.sh:630-641` | A capability **LADDER** (BSD `stat -f %m` → GNU `stat -c %Y`, numerically validated) — the safe pattern |
| `scripts/upgrade/lib.sh:985-986` (`_canon_dir`), `:6680-6760` (`_run_bounded`), `launcher.sh:3199+` (`_js_run_bounded`), `scripts/maintenance/disk_sweep_fence.sh:199-204,414-422` | The **L4 ladder layer** — *"no readlink -f on stock macOS"*, *"Why NOT GNU timeout(1)"* |
| `scripts/upgrade/lib.sh:978` + `:5080` + `:5288` | The ceremony's `_sha256()` = **`shasum -a 256`** (macOS-native, **no GNU fallback**); broader capability detection is a **follow-up** |
| `pointer-alias-repair.sh:72,108`; `disk_sweep_fence.sh:1226-1227`; `run_disk_inflight_detector.sh:118,138`; `security-audit/{scan-offline:92,provision:45,mirror-refresh:63}` | The **15 GNU `sha256sum`** sites — the bidirectional gap |
| `daemon/tools/bash.py:1506,1516` | `create_subprocess_exec` vs **`create_subprocess_shell`** — the agent shell is **`/bin/sh` (dash)**, **no `executable=` override** (0 hits), no login shell |
| `daemon/tools/bash.py:1416-1418` | `start_new_session=True` **only when `sys.platform != "win32"`** |
| `daemon/tools/bash.py` (0 hits for `preexec_fn`/`RLIMIT`/`resource.`/`prlimit`/`nice`/`ionice`) | The bash tool sets **NO rlimits** (C-5) |
| `daemon/tools/_systemctl_guard.py:202-209,211-217,219-240,242-283,284,291,294,300-311,429,432,442,446,476,446-560` | The **deny/intent guard** tables — the port site; **0 hits for `launchctl`** |
| `daemon/tools/bash.py:1388-1394,2053-2073` | The `pkill` overlay (ambient-only unless `ENSEMBLE_FENCED_TEST_CONTEXT`) |
| `scripts/upgrade/lib.sh:10023-10028,10037-10039` | **Darwin fail-closed** — `script`/`nohup` REFUSED; *"preflight must refuse (78)"* |
| `scripts/upgrade/lib.sh:10095-10110,10130-10135` | `supervision_classify` ⇒ **`LAUNCHD_MANAGED`** |
| `scripts/upgrade/lib.sh:9228-9270` / `:7587-7680` | `_supervision_launchd_bootstrap` (hand-back start) / `_supervision_launchd_bootout` (pre-flip stop) |
| `scripts/upgrade/lib.sh:7547-7580` + `:7556,7568,7527-7535` | The launchd **detection contract** — `launchctl list` 3-col dump → per-label `print` → whole-dump substring ⇒ exactly ONE job ⇒ `LAUNCHD_MANAGED:<label>`; zero/multiple/unresolvable ⇒ **rc 1 refuse** |
| `scripts/upgrade/lib.sh:7019-7045,9805-9810,9800` | `_supervision_launchd_drained` / `_supervision_launchd_job_pid`; a crash-looping job answers `pid=4294967295` |
| `scripts/upgrade/promote.sh:177-192` + `lib.sh:8170-8300` | The executor **self-detaches** into a transient one-shot LaunchAgent |
| `scripts/upgrade/lib.sh:1527-1555` + `:422` + `:7293-7310,7308` | The `releases/state.json` contract; `RETENTION_KEEP=3`; `atomic_flip` → `ln -sfn` → `mv -h`/`-T` |
| `launcher.sh:3467-3489` | The **byte-identical standalone twin** `_js_flip_current` |
| `ensemble.spec:132-152,114,8,42-113,115-123` + `scripts/upgrade/stage.sh:272` | PyInstaller ONE-FILE EXE; **no arch gate**; built **per-host, never cross-built** |
| `scripts/maintenance/disk_sweep_fence.sh:1` | The `#!/bin/sh` file — **`dash -n`-clean** (only `[[:space:]]` classes at `:954,:956,:957`); the earlier "with bashisms" label was FALSE; runtime audit OPEN (§5) |
| `scripts/upgrade/lib.sh:1987,3855`, `launcher.sh:1519,1827`, `executor_family.sh:540,546,565,588,698` | The **11 `BASHPID`** lines (**9 use-lines + 2 comment lines**) — 5 explicit `${BASHPID:-$$}`, **4 bare** (degrade by unset-expansion on bash 3.2) |
| `scripts/pytest_basetemp_proof.sh:538,539,857,858` | The only `declare -A` uses — a **TEST HELPER** |
| `scripts/run_tests_scrubbed.sh` (370 lines) | The **ONLY** scrubbed runner — `tests/packs/run_tests_scrubbed.sh` does **not** exist (dispatch discrepancy) |
| `tests/test_release_journal.sh:326-327,342-343,437,608,611-613` | The **L2 fixture PATH shim** — a real `launchctl` emulator driven by the **real** detection gate |

### R-S10 — The held oracle / census (sharpenings **S-1, S-2, S-3**)

> ⚠️ **Namespace disambiguation (review round 3, residual 24).** Three namespaces collide
> on "S". From here on: **R-S1 … R-S11** = the **RECEIPTS INDEX** (this section);
> **S-1 … S-5** = the **SHARPENINGS** (front-door addendum #3); **lane C's seam table** is
> cited as **"lane C S1–S9"** with the lane prefix. §10's subsection titles are renamed
> accordingly.

| Anchor | What it proves |
|---|---|
| `scripts/maintenance/disk_reclaim_eligibility.py:1777-1865` (+ `:1799-1808` numeric walk) | `read_process_table()` — the liveness scan: `cmdline` `:1811`, `cwd`+`exe` readlink `:1831-1834`, `stat` `:1848` |
| `scripts/maintenance/disk_reclaim_eligibility.py:1837-1841` | `unreadable_cwd` ⇒ `visibility="partial"` ⇒ **REFUSE** |
| `scripts/maintenance/disk_reclaim_eligibility.py:1784-1787` / `:1787-1788` | The docstring (**224 of 283** unreadable) / the fail-closed RULE |
| `scripts/maintenance/disk_reclaim_eligibility.py:1250-1258,1383-1392` | `census_read_is_complete = bool(rows)` — the ownership completeness rule |
| `scripts/maintenance/retire_stage_trees.sh:97,110` | `PROC_ROOT` + the **`--proc-root` TEST seam** — the snapshot transport |
| `scripts/maintenance/retire_stage_trees.sh:326-331,441` | `census_complete=False` ⇒ **verdict="REFUSE"** |
| `scripts/maintenance/retire_stage_trees.sh:433` | `held=unknown(proc-census-unavailable)` — the **escalation trigger** |
| `scripts/maintenance/retire_stage_trees.sh:96,109,282-293` | The **OWNERSHIP** axis (`--census FILE` / `ENSEMBLE_WT_CENSUS`) — *not* the liveness seam |
| `scripts/upgrade/lib.sh:12090` + `:12044-12080` | `ENSEMBLE_RETENTION_PROC_ROOT`; the retention probe reads `cwd`/`exe`/`root`/`cmdline` |
| `daemon/services/port_holder.py:87-101` | The **only** `fd/*` walker — **LISTENER ATTRIBUTION, not the census** |
| `daemon/services/port_holder.py:105-176` (+ `:5`, `:163`, `:176`) | `/proc/net/tcp{,6}` **only** — no `lsof`/`ss` arm; degrades with a WARNING |
| `daemon/mcp/stdio_wrapper.py:96` + `:205-215,783` | `_PROC_ROOT=Path("/proc")` → a **SILENT** no-op (`[]`) when absent |
| `scripts/maintenance/retire_stage_trees.sh:404-406` + `:417-418` | D4 = pure git (`git rev-list --count … --not --branches --tags --remotes`) |
| `scripts/maintenance/retire_stage_trees.sh:484-485,458,412-445` | `locked` **parsed and recorded but never appended to a reason** — the unenforced refusal |
| `agents/giter/skills-template/worktree-reclaim.md:112` + `agents/maintenancer/skills-template/lane-disk-sweep.md:162` | The **GNU-only idioms in the SKILL text** (the scripts already solve them) |
| `daemon/tools/upgrade_tools.py:5139-5140` | The **ARM-CLEAN misnomer** — the real check is `git merge-base --is-ancestor`; no architecture probe exists |

### R-S11 — The reclaim ruling (sharpenings **S-4, S-5**; D2 ruling **A7–A11**)

| Anchor | What it proves |
|---|---|
| `scripts/maintenance/retire_stage_trees.sh:433` | `held=unknown(proc-census-unavailable)` — the **LIVENESS** refusal (NOT `:441`, which is the ownership gate) |
| `scripts/maintenance/retire_stage_trees.sh:437` | `reasons.append(ctx.proc_reason())` — the partial-census ⇒ unknown-held arm |
| `scripts/maintenance/retire_stage_trees.sh:446` | `verdict = "REFUSE" if reasons else "RETIRE"` — the **verdict** line |
| `scripts/maintenance/retire_stage_trees.sh:285,290,292` | The **ownership** refusal vocabulary: `no-census-source` / `census-unreadable:<Exc>` / `census-not-a-json-object` |
| `scripts/maintenance/retire_stage_trees.sh:441` | The **OWNERSHIP** gate (`own_reason`) — the earlier liveness citation was mis-pointed here and is corrected |
| `scripts/maintenance/retire_stage_trees.sh:417-422` | The other REFUSEs: D4 `:417-418`, unpushed `:419-421`, dirty `:422` |
| `agents/giter/skills-template/worktree-reclaim.md:58,104-108,404-408` | The **protected PATH** + skill procedure (mode 700) — `reclaim-archive` is **not a script** |
| `scripts/maintenance/disk_class_budget.py:287-300` | The disk-class taxonomy (advisory; `journald-vacuum-keep-1GiB` at `:287-300`) |
| §6.3 | The **D2 lane's document ownership** — the helper-unit stanza, the capability grant, the pinned script, the devops handover |

---

*End of the PORTABILITY SEAM MAP. Read-only inventory; no code, no host changes, no
release, no live lane's design re-opened. Evidence appendix: `inventories.md` (same
directory).*
