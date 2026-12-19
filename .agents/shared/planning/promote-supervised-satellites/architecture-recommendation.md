# Architecture Recommendation — promote-supervised-satellites

**Commission:** `promote-preflight-supervised-satellites` (source job `444af3e6`, board `wi-a6590db9`)
**Worktree:** `/home/nea/ensemble-src-wt-promote-supervised-satellites` (branch `feature/promote-supervised-satellites`, base `1ffdb75c2` = origin/latest v0.32.93)
**Date:** 2026-12-19
**Status:** Complete — design only. No code changed, no promote, no stage run, no restart, no `systemctl` verb issued against any `ensemble-*` unit.
**Produced by:** Architect (controller) from six parallel analysis lanes: a 2-councilor council (`structural-design`, models `agentic` + `coding`) plus five skill-per-worker lanes (`security-design`, `data-flow-design`, `structural-design`, `trade-off-analysis`, `resilience-design`). All findings below are lane-reported and were adjudicated by the architect; adjudication decisions are marked **[ARCHITECT RULING]**.

---

## 0. Problem statement (verified evidence, quoted not re-derived)

`supervision_dualfight_check()` (`scripts/upgrade/lib.sh:10940`) halts the promote with **exit 78** (`:11075`) and fault token **`owned-pids-outside-unit-cgroup`** (`:11004`) when an owned pid's cgroup lies outside the supervision unit's `ControlGroup`. Check A's predicate is `lib.sh:10979-11005`, with the anchored match `"$cg"|"$cg"/*` at `:10996`.

The satellite `ensemble-views.service` runs a daemon whose cmdline is **byte-identical** to the main daemon's (`/home/nea/agents-ensemble/current/ensemble-prod` — same frozen binary, same path). `_supervision_owned_pids()` (`lib.sh:10055-10084`) tier 1a at `:10063` is `pgrep -f "${esc}/current/ensemble-prod( |$)"`, which matches the satellite **unconditionally** (no cwd fallback), so its pids then fail the anchored cgroup compare because `/system.slice/ensemble-views.service` is outside `/system.slice/ensemble-main.service`.

Live state (read-only): satellite wrapper PID `941778` (`/bin/bash .../scripts/systemd/ensemble-views`) with daemon children **`941853`, `941855`** in `ensemble-views.service`; main daemon `927509`/`927511` + launcher `927371` in `ensemble-main.service`. The ordered owned set resolves `$unit = ensemble-main.service` (lowest pid `927371` → leaf). **Exactly `941853`/`941855` offend.**

Staged **v0.32.92 and v0.32.93 would BOTH halt** — identical `lib.sh` sha256 `88d52baaf456…` in `releases/v0.32.90`, `.92`, `.93`, `current`, `origin/latest` and the scripts-pin worktree.

Call sites: `promote.sh:503` → `supervision_preflight` (`lib.sh:11154`) → `supervision_executor_cgroup_selfcheck` (`:11191`) then `supervision_dualfight_check` (`:11192`); stop-site re-check `lib.sh:7534`; `restart.sh:527`; `rollback.sh:226`. **`stage.sh` does not run it.**

### 0.1 Corrections to the commission brief **[ARCHITECT RULING — verified]**

| Brief claim | Correction | Basis |
|---|---|---|
| "`owned-pids-outside-unit-cgroup` pinned at **count 129** in lib.sh" | The pin is the tuple `("owned-pids-outside-unit-cgroup", 129, ["scripts/upgrade/lib.sh"])` at `tests/test_upgrade_refusal_vocabulary_census.py:51`. Per the council's reading of `:82-90`, **129 is a spec-line reference, not an occurrence count**; the token appears once, at `lib.sh:11004`. | Verified by grep of the test file. **The design is invariant either way** — `:11004` stays byte-identical — but the implementer must not be told "the count must stay 129". |
| "the satellite unit is an artifact, not installed" (repo claims at `proofs-and-release.md:116`, `architecture-recommendation.md:352`, `phase-a-standalone-role.md:1241`) | **STALE.** The unit is installed, enabled and running: `/etc/systemd/system/ensemble-views.service` is byte-identical to `scripts/systemd/ensemble-views.service` (sha256 `91bc7669…`), the wants-link exists, and the cgroup holds live pids. It is still **not exercised** — no restart event was probed. | systemd-docs lane (E8/E9). A packet quoting those lines as current-state is wrong. |
| "the repo admits stop/restart propagation is argued, not exercised" | Still true as a *runtime* statement; but the **mechanism** is now doc-verified (§1). | §1 |
| (implicit) both-sides corroboration may read the main unit file | **FORBIDDEN.** `/etc/systemd/system/ensemble-main.service` is `0600 root`; the promote runs as `nea`. Any rule that parses the main unit file **fail-closes permanently on this host**. The main-side projection must come from the world-readable `.wants/` directory. | council + security lanes (independent) |
| (implicit) `$unit` comes from an env var | The live install's `.env` carries **neither** `ENSEMBLE_SUPERVISION` nor `ENSEMBLE_RESTART_UNIT` → the **auto resolver** applies: `SUPERVISION_UNIT` derives from `_supervision_owned_pids \| head -1` (`lib.sh:10577-10593`). | council |

---

## 1. Deliverable 1 — `PartOf=` propagation, verified against authoritative systemd documentation

Sources: `systemd.unit(5)` v255, `systemctl(1)` v255, `systemd.service(5)` v255 (freedesktop.org), `src/core/transaction.c` @ v255, `src/core/unit-dependency-atom.c` @ v249 and v255, corroborated byte-for-byte by the host's own `man 5 systemd.unit`. **Host systemd = 255 (255.4-1ubuntu8.18).**

### 1.1 Answers

**Q1 — On `systemctl restart ensemble-main.service`, is the satellite stopped and restarted?**
Both halves propagate, **but the restart half is a TRY-RESTART, and `PartOf=` never starts a stopped satellite.**

- `systemd.unit(5)`, `PartOf=`: *"Configures dependencies similar to `Requires=`, but limited to stopping and restarting of units. When systemd stops or restarts the units listed here, the action is propagated to this unit. Note that this is a one-way dependency — changes to this unit do not affect the listed units."*
- `transaction.c` (v255): *"We propagate RESTART only as TRY_RESTART, in order not to start dependencies that are not around."*
- `systemctl(1)`, `try-restart`: *"Stop and then start one or more units specified on the command line **if the units are running**. This does nothing if units are not running."*

⇒ **STOP propagates unconditionally.** **RESTART propagates only if the satellite was already running**; a down satellite yields `JOB_NOP`.

**Q2 — What brings the satellite back? The `.wants/` symlink — not `PartOf=`, and not `[Install]`.**
- `systemd.unit(5)`, "Automatic dependencies": *"Along with a unit file `foo.service`, the directory `foo.service.wants/` may exist. All unit files symlinked from such a directory are **implicitly added as dependencies of type `Wants=`**."*
- `transaction.c` (v255) runs the pull-in loop for `JOB_START` **and** `JOB_RESTART`.
- **Attribution correction:** `[Install] WantedBy=` is **inert at runtime** — *"This section is not interpreted by `systemd(1)` during runtime; it is used by the `enable` and `disable` commands of the `systemctl(1)` tool."* The runtime actor is the **symlink**. This is exactly why the repo's `.wants` preflight leg is load-bearing rather than decorative.

**Q3 — What does `After=ensemble-main.service` order, and what does the absence of `Requires=`/`BindsTo=` mean?**
`After=` is **ordering only**: *"Note that those settings are independent of and orthogonal to the requirement dependencies."* On shutdown the inverse applies — the satellite is stopped **before** the main.

Absent `Requires=`/`BindsTo=` ⇒ **no failure coupling**: a main that fails to start, crashes, or is skipped **leaves the satellite running** (`UNIT_CONSISTS_OF` carries no failure-propagation atom).

- `Requires=` would couple **start failure** (with `After=`: *"If one of the other units fails to activate, and an ordering dependency `After=` on the failing unit is set, this unit will not be started"*). It does **not** couple runtime deactivation — the repo's blanket "Requires=/BindsTo= propagate main FAILURE" is **over-stated for `Requires=`**.
- `BindsTo=` would couple **runtime death** — *"the unit bound to strictly has to be in active state for this unit to also be in active state."* Adding it would kill the public surface on every promote stop **and** on any main crash. **The repo's rejection of `BindsTo=` is load-bearing and correct. Leave the unit alone.**

**Q4 — `systemctl stop ensemble-main.service`:** the satellite **is** stopped (`PartOf=` STOP, unconditional), ordered before the main. No auto-respawn (`systemd.service(5)`, `Restart=`: *"the service will not be restarted if … the service is stopped with `systemctl stop`"*; SIGTERM is already a clean exit for non-`oneshot`, so `SuccessExitStatus=143` is belt-and-braces). A subsequent `systemctl start ensemble-main.service` **does** re-start the satellite via the wants-link.

**Q5 — Doc-guaranteed vs host-version-dependent.**

*Unconditional in v255 (= the host's version):* `PartOf=` covers stop + restart, one-way; restart propagates as TRY-RESTART; `.wants/` is an implicit `Wants=`; `[Install]` is not interpreted at runtime; `After=` is ordering-only with inverted shutdown order; `Requires=`+`After=` couples start-failure only; `BindsTo=`+`After=` couples runtime death; `Restart=on-failure` does not restart after a systemd-initiated stop/restart.

*Version / state dependent:* (a) the host is **255**, and the v249→v255 atom map is byte-identical for `[UNIT_CONSISTS_OF]`, so the `PartOf=` → (STOP, TRY-RESTART) mapping is confirmed for **v249…v255**; the pre-v249 lower bound is **not pinned** (`unit-dependency-atom.c` does not exist at v239). (b) **A real change in that window:** `[UNIT_PROPAGATES_STOP_TO]` moved from `UNIT_ATOM_PROPAGATE_STOP` (v249) to `UNIT_ATOM_PROPAGATE_STOP_GRACEFUL` (v255) — **`PartOf=` was not given the graceful treatment**, so the satellite is **hard-stopped**. (c) Unit files are read at load; disk may diverge from the manager's understanding if `daemon-reload` was not issued. (d) The wants-link must exist.

**Q6 — Verdict on the repo's claims.** No claim is contradicted on its central mechanism. `PartOf=` stop/restart propagation: **DOC-SUPPORTED** (with the TRY-RESTART qualifier the repo never states). "start of main also starts the views unit": **DOC-SUPPORTED but MIS-ATTRIBUTED** to `[Install]` — the actor is the symlink. "main does not list it in its own `[Unit] Wants=` yet pull-in happens": **DOC-SUPPORTED + HOST-VERIFIED**. "Requires=/BindsTo= propagate main FAILURE": **SPLIT** — `BindsTo=` yes, `Requires=` over-stated. "`PartOf=` alone does not protect against a PID sweep": **DOC-SUPPORTED + HOST-VERIFIED** (the satellite's argv is the same path class the sweep matches). "unit is an artifact, not installed": **STALE** (§0.1).

### 1.2 What the pipeline may and may not assume **[ARCHITECT RULING]**

| May rely on | May NOT rely on |
|---|---|
| `PartOf=` propagates the **stop** when the main is stopped **through systemd** (`stop-ensemble.sh` UNIT_MANAGED branch). | 🔴 **systemd stopping the satellite before the PID sweep.** `PartOf=` is a unit-graph relation with no effect on a path-based PID TERM. Worse: `stop-ensemble.sh`'s unit-stop machinery is **single-unit**, and in the **PID-scope** branch **no systemd stop happens at all** — the sweep TERMs the satellite with zero systemd involvement, `Restart=on-failure` will not respawn it, and the existing hand-back probe binds `localhost` so it **cannot see a LAN-bound unit** ⇒ **silent public-surface outage after every promote.** |
| The `.wants` symlink pulls the satellite in on the main's `JOB_START`/`JOB_RESTART` — **conditional on the link existing** (hence the preflight leg). | The wants-link **alone** for hand-back: it works only if the main is started via systemd and the link exists. The explicit start-if-down leg must remain. |
| `After=` orders the satellite's start after the main's, and its stop before the main's. | Version parity: the satellite resolves `current/` **at its own start**. A satellite that survives a promote keeps the **old** release and answers `503 stale-version`. The skew window is closed only by stop-before-sweep + a version-checking hand-back, never by liveness alone. |
| | Adding `Requires=`/`BindsTo=` "to help". |

**Design consequence:** both explicit legs — **stop-before-sweep** and **start-if-down + version-checked post-verify** — are **mandatory**, not belt-and-braces. The repo's own three pending legs (`proofs-and-release.md:117`: `.wants` preflight, hand-back start-if-down, stop-before-sweep) are exactly the right set.

---

## 2. Deliverable 2 — Classification design

### 2.1 Where the classification belongs **[ARCHITECT RULING — council consensus]**

**A new disposition tier, invoked only from Check A's `*)` arm (`lib.sh:10999-11003`).**

- **NOT in `_supervision_owned_pids` (`:10055-10084`)** — it is a pinned mirror of `stop-ensemble.sh`'s ownership tiers with **14 call sites** (`lib.sh` 7416, 7437, 7459, 8475, 10046, 10141, 10333, 10453, 10577, 10984, 11263, 11608, 11609, 11700) plus `adopt-unit.sh:11,:128,:162`. It stays **byte-identical**. **Satellite pids remain owned** — the stop sweep must still reach them, and gate-attribution Layer 1 (`:11608-11621`) still needs them.
- **NOT by widening the `case` at `:10996`** — that turns a pure cgroup predicate into predicate + disk I/O + policy, and leaves no per-pid class for downstream consumers (journal, settled gate, resolver).
- The common path (pid inside the unit cgroup) **never reaches** the new tier ⇒ **zero disk reads and byte-identical output when no satellite exists.**

**Data structure.** The owned set stays a newline list. A **side table** is materialized once per check into `mktemp` (the existing `df_tmp` idiom), sorted by pid:

```
<pid>|<class>|<cgroup-leaf>|<reason>      class ∈ { core | satellite | stray }
```

Per-unit discovery is cached within a check (the live case: one discovery serves both offending pids).

**`$unit` stability.** The auto resolver's `head -1` is a *pid-ordering* rule, and the owned set now permanently contains a second daemon tree. Today this is safe (`After=` makes main launcher `927371` the lowest pid) and **inversion fails closed** (a mis-resolved `ensemble-views.service` makes main pids strays → exit 78; a halt, never a split-brain). Two required fixes:

- **R-U1 (two-phase resolver, preferred — relationship-based, order-independent):** resolve the provisional unit exactly as today; if the provisional unit is itself a PartOf-satellite of `X` **and** `X`'s cgroup holds ≥1 owned pid, final = `X` and re-classify; else final = provisional.
- **R-U2 (belt):** the Linux `head -1` sites (`:10453`, `:10577`) read the `core` sub-list (== the full list when no satellite exists ⇒ byte-identical). The launchd-only `:7437` and `promote.sh:1015` are untouched.

### 2.2 The predicate — "supervised satellite of `$SUPERVISION_UNIT`"

Inputs only: `/proc/<pid>/cgroup`, unit-file **content**, `.wants`/`.requires` symlinks, optionally `/proc/<pid>/environ`. **No systemctl, no D-Bus, no mtime.**

**Shape gate (before any disk read):** `pcg` starts with `/`; the leaf `U` matches `^[A-Za-z0-9][A-Za-z0-9._-]*\.service$` (no `@` template instance, no `..`, no `/`); `U ≠ $unit`; `pcg = "${cg%/*}/$U"` — **exact sibling of the unit cgroup** (refuses `Slice=` placements, user-manager paths, scopes, `init.scope`).

**Search dirs** (realpath-deduped; `/lib` → `/usr/lib` on this host): `/etc/systemd/system`, `/run/systemd/system`, `/usr/local/lib/systemd/system`, `/usr/lib/systemd/system`. **Deliberately excluded:** `/run/systemd/transient`, `*.control`, `*.attached`, generator dirs — so transient units (including the daemon's own `ensemble-exec-*` / `ensemble-upgrade-*`) can **never** qualify.

**Effective config (`_supervision_unit_effective <U>`):** base = first dir holding `<U>` (follow symlink; target `/dev/null` = masked → refuse; unreadable → refuse). Drop-ins = `<U>.d/*.conf` across all dirs, dir precedence then basename lexical. Exotic shapes (`service.d/*.conf`, dash-truncated `ensemble-.service.d/`, aliases) → **refuse**. Strict sub-grammar: strip whole-line `#`/`;`; track section; capture `PartOf=` in `[Unit]` and `ExecStart=` in `[Service]`; trailing-`\` continuation or a quote character → **unparsable → refuse** (bash must not guess systemd's quoting). `Type=oneshot|dbus` → refuse.

**Qualification (all four necessary):**

| # | Rule |
|---|---|
| **N1** | Effective `PartOf` list ∋ `$unit`, **declared in the BASE file** — and **no drop-in may assign `PartOf=` at all** (strict form). |
| **N2** | Effective `ExecStart` argv[0] is a **regular, executable file directly under `realpath($INSTALL_DIR)/scripts/systemd/`** — never `current/ensemble-prod`, never `launcher.sh`. |
| **N3** | `<dir>/<unit>.wants/<U>` (or `.requires/<U>`) symlink exists **and** its realpath equals the realpath of `U`'s base unit file. |
| **N4** | The shape rules above. |

**Fail-closed.** Every refusal reason — `unit-missing | unit-unreadable | unit-masked | unit-unparsable | exotic-dropin-dir | leaf-not-service | leaf-name-unsafe | cgroup-not-sibling-of-unit | self | no-partof | partof-in-dropin | dropin-relationship-key | execstart-not-install-wrapper | execstart-not-regular-exec | no-wants-link` — returns "not qualified", and the caller runs the **existing** `_warn … two masters` + `__DUALFIGHT_FAULT__` path → `fault="owned-pids-outside-unit-cgroup"` (`:11004`) → bare `exit 78` (`:11075`). **No new exit path, no new token.** The reason string goes to the run log so the operator sees *why*.

### 2.3 The anchoring guard

**The concrete attack it must refuse:** `/etc/systemd/system/ensemble-shadow.service` with `ExecStart=<INSTALL_DIR>/current/ensemble-prod` (which byte-matches ownership tier 1a at `:10063`) plus `PartOf=ensemble-main.service` added **purely to whitelist its pids** — so a second full-main daemon keeps serving the **old binary across the flip** (split-brain on 9797/9850). The realistic actor is an **operator mistake** (running the daemon under systemd directly, without the launcher): the daemon treats an absent role as neutral (`daemon/config.py:6594`), so the mistake yields a second *full-main* daemon. The guard must refuse it either way.

| Corroboration | Verdict | Why |
|---|---|---|
| **N1** `PartOf` in the base file, no drop-in assignment | **NECESSARY** | The definitional stop-propagation edge. Base-only alone is unsound (a drop-in `PartOf=` resets the edge); drop-in-only is unsafe (site state must never *create* a satellite). |
| **N2** `ExecStart` anchored under `scripts/systemd/` | **NECESSARY — load-bearing** | The single rule that refuses the named attack **directly**: `current/ensemble-prod` fails argv[0] placement. A looser "under `$INSTALL_DIR/`" rule would **admit** the attack path — rejected. |
| **N3** `.wants` / `.requires` symlink | **NECESSARY — the hand-back edge** | Promote stops via `PartOf=` and starts via `systemctl start $unit`; only the Wants edge brings the satellite back. A `PartOf=` unit **without** it would be stopped by the promote and **never restarted** — classifying it as "supervised" would let the promote silently kill it. Also the **only main-side artifact the promote uid can read** (the main unit file is `0600 root`). |
| **N4** shape rules | **NECESSARY** | Keeps transient (incl. the daemon's own exec units), user-manager, template-instance, other-slice and exotic-drop-in shapes out. |
| `U == $unit` | NECESSARY (trivial) | Implied by the `*)` arm; assert explicitly. |
| Role marker `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface` in `/proc/<pid>/environ` | **RECOMMENDED — logged cross-check** | Binds the *running process* to the non-main role (the wrapper refuses every other role). **Unreadable environ is not evidence either way — never fail closed on it.** |
| Wrapper self-consistency (`scripts/systemd/ensemble-views` sha `38ad93e7…` == `current/scripts/systemd/`) | **RECOMMENDED** | Host-independent release-content anchor; drift = hand-edited wrapper → refuse. |
| **Shipped-template whole-file hash pin** | **DIAGNOSTIC ONLY — not a gate** | See ruling below. |
| Ancestor walk (ppid chain → wrapper) | DECORATIVE | Cgroup membership is root-controlled; diagnostic only. |
| Parsing the main unit file for "both sides" | **FORBIDDEN** | `0600 root` — a permanent fail-closed trap on this host. |

**[ARCHITECT RULING — the hash pin is a logged diagnostic, not a gate.]** The security lane argued the shipped-template pin is "the only control that defeats the rogue-unit attack"; the council split, and I side with the council. Three reasons: (1) **N2 already refuses the named attack directly** — the rogue's `ExecStart` is `current/ensemble-prod`, which is not under `scripts/systemd/`; the pin is redundant against the attack it is credited with stopping. (2) The pin bounds only an actor who can **already write `$INSTALL_DIR`**, which is the same trust boundary the pin is compared against. (3) **Its failure mode is the bug this commission exists to remove:** the template carries host literals (install dir, bind host `192.168.1.151`, port `9850`), so any legitimate host-specific edit breaks the match on every other host and re-creates a **permanent halt**. **Flip condition:** the pin may become a gate only after the template is made host-agnostic (literals → drop-in / `EnvironmentFile`) *and* "unit edits require a release bump" is documented.

**[ARCHITECT RULING — no mtime / drift check at all, not even advisory.]** The security lane proposed a file-mtime-vs-pid-starttime drift check (blocking for relationship-bearing drift, advisory otherwise) and the test lane proposed an advisory `satellite_unit_file_drift` event. **Drop it entirely.** (1) The drop-in **deny-list** already makes relationship injection structurally impossible — a drop-in carrying `PartOf`/`Wants`/`Requires`/`BindsTo`/`Before`/`After`/`ExecStart` disqualifies the unit outright, so a mtime rule adds nothing. (2) The **pre-flip settled gate** (§3.1) proves loaded-vs-disk at stop time from an authoritative runtime fact — a surviving pid — rather than from a filesystem timestamp. (3) Any mtime read would trip the test plan's own absence-of-threshold mutation check (§6.1 iii), which greps `lib.sh` for `stat .*mtime` / `last.?promote` and asserts **zero hits**. Classification stays purely **relationship-based**.

**Refusal path.** Any pid failing N1–N4 stays in the stray set; the existing halt fires with the **unchanged** token and **unchanged** exit code. The reason token is logged, never emitted as a new halt vocabulary.

### 2.4 What must not change

`_supervision_owned_pids` byte-unchanged (I1) · the `"$cg"|"$cg"/*` arm byte-unchanged, predicate consulted only in `*)` (I2) · every refusal converges on `:11004` + bare `exit 78` at `:11075`; `supervision_dualfight_check` stays statement-form (never in `$( )`); new helpers return rc only; `port-holder-outside-unit-lineage` and Check B untouched (I3) · relationship-based, never recency-based (I4) · launchd untouched — `_df_launchd_check_b` returns before the systemd arm (`:10944-10955`) (I5) · no systemctl, no D-Bus (I6) · transient/user-manager/template-instance/other-slice/exotic-drop-in units and `$unit` itself never qualify (I7) · `ENSEMBLE_SUPERVISION_RESULT=<state>[:<unit>]` grammar frozen; satellites surface on a separate additive line (I8) · the vanished-pid race in Check A is **out of scope** (I9 — satellites raise the odds; fix separately) · R1/R2/R3 shape scanner clean (I10) · tests never read live-shaped paths — the search-dir list comes from **one overridable function** (I11).

### 2.5 Trade-off matrix — classification approach

| Axis | **A — disk unit-graph discovery (RECOMMENDED)** | B — widen the cgroup compare | C — operator allowlist env | D — A + narrow-only allowlist |
|---|---|---|---|---|
| **Complexity** | **Med** — ~100-line strict INI sub-reader + ~40-line predicate + fixture-tree tests; no new process boundary | Med if anchored (same parser, worse home); Low only if unanchored (= weak) | Low (~10 lines) | Med — A + ~20 lines + tests |
| **Scalability** | **High** — a new satellite qualifies with **zero code and zero config**; O(pids + units) with a per-unit cache | High (same discovery, but re-derived per pid) | Low–Med — a per-host env on every host; env-propagation trap | High |
| **Maintainability** | **Med–High** — one predicate with its own tests; the compare is untouched; mirrors stable systemd semantics; fails closed on anything unusual | Low–Med — blurs the pure-predicate header (`:10822-10833`); no per-pid class for the journal / settled gate / resolver | Low — rots silently; a renamed or no-longer-`PartOf` unit stays whitelisted | Med — one more knob, bounded narrow-only |
| **Risk** | **Low–Med** — residual disk≠loaded window, cured by the settled gate (§3.1) | Med — unanchored admits the direct-exec rogue; anchored = A without the class | **High** — name-trust; a **stale** entry is fail-**open** (exactly the split-brain the halt exists to prevent); a typo is fail-closed, which *masks* the danger in testing | Low — A's risk; the list cannot widen |
| **Cost** | Med (~1–2 days incl. settled gate) | Low–Med textually; same test matrix once anchored | Lowest | Med+ |
| **Recommendation** | ✅ **ADOPT** | ❌ reject | ❌ reject | ⏸ **runner-up** |

**The failure each buys.** **A** → the disk≠loaded window (a unit edited without `daemon-reload`; no gate censuses owned pids on the unit stop path — `stop-ensemble.sh:783-835` exits 0) → cured by the settled gate. **B** → loss of the pure-predicate property and of the per-pid class. **C** → one stale entry reaches the split-brain. **D** → an env surface in preflight, bounded narrow-only (a wrong entry causes a halt, never a whitelist).

**Runner-up: D.** **Flip condition:** adopt **D** the moment an operator needs to **exclude** a unit that structurally qualifies (a `PartOf` + wants-linked unit that must be treated as stray on a given host) or wants a per-host override without a release — **never as a widening list**. The admit-side variant (allowing non-shipped/site-local satellites) must carry its own review gate, because it reintroduces the widening risk.

**Confidence: High** for the placement and for A-over-B/C. **Medium** for N2's strictness (`scripts/systemd/` vs `$INSTALL_DIR/`) — the assumption that flips it is *"every legitimate satellite's `ExecStart` is a wrapper under `scripts/systemd/`"*; if a future satellite is started by a path outside that directory, N2 must widen to an explicit wrapper allow-list, not to `$INSTALL_DIR/`.

---

## 3. Deliverable 3 — Choreography

```
PREFLIGHT  supervision_preflight (lib.sh:11154) → dualfight (lib.sh:10992)
           classify owned pids: core | satellite | stray
           satellite ⇒ PASS ; stray ⇒ exit 78 (owned-pids-outside-unit-cgroup) UNCHANGED
           capture SATELLITE_PRE_ACTIVE_UNITS → journal satellite_pre_state
STOP-BEFORE-SWEEP   satellite_stop_before_sweep  (BEFORE stop_via_stop_script)
           systemctl stop <sat> for each pre-active satellite; wait unit inactive
           + pids gone + bind port free (budget 90s); timeout ⇒ ABORT BEFORE SWAP
MAIN STOP + SWEEP   stop_via_stop_script (unchanged)
SETTLED GATE        (after stop script rc 0, ~lib.sh:7560-7600) — every pid recorded
           `satellite` must be gone; a survivor proves disk≠loaded ⇒ halt, exit 78,
           UNCHANGED token, routed through the EXISTING fault marker + emitter
SWAP                launcher_swap → atomic_flip → journal_mark_flipped (unchanged)
MAIN START          restart_via_launcher (main)
START-IF-DOWN       satellite_start_if_down (after main start rc 0)
           pre-active + inactive ⇒ start ; active (PartOf/wants already pulled) ⇒ no-op
           not pre-active ⇒ LEAVE DOWN
POST-VERIFY         satellite_post_verify (after the main health gate is green)
           bind answers 200 AND /proc/<sat MainPID>/exe ⊇ releases/<new>/
```

### 3.1 Hook by hook

| Hook | Proposed function | Attaches at | Behaviour |
|---|---|---|---|
| **Preflight** | `_supervision_pid_satellite` / `_supervision_owned_dispositions` | Check A `*)` arm, `lib.sh:10999-11003` | Satellite ⇒ log + continue. Stray ⇒ existing `_warn … two masters` + `__DUALFIGHT_FAULT__` → `:11004` → `:11075`. **This is the only edited arm.** |
| **Pre-state capture** | `satellite_pre_state_capture` | `promote.sh` §1, after preflight | Writes the space-separated list of **active** satellite units; appends `journal_history_append satellite_pre_state`. Read back on retry. |
| **Stop-before-sweep** | `satellite_stop_before_sweep` | immediately **before** `stop_via_stop_script` in `promote.sh`, `restart.sh`, `rollback.sh` | For each pre-active satellite: `systemctl stop`. Poll until unit inactive **and** no satellite owned pids **and** the bind port is free (90s). Timeout ⇒ abort **before** the swap. |
| **Settled gate** 🔴 | `satellite_settled_gate` | in `stop_via_stop_script`, **after** the stop script returns 0 (`~lib.sh:7560-7600`) | Every pid recorded `satellite` at the stop-site re-check must be gone (`[ ! -d /proc/$pid ]`). A survivor proves the **loaded** config lacks the stop edge (disk≠loaded) ⇒ halt + `exit 78`, unchanged token. **Must land with or before the classifier's first live use** — it is the only thing that makes the blast-radius claim true at runtime rather than on disk. |
| **Swap** | — | `launcher_swap` → `atomic_flip` → `journal_mark_flipped` | **Unchanged.** |
| **Start-if-down** | `satellite_start_if_down` | after `restart_via_launcher` returns 0 (`promote.sh` post-step 6; `restart.sh`; `rollback.sh` after the rollback start) | `is-active` first: active ⇒ **no-op** (journal `satellite_already_up`); inactive + pre-active ⇒ `systemctl start`, wait active + bind 200 (90s); **not pre-active ⇒ skip** (journal `satellite_left_down`). |
| **Post-verify** | `satellite_post_verify` | after the main health gate is green (`promote.sh` post-gate; same in restart/rollback) | For each pre-active satellite: bind answers 200 **and** the identity probe (§3.2) matches the new release. Poll 120s / 2s. Fail ⇒ **fail-closed**: journal `satellite_post_verify_failed` + alert; main stays committed. |

**Post-hand-back satellite outage is warn + journal only** — a halt after the flip would roll the main back for a satellite outage.

### 3.2 The identity probe

**Artifact:** `readlink /proc/<satellite MainPID>/exe` must contain `releases/<NEW_VERSION>/` (or `releases/<PREV>/` on rollback). Verified live: satellite pids `941853`/`941855` resolve to `releases/v0.32.90/ensemble-prod`.

**Plus** an HTTP `GET` on the satellite's **own** bind (`/views/livez`) returning 200. The satellite's liveness endpoint has **no version field by design** (enumeration-oracle guard), so liveness alone is insufficient — the pair is required.

The probe must assert **both** (a) the new release identity and (b) that the answering bind is the **satellite's own**, not the main unit's. Timeout/retry: `SATELLITE_VERIFY_BUDGET_S` default 120s, `SATELLITE_VERIFY_POLL_S` default 2s. **Fail closed** — a miss never passes silently.

### 3.3 Idempotency

| Hook | State it reads | Second-invocation behaviour | Journal |
|---|---|---|---|
| Preflight classification | `/proc` + cgroup (stateless) | Re-runnable, no write | per-pid row |
| `satellite_stop_before_sweep` | `is-active` | already inactive ⇒ no-op (`satellite_already_stopped`) | audit only |
| Settled gate | pid table from the stop-site re-check | survivors = 0 ⇒ no-op | halt only on survivor |
| `satellite_start_if_down` | `is-active` + pre-state | active ⇒ no-op; never-pre-active ⇒ skip | `satellite_already_up` / `satellite_left_down` |
| `satellite_post_verify` | bind + `/proc/<pid>/exe` | read-only, re-verifies | `satellite_verified` |

**State reads drive idempotency; the journal is audit-only.** Every hook appends its event **after** the confirmed state, never before — a journal entry written before the action it describes is an audit lie.

**The stop-site re-check (`lib.sh:7534`), `restart.sh:527` and `rollback.sh:226`** inherit the classification automatically (same `supervision_dualfight_check`). They need the **three lifecycle hooks** added around their existing stop/start — nothing else.

### 3.4 Failure policy

| Failure | Hook | Verdict | Why |
|---|---|---|---|
| Satellite refuses to stop / stop times out | stop-before-sweep | **ABORT BEFORE SWAP** — nothing changed, `current` untouched, txn unflipped. **Exit 1 / the promote's existing generic pre-flip halt code — NOT 78 and NOT the pinned token.** | Recoverable; conflating a lifecycle refusal with `owned-pids-outside-unit-cgroup` would poison the token's meaning and add a 4th DUAL_FIGHT emitter (breaks `test_release_journal.sh` T8). |
| Settled-gate survivor | settled gate | **HALT, exit 78, unchanged token**, routed through the **existing** fault marker + emitter | Truthful: the pid demonstrated it sits outside the unit's effective stop reach. **No new `journal_history_append halt "supervision DUAL_FIGHT ("` call** — T8 pins the emitter count at 3. |
| Satellite fails to come back | start-if-down | **Main commits**; journal `satellite_degraded` + alert. **No full auto-rollback.** | Main is healthy on the new release; rolling back would discard a good promote, and re-running the promote re-attempts the satellite legs anyway. |
| Satellite back but post-verify fails (old version answering) | post-verify | **Main commits**; `satellite_post_verify_failed` + alert; halt-for-human; operator restarts the satellite. | Same rationale. |
| Main fails to start while satellites are stopped | main restart | **Auto-rollback** (existing 8b path): repoint previous, restart main, then run `satellite_start_if_down` + `satellite_post_verify` against the **previous** release. | The rollback path must not forget the satellite legs. |
| Satellite was down before the promote | pre-state | **Leave down — never start.** | An operator-intentionally-stopped unit must not be resurrected. |
| N satellites, one fails | post-verify | Partial: main commits; per-unit journal rows; the `satellite_degraded` row names **only** the failing unit. | Per-unit handling + aggregate journal. |

### 3.5 Ordering hazards and their guards

| Hazard | Guard |
|---|---|
| `PartOf=` auto-start races the hand-back start | `is-active` **first**; active ⇒ skip start, verify identity; `activating` ⇒ wait for active with timeout. |
| Satellite stop races the main PID sweep | stop-before-sweep **fully drains** (unit inactive + pids gone + port free, 90s) before the main stop; timeout aborts. |
| Bind port still held by the dying satellite | wait for the port to be free (up to `TimeoutStopSec`, 90s) before proceeding. |
| Journal written before the action | append only after confirmed state; on failure append the `*_failed` variant. |
| Hand-back starting an already-`PartOf`-restarted satellite | `is-active` guard ⇒ no-op + verify. |
| A satellite that was never running gets started | pre-state gate ⇒ skip. |
| Disk≠loaded drift (unit edited without `daemon-reload`) | **settled gate** at stop time — authoritative runtime proof. |

---

## 4. Deliverable 4 — Twins + launchd

### 4.1 How the twin machinery works today

Two **independent implementations of one shared table**, enforced by a cross-language agreement suite. **No hash stamp, no generated artifact.**

- Shell: `supervision_classify` (`lib.sh:10395`), `supervision_map_outcome` (`:10730`), `_supervision_pid_cgroup_path`/`_leaf` (`:10249`/`:10264`), `_supervision_owned_pids` (`:10055`).
- Python: `_supervision_detect_real` (`upgrade_journal.py:7599`), `_supervision_classify_leaf` (`:7511`), `_supervision_read_cgroup_leaf` (`:7493`), `_supervision_launchd_detect` (`:7528`), `supervision_outcome` (`:7866`). Contract stated at `upgrade_journal.py:7364-7369` and `lib.sh:9939-9970`.
- Enforcement: `tests/test_supervision_twins.sh` — §A (`:100-147`) 24 declared×verified cells in **one literal `CELLS` list** run through **both** implementations, outcome **and** reason byte-identical (`:143-144`); §B (`:150-267`) leaf table with `LB_MATRIX` (`:174-184`); §C (`:270-398`) real-pid parse agreement + synthetic raw-line matrix + literal anchors on both parsers' code text (`:355-368`); §D (`:402-422`) constant pins.
- Standalone python pins: `tests/unit/tools/test_supervision_python.py` (not pytest-collectable; registered in `.agents/tester/PACKS.md:4284,:4289`). No CI workflow, no pack wrapper.

### 4.2 Does this change require a Python twin update? — **Yes, for the predicate only**

| New shell artefact | Twinned? | Where |
|---|---|---|
| Satellite classification predicate (pure: unit-file text + cgroup + symlinks → `satellite`/`stray`/`unknown`) | **YES** | new `_supervision_classify_satellite` in `upgrade_journal.py` beside `_supervision_classify_leaf` (`:7511`); agreement rows in twins §B style |
| Effective unit config (base + `*.d/*.conf` merge order) | **YES** (part of the predicate) | shared fixture corpus |
| `PartOf=` + `.wants` corroboration, ExecStart resolution | **YES** | same predicate |
| Disposition wiring into Check A (`lib.sh:10984-11005`) | **NO** — impure (`/proc` walk + fault marker) | shell only; the predicate **inside** it is twinned |
| `satellite_stop_before_sweep`, `satellite_start_if_down`, `satellite_post_verify`, settled gate | **NO** — systemctl-touching, mutates system state | shell only; shell-side suite (stop_handback style). Python is the boot-advisory side and **cannot** mutate system state. |
| New journal event names | **Constant only** | pin the literal in both files (twins §D style) |

**Shared-fixture corpus shape** (extend the `CELLS`/`LB_MATRIX` pattern): one literal list of rows, each naming a fixture directory — `unitfile:<dir>|cgroup:<path>|exe:<path>|want:<satellite|stray|unknown>` — where `<dir>` holds a synthetic `/etc/systemd/system` tree (base file, `*.d/*.conf` drop-ins, `.wants/` symlink, template). **Both implementations read the same fixture directory through their own file API** (shell `cat`, python `Path.read_text`); the runner prints `want|got` per row and diffs.

### 4.3 Twin parity risks and guards

| Divergence | Guard |
|---|---|
| Parser (shell grep/sed vs python configparser) | corpus rows with comments, inline `#`, continuation lines, repeated keys (`PartOf=a` twice), whitespace variants — both must agree |
| **Drop-in merge order** | fixture with `10-x.conf`, `20-y.conf`, **the same filename in two dirs** (override order), and an alphabetically-later drop-in relying on option-level reset (`Environment=` semantics — cf. `/etc/systemd/system/ensemble-main.service.d/10-zero-env-reset.conf`). **Order-flipping rows are mandatory** — agreement ≠ correctness. |
| Path canonicalisation | rows with `0::/path`, `3:name=systemd:/path`, trailing `/` (python `rstrip("/")` at `:7505` vs shell `${pcg##*:}` at `:10255`); symlinked `/etc/systemd/system` entries; a symlinked fixture for install-dir realpath (`esc_phys`, `lib.sh:10058-10059`) |
| **Unreadable file semantics** | shell treats unreadable as empty; python raises `OSError`. **Both must return `unknown` (fail-closed) — never `satellite`.** An explicit row is mandatory (the main unit is `root:600` on this host). |
| ExecStart tokenisation | rows with `--flag`, quoted paths, `-`/`;`/`!` prefixes |
| Template/wrapper pin drift | pin the literal in twins §D on both sides |
| Shell-only state | bash-3.2 portability (`lib.sh:1058,:4790`) forbids `declare -A`; the owned set stays newline/space-delimited. **The twin compares VERDICTS only, never the structure** — a structural bug can hide behind matching verdicts, so the shell side needs its own structural assertions. |

### 4.4 launchd / non-systemd path

Branch points: `_supervision_host_allows_launchd` (`lib.sh:7907`) → the launchd arm of `supervision_dualfight_check` (`:10949-10953`, `_df_launchd_check_b` `:10909-10938`); classifier launchd arms at `:10420`, `:10431`, `:10490-10524`, `:10551-10568`; Darwin hand-back at `:9635-9669`.

**Required behaviour:** the satellite helper returns **EMPTY (no-op success)** when there is no systemd (`_supervision_host_allows_unit` false, `:7879-7884`) or no `SUPERVISION_UNIT`. It must **never** exit 78 on its own — `exit 78` stays in `supervision_dualfight_check` (`:11075`) and in `_df_launchd_check_b` (`:10922`, `:10935`), unchanged. A real stray on a launchd host is caught by the launchd lineage checks (Check B `:10924-10931`), not by satellite classification. **Guard:** `[ "$(uname -s)" = "Linux" ]` **first**, so there are zero `/proc` reads on Darwin (the P1 discipline pinned by `test_supervision_classify.sh` §6d); plus a twins/corpus row asserting that on a non-Linux stub the satellite candidate list prints nothing and rc is 0.

**No launchd artefact changes.** The two plists (`scripts/com.ensemble.prod.plist`, `com.ensemble.watchdog.plist`) ship operator-side only — `tests/test_executor_family_payload.sh:147-149,:611-614` assert **no** plist in the family/payload — and the `.wants`/`PartOf` satellite model is systemd-only. **No satellite exists on macOS.**

### 4.5 Payload / release-artefact impact

- New `lib.sh` **functions** live inside `scripts/upgrade/lib.sh`, already a family member (`executor_family.sh:107`) ⇒ **no new file**, no `executor_family_paths` entry (`:189-199`), no `exec_paths` change (`:189-197`), no `stage.sh` payload change. The working-tree census (`stage.sh:804-807`) only refuses **new files** under `scripts/upgrade/` and `scripts/maintenance/`.
- 🔴 **`PIPELINE_SCRIPTS_REV` (`lib.sh:108`) must be re-pinned to the merge commit.** `tests/test_executor_family_payload.sh:617-620` asserts repo-vs-payload stamp equality — **that is the test that fails if it is missed.**
- 🔴 **New journal event names must be ADVISORY (non-terminal).** There is no central enum for `history` event-kind strings, but if an event is terminal/wake-relevant it must be registered in `upgrade_journal.py` `_TERMINAL_EVENTS` (`:5181`) / `RESTART_TERMINAL_EVENTS` (`:5250`), and `tests/unit/tools/test_upgrade_serving_green_closer.py:713` asserts `len == 10` — **that assertion breaks if a satellite event is registered.** Keep them advisory; pin the literals in twins §D instead.

---

## 5. Deliverable 5 — Runs-from consequence and the minimal operator workaround

### 5.1 Runs-from mechanics

`daemon/tools/upgrade_tools.py:_resolve_scripts_dir` (`:2314-2348`) resolves in order: (1) `ENSEMBLE_UPGRADE_SCRIPTS_DIR` env override → `expanduser().resolve()`; (2) the repo checkout this module lives in; (3) `<install_dir>/scripts/upgrade`. **First candidate with `lib.sh` wins.** The live install's `.env:107` sets `ENSEMBLE_UPGRADE_SCRIPTS_DIR=/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade`, so **the pin worktree always wins for the live daemon**, bypassing the release-local bundle. `scripts_pin_from_env` (`executor_family.sh:540-570`) reads the same key when stage runs outside the daemon env. `stage.sh:1186-1190` then calls `stage_scripts_pin_advance(PIN_SCRIPTS_DIR, SOURCE_COMMIT, FLOOR_COMMIT, REPO_ROOT)`, which `git checkout --detach <SOURCE_COMMIT>` in the pin worktree after guards: target present in the object store (`:778`), floor ancestor (`:782`), stamp coverage empty (`:787`), pin ≠ staging tree (`:791`), mkdir lock (`:795`), clean tree (`:843`/`:848`), checkout (`:856`).

⇒ **A `lib.sh` fix merged now takes effect only from the FOLLOWING staged release onward.** The currently staged v0.32.92/.93 and the pin at `88d52baa…` predate the fix, so **the next promote runs the OLD `lib.sh` and halts at 78** regardless of which version is promoted.

**Read-only verification (no systemctl):** `grep ENSEMBLE_UPGRADE_SCRIPTS_DIR /home/nea/agents-ensemble/.env` (line 107) → pin path; `sha256sum <pin>/scripts/upgrade/lib.sh` → must **differ** from `88d52baaf456d76aed6bae071086199753ca13c4d76268cb431f9a0164320c25` for the fix to be present.

### 5.2 Options

| Option | Verdict | Reasoning |
|---|---|---|
| **(a) Operator stops `ensemble-views.service` before the ceremony** | ✅ **RECOMMENDED as the bridge** | See §5.3. |
| **(b) Advance `ENSEMBLE_UPGRADE_SCRIPTS_DIR` / the pin by hand** | ❌ **NOT SANCTIONED — reject** | An operator `git checkout --detach <commit>` in the pin worktree bypasses all six `executor_family.sh` guards (`:778/:782/:787/:791/:795/:843/:848/:856`) and makes the ceremony run scripts that do **not** correspond to the release being promoted — `manifest.scripts_pin_commit` would disagree with the executed `lib.sh`, and the journal's stage-scripts-advance row would be absent. A **provenance/audit hazard**, not merely a risk. |
| **(c) Re-stage a new release (v0.32.94+) carrying the fix** | ✅ **RECOMMENDED as the permanent fix, in parallel** | The smallest change that makes the next promote clean *permanently*: merge the fix, cut a release per the ordering rules (integration tip → bump commit → annotated tag **at the bump** → push explicit refspecs, never `--tags` → stage detached at the tag), then `stage.sh:1186-1190` advances the pin automatically. **It does not help the already-staged release**, so (a) is still needed as the immediate bridge. |
| **(d1) A new sanctioned, journaled targeted preflight skip** | ❌ **Reject** | By construction it creates a path that bypasses the dual-fight check. Scoped narrowly enough to be safe ("skip only pids whose cgroup is a known satellite unit's cgroup"), it **is** the (c) fix, not a skip. |
| **(d2) Remove the `.wants` link** | ❌ **Reject** | Breaks the documented pull-in contract and **orphans the satellite at boot**; trades a one-ceremony dark window for a permanent boot-time gap. |

### 5.3 Recommended bridge — operator pre-stop, with the safety argument

**Operator steps** (agents cannot issue the verb — `daemon/tools/_systemctl_guard.py` refuses `systemctl stop ensemble-views.service`):

1. **Verify before (read-only):** `ss -ltnp \| grep 9850` shows pid `941855` listening; `/proc/941853/cgroup` and `/proc/941855/cgroup` are `…/ensemble-views.service`; main pids `927509`/`927511`/`927371` are in `…/ensemble-main.service`.
2. **Operator runs `systemctl stop ensemble-views.service`.**
3. **Re-verify (read-only):** `/proc/941853` and `/proc/941855` are gone; nothing listening on 9850; main pids unchanged.
4. **Run the promote ceremony** (agent-driven; the scripts still execute the old `lib.sh`).
5. **Verify after (read-only):** 9850 listening again on a **new** pid whose cgroup is `…/ensemble-views.service` and whose `/proc/<pid>/exe` resolves under `releases/<new>/`; the `current` symlink advanced; main pids unchanged/revived.

**Why preflight passes:** with the satellite down, tier 1a (`pgrep -f …/current/ensemble-prod`) no longer matches the satellite pids, so the owned set contains only main-unit pids whose cgroup is inside `ensemble-main.service` ⇒ no `__DUALFIGHT_FAULT__` ⇒ exit 78 does not fire. Check B likewise.

**Is it a no-op relative to the ceremony's own `PartOf=`-propagated stop?** *Almost, but not exactly — and the difference is the point.* The main's stop **would** have propagated an unconditional `PartOf=` STOP to the satellite anyway, so the end state is the same. What pre-stopping changes is (i) the **preflight outcome** (the offenders are absent from the owned set, so the old `lib.sh` does not halt), and (ii) the **return path**: a satellite that is *down* is **not** restarted by `PartOf=` (TRY-RESTART ⇒ `JOB_NOP`, §1.1 Q1), so recovery now depends **entirely on the `.wants` symlink pull-in** at the main's `JOB_START`/`JOB_RESTART`. That symlink is verified present on disk (`/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service → /etc/systemd/system/ensemble-views.service`).

**Safety argument — the stray halt is not weakened:**
1. The check is **untouched**: the predicate, the anchored match at `:10996`, the token at `:11004` and `exit 78` at `:11075` all stand. A genuinely stray pid running `/home/nea/agents-ensemble/current/ensemble-prod` outside any unit cgroup still fires exit 78 with the unchanged token.
2. The workaround removes the offending pids by **legitimately stopping a unit-supervised process**, not by widening or skipping the predicate.
3. If a genuinely stray pid appears between the pre-stop and the ceremony, exit 78 fires correctly and the ceremony halts — the desired behaviour.

**New failure mode and its bound:** if the wants-link does **not** pull the satellite back, the public views surface stays **dark**. Detection without systemctl: `ss -ltnp` shows nothing on 9850; the satellite's bind stops answering; no pid with cmdline `…/current/ensemble-prod` exists in the `ensemble-views.service` cgroup. Mitigation: the operator hand-starts the unit. **The dark window is bounded by the ceremony window plus the operator's detection time — and if the ceremony aborts before the swap, the satellite stays down until hand-started; the runbook must say so explicitly.**

### 5.4 What must NOT be done

| Move | Harm |
|---|---|
| Setting `ENSEMBLE_SUPERVISION=script` for the ceremony | Opts out of unit supervision **entirely** (and is refused on Darwin) — not a targeted skip; it would mask a genuine stray. |
| Editing `lib.sh` in the pin worktree by hand | Bypasses the `executor_family.sh` guards, breaks the stage-scripts-advance audit trail, provenance hazard. |
| Deleting the `.wants` link | Orphans the satellite at boot; breaks the pull-in contract. |
| Any `systemctl` verb issued by an agent against `ensemble-*` | Fence breach; `_systemctl_guard.py` refuses it anyway. |

---

## 6. Deliverable 6 — Test plan

### 6.1 Three mandatory unit tests

**Harness style (shared):** source `scripts/upgrade/lib.sh` in a subshell and override only the external seams. Available and precedented: `SYSTEMCTL_BIN` (`lib.sh:7864`), `SUPERVISION_UNIT_DIR` (`lib.sh:7873`), `_supervision_owned_pids` stub, `_supervision_pid_cgroup_path`/`_leaf` stubs, PATH-injected `lsof`/`curl`/`uname` stubs (`tests/test_supervision_stop_handback.sh:115,216,239`), `INSTALL_DIR` fixture.

🔴 **There is no `/proc` root seam on the supervision path** (`ENSEMBLE_RETENTION_PROC_ROOT` exists only for retention, `lib.sh:12485`). Fake pid entries must therefore be injected **at the `_supervision_*` function seam**. **If the new code reads `/proc` directly, a new seam must be added deliberately** — this is an architecture constraint on the helper's internals, not a testing convenience.

#### (i) Supervised satellite ⇒ preflight PASSES
**File:** `tests/test_satellite_classification.sh` (new; same family as `tests/test_supervision_classify.sh`).
**Fixture tree:** `$UNITDIR/ensemble-main.service` (minimal); `$UNITDIR/ensemble-views.service` whose **base** file declares `PartOf=ensemble-main.service` (mirroring `scripts/systemd/ensemble-views.service:14`); `$UNITDIR/ensemble-main.service.wants/ensemble-views.service` → `../ensemble-views.service`; `$UNITDIR/ensemble-views.service.d/10-local.conf` carrying **`[Service]`-only** keys; owned-set stub printing pid `941853`; cgroup stub returning `/system.slice/ensemble-views.service`; systemctl stub answering `is-active=active`, `MainPID=941778`, `ControlGroup=/system.slice/ensemble-main.service`.
**Invocation:** `INSTALL_DIR=$FIXT SUPERVISION_UNIT_DIR=$UNITDIR SYSTEMCTL_BIN=$STUB PORT=19991 ENSEMBLE_SUPERVISION=unit ENSEMBLE_RESTART_UNIT=ensemble-main.service bash -c '. lib.sh; supervision_preflight'`
**Assertions:** rc 0; no `__DUALFIGHT_FAULT__`; no `owned-pids-outside-unit-cgroup`; journal contains a row classifying pid `941853` as `satellite`; the `ENSEMBLE_SUPERVISION_OUTCOME=` line still prints.

#### (ii) Genuinely stray pid ⇒ **still exit 78, unchanged token**
Same suite, section "stray stays stray". **Each cell asserted rc 78:**
1. `ensemble-shadow.service` self-declares `PartOf=ensemble-main.service` but has **no `.wants` link** and its `ExecStart` is `current/ensemble-prod` (the named attack).
2. cgroup `/system.slice/ensemble-ghost.service` with **no backing unit file**.
3. `PartOf=` present **only in a drop-in**, absent from the base file.
4. `ExecStart` pointing at a copy of the binary **outside** `$INSTALL_DIR/scripts/systemd/`.
5. Unit file **unreadable** (mode 000) and **unparsable** (garbage bytes) — assert fail-**closed**, never skip.
**Assertions per cell:** exit status **78**; journal `"event":"halt"`; detail contains exactly `owned-pids-outside-unit-cgroup` (`lib.sh:11004`); **no** `satellite` classification for that pid; and a "not swallowed" probe — the pid appears in no pass/owned log line.

#### (iii) Satellite modified after the last promote ⇒ still passes
Same suite, section "relationship, not recency". **Fixture:** unit/drop-in mtime `22:40Z` (`touch -d`), fake pid starttime `22:56:20Z`, last promote-start journal entry `22:29:51Z`. **Assertion:** rc 0, no fault token.

> **Stated plainly:** **no mtime-vs-last-promote comparison exists anywhere in the seven upgrade scripts** (verified: the only mtime uses are lock pruning `lib.sh:4752-4815`, release eviction `:12610-12769`, executor-lock staleness `executor_family.sh:636-759`, and ISO journal timestamps `lib.sh:493-507`). This test therefore asserts the **absence** of such a threshold rather than exercising one.

**Mutation check that proves it:** a scratch-copy mutation leg (the `tests/packs/preflight_census_test.sh` §4 pattern) greps the `lib.sh` diff for `last.?promote|state\.json.*mtime|stat .*mtime` and asserts **zero hits**; a planted comparison turns the pack red.

**Companion:** a unit file edited at `22:45Z` (after the process start) still classifies by **relationship** ⇒ expected verdict **PASS**. Under the architect ruling in §2.3 there is **no** mtime read at all, so no drift event exists to assert.

### 6.2 Failure-path tests

**File:** `tests/packs/promote_satellite_hooks_test.sh` (drives the real `promote.sh sandbox` on a fixture ladder, `tests/test_supervision_journal.sh` style).

| Scenario | Distinguishing assertion | Journal event |
|---|---|---|
| Satellite refuses to stop | rc = pre-flip halt code (**not** 78); `readlink current` unchanged; txn `flipped=false` | `halt` (pre-TXN), **distinct reason** |
| Stop times out | same, plus a `kind=budget` row naming the hook | `halt` |
| Settled-gate survivor | rc **78**, unchanged token; routed through the **existing** emitter (emitter count still 3) | `halt` |
| Satellite fails to come back | promote rc 0 (COMMITTED); `current` = new; satellite unit inactive | `satellite_degraded` |
| Comes back, post-verify fails | journal + alert; unit **active** with wrong `/proc/<MainPID>/exe` | `satellite_post_verify_failed` |
| Satellite was DOWN before | **zero** `start` verbs in the stub log for that unit | `satellite_left_down` |
| Main fails to start with satellites stopped | rollback path runs the satellite legs: stub log shows `start ensemble-views.service` **after** the main rollback TERM/start | `rollback` + `satellite_restart` |
| Two satellites, one failing | per-unit rows; main commit still occurs; the `satellite_degraded` row names only the failing unit | `satellite_degraded` |

Neighbouring-outcome discriminators: "fails to come back" vs "post-verify fails" are separated by unit state (`inactive` vs `active` with the wrong exe); "refuses to stop" vs "times out" by the journal `kind` (`nonzero_exit` vs `budget`).

### 6.3 Fenced dry-run proof approach

- **FAKE_HOME convention:** `tests/upgrade_test_lib.sh:69-110` — `setup_fake_home` (mktemp `/tmp/ens-upglib-home.XXXXXX`) + `preflight_guard` (4 stages: export took, under `/tmp`, resolved parent under `/tmp`, never `/home/nea`), as used by `tests/packs/executor_cgroup_selfcheck_test.sh:71-72`. Pack variant: `tests/helpers/preflight_pack_common.sh` `pf_fence_init` / `pf_assert_not_live` (`:51-112`), as used by `tests/packs/preflight_census_test.sh:57`.
- **systemctl shim:** PATH-injected stub appending every verb+unit to `$SC_LOG` and **exiting 1 for any argument matching `^ensemble-`**, so a test bug can never drive a real unit. Post-run: grep the log against the expected set only.
- **Fake `/proc`:** injected at the `_supervision_*` seam; `ENSEMBLE_RETENTION_PROC_ROOT` only where retention is exercised.
- **Escape guard:** after the run, assert `HOME` is under `/tmp`, `INSTALL_DIR` is the mktemp fixture, and no path in the stub log resolves under `/home/nea/agents-ensemble`.
- **Fence pins (export explicitly, never `env -u`):** `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **and** `ENSEMBLE_RAM_GUARD=0` (the RamGuard boot sweep kills every `ensemble-exec` unit — anomaly `5ce82363` + the 2026-10-31 incident); per-variable `POSTGRES_*` scrub (never `env -u POSTGRES_*`, which is a silent no-op); no port ≤ 10000; `SUPERVISION_UNIT_DIR` = fixture; **no real `systemctl` on PATH**.
- **mktemp FAKE_HOME rule:** every HOME-derived path resolves under the mktemp FAKE_HOME only, asserted **before** sourcing `lib.sh` (the 2026-10-12 incident deleted two live installs via an unfenced fixture).

### 6.4 Must-stay-green list

| Suite | Asserts | How this change could break it |
|---|---|---|
| `tests/test_supervision_classify.sh` | classifier ladder, `SUPERVISION_UNIT_DIR` heal seam, zero-read arms | a satellite predicate placed **inside** `supervision_classify` changes state/unit cells; the no-heal default must stay |
| `tests/test_supervision_stop_handback.sh` | stop-site DUAL_FIGHT (B1h1, B3), port-holder arm (B4/B7), stop dispatch | a new exit-78 path or reordered check changes `svs-rc`; journal token asserts at `:572`/`:678` |
| `tests/test_supervision_twins.sh` | shell/python agreement (A: 24 cells, B: ladder, C: cgroup parse) | any predicate present only in the shell twin breaks B; a new leaf-parse copy breaks C |
| `tests/test_supervision_e2e.sh` | real-seat E1–E4 incl. the E4 DUAL_FIGHT refusal drill | **E4's foreign owned pid must STILL refuse** — a broad classifier would pass it wrongly |
| `tests/test_supervision_journal.sh` | J1/J2/J3 stamps; refusal-78 with `in_flight` untouched | new journal events in the promote path must not shift J1's snapshot asserts |
| `tests/test_stop_ownership.sh` | foreign-install survival, anchored-path rule, M2 single-TERM | if the satellite predicate leaks into `stop-ensemble.sh` ownership tiers |
| `tests/packs/executor_cgroup_selfcheck_test.sh` | E4-6 ordering: selfcheck **before** dualfight; refusal token | inserting satellite logic **between** them without updating E4-6 |
| `tests/packs/preflight_census_test.sh` | `journal_read` call-site census (base sites unchanged; additions documented) | a new `journal_read` in the satellite path adds an **undocumented** row ⇒ RED |
| `tests/test_executor_family_payload.sh` | family list = shipped set; anti-drift census over `scripts/upgrade/`; **repo-vs-payload stamp equality at `:617-620`** | a new support script under `scripts/upgrade/` must be listed or allow-listed; a stale `PIPELINE_SCRIPTS_REV` breaks the stamp assert |
| `tests/unit/tools/test_supervision_python.py` | python twin outcome table + memo | if the python twin gains a satellite notion it must be fed by the twins suite, not silently |
| `tests/test_upgrade_refusal_vocabulary_census.py` | the tuple `("owned-pids-outside-unit-cgroup", 129, ["scripts/upgrade/lib.sh"])` at `:51`; scanner clean over `scripts/upgrade/*.sh` | the token must **not** be renamed or removed; a **new** halt token must be spec-provenanced |
| `tests/test_release_journal.sh` | T8 DUAL_FIGHT ordering; **structural pin: 3 `lib.sh` emitters of `journal_history_append halt "supervision DUAL_FIGHT (`** | **a 4th emitter, or a reworded prefix, breaks T8's count** — the settled gate must route through the existing marker, not add an emitter |

### 6.5 Coverage gaps (and compensation)

- **The real systemd propagation event is untested** — `PartOf=` TRY-RESTART vs STOP, the `.wants` start actor, and the live unit graph cannot be exercised under the fences. **Compensation:** a documented operator dry-run check in the runbook (read unit files from disk + `/proc/<pid>/cgroup` before and after a sandbox promote) and a read-only post-promote verification (satellite MainPID changed, `/proc/<MainPID>/exe` → `releases/<new>/ensemble-prod`, `/views/livez` 200, a `satellite_verified` journal row).
- **The vanished-pid race in Check A remains untested and unfixed** (I9) — an owned pid exiting mid-census reads as a fault; Check B has vanished semantics at `:11022-11031`, Check A does not. Satellites add a worker child to the owned set, raising the odds. **Separate commission.**
- **Whether the loaded config equals the disk config on the live host** cannot be verified without `systemctl show` (fenced). The **settled gate** is the runtime proof.

---

## 7. Implementation checklist (ordered)

1. **Classification tier** in `lib.sh`, invoked **only** from Check A's `*)` arm (`:10999-11003`): `_supervision_unit_dirs`, `_supervision_unit_effective`, `_supervision_unit_wanted_by`, `_supervision_satellite_of`, `_supervision_pid_satellite`, `_supervision_owned_dispositions`. Shell-shaped sketch:

```sh
# Check A — the ONLY edited arm (lib.sh:10999-11003)
*)  if _supervision_pid_satellite "$pid" "$pcg" "$unit" "$cg"; then
        _log "supervision: owned pid $pid is a supervised satellite of $unit (unit ${pcg##*/}, PartOf + wants-linked + wrapper-anchored)"
    else
        _warn "supervision DUAL_FIGHT: owned pid $pid cgroup '${pcg:-<unreadable>}' is OUTSIDE unit $unit cgroup $cg — two masters"
        echo "__DUALFIGHT_FAULT__"      # unchanged → :11004 token unchanged → :11075 exit 78 unchanged
    fi ;;
```
2. **Resolver hardening:** R-U1 two-phase at `lib.sh:10453-10456` / `:10577-10593`; R-U2 core-first `head`.
3. **Settled gate** in `stop_via_stop_script` (after stop rc 0) — **ship with or before the classifier's first live use**.
4. **Choreography hooks:** `satellite_pre_state_capture`, `satellite_stop_before_sweep`, `satellite_start_if_down`, `satellite_post_verify` — in `promote.sh`, `restart.sh`, `rollback.sh` around their existing stop/start.
5. **Python twin:** `_supervision_classify_satellite` beside `_supervision_classify_leaf` (`upgrade_journal.py:7511`) + shared fixture corpus in `tests/test_supervision_twins.sh` (order-flip rows **mandatory**).
6. **Tests:** `tests/test_satellite_classification.sh`, `tests/packs/promote_satellite_hooks_test.sh`, twins corpus rows, launchd no-op row.
7. **Release bookkeeping:** re-pin `PIPELINE_SCRIPTS_REV` (`lib.sh:108`); keep new journal events **advisory** (no `_TERMINAL_EVENTS` registration); document any new `journal_read` call site for the census pack.
8. **Docs:** correct `architecture-recommendation.md:166` (attribute the start-pull to the **symlink**, not `[Install] WantedBy=`); correct the `Requires=` over-statement; refresh the stale "unit is an artifact, not installed" claims.

---

## 8. Risks

- 🔴 **Silent public-surface outage after a promote in the PID-scope stop branch** — no systemd stop happens, the sweep TERMs the satellite, `Restart=on-failure` will not respawn it, and the existing hand-back probe binds `localhost` so it cannot see a LAN-bound unit. Stop-before-sweep + start-if-down + post-verify are the mitigation; **none of the three exists today.**
- 🔴 **Rogue-unit whitelist (split-brain)** if N2 is loosened to "under `$INSTALL_DIR/`" — that admits `current/ensemble-prod`, which is the attack path itself. Keep N2 strict; the flip condition is an explicit wrapper allow-list, never a directory widening.
- 🔴 **A 4th DUAL_FIGHT halt emitter breaks `test_release_journal.sh` T8** — the settled gate must reuse the existing marker + emitter.
- 🟡 **Resolver inversion** (satellite started before main) — fails closed today (a halt, never a split-brain); R-U1 removes the ordering dependence.
- 🟡 **Twin agreement ≠ correctness** — without drop-in **merge-order** rows in the corpus, both twins can agree on the wrong answer.
- 🟡 **Operator toil until the fix ships** — every promote needs the manual pre-stop until the re-staged release lands.
- 🟢 **Audit ergonomics** — per-pid journal rows should be machine-parseable single lines (`pid|class|leaf|reason`), not prose.

## 9. Decisions pending (leader / user)

1. **Approve the operator pre-stop bridge for the very next promote** (§5.3) — it is the only lever that does not require an unsanctioned action, and the fix cannot reach v0.32.92/.93 as staged.
2. **Approve commissioning the re-stage (v0.32.94+)** carrying this fix, per the release-cut ordering rules — note the pin advance is automatic at stage time and the fix applies from that staged release onward.
3. **Confirm the operator is available** to execute the `systemctl stop` / hand-start steps (agents cannot).
4. **Rule on the post-verify exit policy** — the design recommends "main commits, `satellite_degraded` journal + alert, no auto-rollback"; if the leader prefers a hard halt after the flip, that trades a good promote for a satellite outage and must be stated explicitly.

## 10. Open questions

1. Whether the **loaded** config of `ensemble-views.service` equals its disk config on the live host (needs `systemctl show` — fenced). The settled gate answers it at stop time; an operator read-only check can answer it earlier.
2. Whether `.requires/` should be accepted as equivalent to `.wants/` — recommended for symmetry, no live instance to exercise.
3. The pre-v249 lower bound of the `PROPAGATE_RESTART` atom (the atom file does not exist at v239; v249 ≡ v255 confirmed). Matters only for hosts older than v249.
4. Whether `heal_unit` (`~lib.sh:10660`) can enumerate "another live owned unit" — the heal-rung guard against adopting a satellite of a different live unit is carried to the implementation lane.
5. Whether the satellite's `ExecStart` wrapper execs `current/ensemble-prod` byte-identically at **every** release (verified for the current release's daemon child; the wrapper path itself was not verified).

---

## 11. IMPLEMENTATION NOTES AND CORRECTIONS (2026-12-19, this commission)

Recorded by the implementing lane (branch `feature/promote-supervised-satellites`). The design
above is implemented as written except where a **correction** is stated here:

1. **§7 item 8 — the live-views packet corrections APPLIED in place (dated 2026-12-19):**
   `live-views-standalone-public-surface/architecture-recommendation.md` (the `[Install] WantedBy=`
   mis-attribution → the runtime actor is the **`.wants` symlink**; the `Requires=` over-statement
   corrected: `Requires=` + `After=` couples START failure, `BindsTo=` couples runtime death; the
   `PartOf=` restart half is TRY-RESTART), `proofs-and-release.md` (§A.7 STATE PLAINLY and the
   open question), and `phase-a-standalone-role.md` (§7 heading + open question).
2. **Drop-in merge order confirmed against `systemd.unit(5)` (systemd 255, the host's man page):**
   "Drop-in files in /etc/ take precedence over those in /run/ which in turn take precedence over
   those in /usr/lib/ … Multiple drop-in files with **different** names are applied in
   **lexicographic order, regardless of which of the directories they reside in**", and a basename
   found in two directories resolves to the **highest-precedence** directory. Both twins implement
   that (first-dir-wins per basename, then basename-lexical merge). The twins corpus pins it with
   order-flip rows.
3. **Strictness choices (both twins identical, fail-closed):** an inline `#`/`;` or a quote
   character on a CONSUMED key line (`PartOf`/`ExecStart`/`Type`, or a drop-in relationship key)
   is `unit-unparsable`; any non-comment line with a trailing `\` is `unit-unparsable`; a
   non-comment line without `=` is `unit-unparsable`. Extra refusal reasons beyond §2.2:
   `unit-type-refused` (Type ∈ oneshot/dbus/unknown), `exotic-alias`, `dropin-unreadable`,
   `install-dir-unresolvable`. The rc contract carries the unknown class: 0 satellite · 1 stray ·
   2 unknown (`unit-unreadable|unit-unparsable|dropin-unreadable`).
4. **One seam use in Check A (test-enablement, behaviour-identical):** the per-pid cgroup read in
   Check A now calls the existing twins-pinned `_supervision_pid_cgroup_path` (same `[ -r ]` +
   `tail -n1` + `${pcg##*:}` parse; no third copy) so the classification suite can inject a
   synthetic cgroup at the `_supervision_*` seam. The anchored compare at `:10996` and every other
   arm are byte-identical; the side table (`mktemp`, allocated beside `df_tmp`) is the only other
   additive line outside the `*)` arm.
5. **§2.3 hash pin / wrapper consistency / role marker** are LOGGED DIAGNOSTICS only (never
   gates; the live wrapper is host-patched so a gate would fail-close).
6. **`PIPELINE_SCRIPTS_REV` (GAP, not satisfiable in this branch):** the pair
   (`PIPELINE_SCRIPTS_REV` + `PIPELINE_SCRIPTS_FLOOR_COMMIT`) can only name a commit that exists
   after the merge; `tests/test_executor_family_payload.sh:617-620` compares a payload built from
   the SAME file (it cannot fail on a stale stamp) — the real gates are
   `tests/test_pipeline_scripts_floor_stamp.sh` (pair equality + resolvable + ancestor) and
   `stage.sh`'s coverage gate. The pair is left untouched; the RELEASE BUMP runs
   `scripts/bump-pipeline-floor.sh` after merge (single-writer mechanism).
7. **Census:** two new `journal_read` call sites (`_satellite_recorded_pre_state`,
   `satellite_pre_state_record`) — documented in `tests/packs/preflight_census_test.sh` (total
   42).
