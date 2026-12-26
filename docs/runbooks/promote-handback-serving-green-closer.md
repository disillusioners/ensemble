# Promote hand-back and the serving-green stale-txn closer

**Owner:** the promote/upgrade pipeline (`scripts/upgrade/`, `launcher.sh`, the
daemon's upgrade-journal sweep).
**Commission:** `promote-handback-halt` (incident run
`r-20261101-212542-8279`, target `v0.28.5`, 2026-11-01).

---

## 1. The incident this runbook explains

A promote **halted at hand-back** (the hand-back verifier's budget raced the
~3 min unit-active→serving boot — Phase 1 owns that verifier), leaving the
promote transaction **OPEN** with `flipped=true`. The target was **serving
all-green** (`livez` alive + `readyz` all-components-true).

At the next launcher boot the launcher's journal sweep saw a stale flipped txn
and executed its **AUTO-ROLLBACK** disposition: `current` → the previous
release, the healthy target **quarantined**, a rollback counted, the cooldown
armed. The next re-promote was refused: *"version 'v0.28.5' is QUARANTINED —
cleared only by re-staging"*.

**The owner's ruling (Discord 2026-11-01):** *"Don't roll back if that isn't
needed — when the new version is working and living, there is no reason to
roll back."* ⇒ **SERVING-GREEN = STAY**; rollback is reserved **exclusively**
for genuinely unhealthy serving.

The launcher's sweep is **structurally blind** to serving health: it runs
*before* the daemon child starts (`launcher.sh` — the journal sweep runs in
`main()`, the daemon child starts later in `run_loop`), so "the port is down"
cannot distinguish "the target is broken" from "this very boot is starting the
target". Hence the **split closer**: the launcher can only make a
**positive** verdict; the daemon (which is up) can read its own health.

---

## 2. The disposition table (read this first)

A stale, **flipped** promote txn is disposed of by ONE of three decision-
makers, all sharing this table:

| # | Decision-maker | When it runs | GREEN ⇒ | NOT-GREEN ⇒ |
|---|---|---|---|---|
| 1 | **Launcher boot sweep** (`launcher.sh`) | every launcher boot (pre-daemon) | commit-close | DEFER (bounded) |
| 2 | **Daemon janitor sweep** (`upgrade_journal_sweep.py`) | every 90 s tick (while the daemon is up) | commit-close | verdict + rollback **request** |
| 3 | **Promote-entry adopt** (`lib.sh` `adopt_stale_txn`) | the next promote against an unresolved txn | commit-close, the promote continues | the existing chain |

**The canonical GREEN predicate** (all three sides):

> **`/livez` 200** ∧ the reported **`version` == the v-stripped target**
> (`v0.28.5` vs `0.28.5` — the asymmetry is real) ∧ **`/readyz` 200** whose
> body reports **`ready`**.

**The authorization conjunct** (OQ-C-11, RATIFIED): a serving-green
commit-close fires only when **BOTH** hold — the positive serving verdict
**AND** an `intent_flip` history event naming **that same target**. A positive
health read proves the daemon is *running* the target; it does **not** prove
the flip was operator-authorized. Absent the authorization evidence: the
launcher **defers**, the daemon **takes no action**, the adopt path takes the
**existing** chain (a documented divergence — see §6).

**The three rollback-eligibility paths — a CLOSED set (there is no fourth):**

| Path | Trigger | Speed |
|---|---|---|
| **BROKEN** | the launcher got an HTTP answer and it was wrong (`/livez` non-200) | **immediate** — the existing chain fires now |
| **`rollback_requested`** | the daemon wrote the request event for this `(target, txn)` | **immediate** — the launcher re-probes and then executes the existing chain |
| **AMBIGUOUS** | no answer / wrong version / `/readyz` not ready | **bounded** — after ≥3 qualifying observations ∧ owner-dead ∧ `intent_flip` ∧ never-green-observed |

**Everything else DEFERS** (a journaled `sweep_deferred` row; the txn stays
OPEN; no quarantine, no counter, no cooldown, no rollback).

---

## 3. Reading the journal after the fact

| Event | Meaning | Operator action |
|---|---|---|
| `serving_green_commit` | a stale flipped txn was closed because the target is **serving green** — no rollback, no quarantine, no counter, no cooldown | none — this is the healthy outcome |
| `quarantine_cleared_serving_green` | a wrongful quarantine was **cleared** (the target was serving green) — the explicit clearance event the promote-entry gate accepts | none (the next promote is accepted) |
| `sweep_deferred` | the sweep saw the txn and **deferred** — the detail carries a greppable reason (`ambiguous-absent`, `ambiguous-mismatch`, `ambiguous-unready`, `ambiguous-probe-unprobeable-<detail>`, `request-probe-unprobeable-<detail>`, `green-without-intent-flip`, `request-green-without-intent-flip`, `green-owner-alive` (currently **UNREACHABLE** — AM-P2-18 returns on owner-alive ∧ hb-fresh before this arm; retained defensively), `never-green-observed-violated`, `observation-not-qualifying`, `journal-size-guard`, `tempfail-exit-not-counted`) | read the reason: `green-without-intent-flip` ⇒ the flip was **unauthenticated** (operator resolution needed); `ambiguous-*` ⇒ the target is not serving (the ceiling will fire); `*-probe-unprobeable-<detail>` ⇒ the probe could not answer (the detail names the class — e.g. `no-port`, `port-out-of-range`) |
| `serving_unhealthy` | the daemon judged the target **not serving** (outside grace) | the launcher executes the rollback at its next boot |
| `rollback_requested` | the daemon's rollback **request** (a request, never an execution) | the launcher executes it at its next boot; a **request** never pages "auto-rollback happened" (the alert kind is `upgrade_serving_unhealthy_requested`) |
| `sweep_rollback` | a rollback was **EXECUTED** (the existing chain) | the anti-flapping counter moved; at 12/24h promotes are refused |
| `satellite_rolled` | the post-commit **satellites hand-back verdict** (`satellite rolled: ok` / `satellite rolled: FAILED <reason>` — unit active + one listener + livez per managed satellite; NON-FATAL for the promote's exit code) | `ok` ⇒ none; `FAILED` ⇒ read §11 and the satellites-cutover runbook §9 (audit tail, monitor, escalation) |
| `satellite_handback` | the satellites check's SKIP rows (`manager disabled` / `check disabled` / a malformed target) | none unless the skip was unintended (`ENSEMBLE_SATELLITES_ENSURE=0` in the install `.env` skips the manager AND this check) |

**Alert kinds** (SSE): `upgrade_serving_unhealthy_requested` (a request),
`upgrade_auto_rollback` (an executed rollback or a quarantine),
`upgrade_serving_green_restored` (a clearance). `serving_green_commit` and
`sweep_deferred` are **silent** (a good outcome and a hold are not outcomes).

---

## 4. The kill-switches (TWO — both default to enabled)

| Switch | Side | Default | `=0` means |
|---|---|---|---|
| `SWEEP_SERVING_GREEN_ENABLED` | launcher | **1** | restore **today's** unconditional auto-rollback disposition (the escape hatch for an unverified platform) |
| `ENSEMBLE_UPGRADE_SERVING_GREEN_CLOSER` | daemon (read **per tick**) | **1** | disable the closer lane entirely — no `serving_green_commit`, no `serving_unhealthy`, no `rollback_requested` |

Both are named here for the operator; the launcher-side switch is the second
enumerated hard **ceremony pre-step** — its value must be stated in the
ceremony notes. `=0` is an escape hatch, **never** a permanent state.

**The LD-1(e) reversion family is a TRIO** (review-fix m7, 2026-11-20): the
two switches above **plus** `WATCHDOG_HOLD_ENABLED` (default **1**; `=0`
runs the ceremony without the watchdog hold — prevention off, containment
(c) the only defence). Together these three add-only kill-switches revert
the LD-1 envelope's protections (async serving-green observation, the
closer lane, watchdog prevention) to the base halt-for-human / unconditional
dispositions — the complete revert surface, named once here.

**The watchdog hold's LINGER dependency (user-bus migration, 2026-12-19).**
The keepdog restore transient (`ensemble-keepdog-restore-<run_id>`) is minted
with `systemd-run --user`. The repair executor itself runs as the DAEMON's uid
(1000), but its manage calls escalate via `sudo -n` (both restore paths set
`ENSEMBLE_SYSTEM_MANAGE_VIA_SUDO=1`), so the `systemctl` CHILD runs as ROOT
while the payload stays uid 1000. Two operator consequences, both loud:
(a) **`Linger=yes` for `user@1000.service` is LOAD-BEARING** — without it the
user bus disappears with the last login session and the restore transient can
never fire (the hold degrades to containment (c), and the ceremony says so);
(b) if `user@1000.service` itself goes away (hard stop of the user manager, no
reboot), the restore transient dies with it: the held watchdog timer then stays
**stopped** — the watchdog is HELD, reported, never silent — until an operator
re-arms it (`sudo systemctl start <timer>` — `sc_manage` is a lib.sh shell
function, not an operator command) or the host
reboots (a stopped-but-**enabled** timer is re-armed by systemd at boot, which
is why the hold never `disable`s).

A third knob exists for the daemon's boot-grace horizon:
`UPGRADE_CLOSER_BOOT_GRACE_S` (default **300**, **env-overridable, RAISE-only**
— it may never be lowered below the hand-back budget's 300 s floor, because
both windows must cover the same measured unit-active→serving boot).

Note the two windows are DIFFERENT knobs with a shared floor:
`HANDBACK_VERIFY_BUDGET_S` (default 300) is the **shell-side verify-budget
ceiling** — how long the hand-back verifier waits for the unit to serve —
while `UPGRADE_CLOSER_BOOT_GRACE_S` is the **daemon-side boot-grace
horizon**. The daemon's effective grace is floored at
`max(UPGRADE_CLOSER_BOOT_GRACE_S, HANDBACK_VERIFY_BUDGET_S)`, so raising the
verify budget can never leave the closer judging NOT-GREEN before the
verifier has finished waiting.

---

## 5. The bounded absent-ceiling (and the large-journal regime)

The launcher counts **qualifying AMBIGUOUS observations** in a
**launcher-local** file `<INSTALL_DIR>/.sweep-defer-<run_id>` (not a journal
field — the launcher cannot create one; the file is O(1) and survives launcher
restarts). The file records `absent=`, `mismatch=`, `unready=` and `broken=`.
There is **no** `green=` flag: the plan-mandated sticky `green=` counter was
dropped (it was never implemented — the ladder's increment case covers only
absent/mismatch/unready) and `intent_flip` is the declared mechanism. The
never-green predicate is therefore a **journal-row** check (below).

* The ceiling fires at **3** qualifying observations (`SWEEP_DEFER_CEILING`).
* A **qualifying** observation requires `owner-dead` ∧ `intent_flip` ∧
  `never-green-observed` — all three.
* **never-green-observed** = no GREEN observation has EVER been recorded for
  this txn — judged **solely from the journal history** (a
  `serving_green_commit` / `quarantine_cleared_serving_green` row for this
  target; the AM-P2-1 crash-prefix shape — the row landed while the txn was
  still open — is included). Once such a row exists the ceiling is
  **permanently ineligible** for that txn.
* The counter file is **deleted** when the txn commits or rolls back.

**The large-journal regime.** The launcher has a journal-size guard
(`SWEEP_JOURNAL_SIZE_GUARD_BYTES`, 98304 by default). Past it the launcher's
never-green path **degrades to a conservative defer** — it **never** rolls
back there. In that regime the **daemon-side closer is the only automatic
rollback path** (it parses the journal in-process, so it is not subject to the
launcher's history-extraction cost).

---

## 6. The known residuals (operator-bounded)

| Residual | Shape | What the operator does |
|---|---|---|
| **GREEN but unauthorized** | the target is serving green but there is **no** `intent_flip` evidence for it (a hand-edited or forged journal) | the txn stays OPEN by design: it is **not** committed (never commit-close an unauthorized flip) and **not** rolled back (serving-green = stay). Resolve it manually: verify the flip's provenance, then either re-stage/promote deliberately or roll back with `rollback.sh` |
| **No further launcher boot** | `tempfail-75` (a persistent tempfail is normally *"PG unreachable?"* — an environmental failure) and `clean-exit-0` produce **no** further launcher boot, so the launcher's bounded ceiling can never be reached | the terminal escape is a **manual** `rollback.sh` (it counts toward the 3/24 h cap and arms no cooldown). `systemctl restart ensemble-main` advances the sweep |
| **A live owner** | a slow-but-live promote (the 900 s ceremony cap exceeds the 600 s staleness gate) | the sweep **leaves the txn open** (the owner-liveness conjunct) — a live promote is never disowned |

---

## 7. The v0.28.5 note

`quarantine_cleared_serving_green` **cannot rescue v0.28.5 itself** — the
event fires only while the target **is serving** green, and v0.28.5 was rolled
back off the live symlink (`current` = `v0.28.4`, `quarantined` =
`['v0.28.5']`). The live v0.28.5 therefore stays quarantined and must be
**re-staged** — which is precisely what this lane's content ships as (the
next release). The clearance path exists for the **future** wrongful-quarantine
shape (a release that is serving green and gets quarantined by a halt).

---

## 8. Where the code lives

| Piece | File |
|---|---|
| the launcher ladder + the purity-safe probe | `launcher.sh` (`_js_serving_probe`, `_js_sweep_flipped_disposition`, `_js_sweep_rollback_chain`, `_js_serving_commit_close`) |
| the defer counter | `launcher.sh` (`_js_defer_counter_*`, `<INSTALL_DIR>/.sweep-defer-<run_id>`) |
| the daemon closer | `daemon/services/upgrade_journal_sweep.py` (`sweep_serving_green_closer`, `UPGRADE_CLOSER_BOOT_GRACE_S`) |
| the journal vocabulary + the alert map | `daemon/tools/upgrade_journal.py` (`ALERT_KIND_BY_EVENT`, `_TERMINAL_EVENTS`, `WAKE_EXCLUDED_EVENTS`, the per-entry readers) |
| the shell readers + the gate amendment + the adopt path | `scripts/upgrade/lib.sh` (`journal_history_has_intent_flip`, `journal_quarantine_cleared_serving_green`, `promote_entry_check`, `adopt_stale_txn`) |
| the operator pins | `tests/packs/promote_handback_halt_serving_green_test.sh`, `tests/unit/tools/test_upgrade_serving_green_closer.py` |

---

## 9. Phase 3 — the ceremony preconditions (the cooldown rider + the scripts-pin advance)

**The rider.** The launcher's rollback-cooldown arm (`_js_count_rollback`)
was BSD-only (`date -jur`): on GNU the dialect fails, the fallback wrote
`cooldown_until = NOW`, and the ADR-005 10-minute anti-flapping window was
**silently disarmed** — the same incident night, the armed stamp *predated*
the sweep row that armed it. The arm is now a two-`uname` dispatch; on an
**unrecognized platform** it writes an **unparseable marker** so the
ceremony-side consumer (`lib.sh` `journal_cooldown_active`) reads the
cooldown as **ACTIVE** (fail-closed — the window stays armed, never silently
disabled). The fix ships **inside `launcher.sh`**, i.e. in the release
payload ⇒ it reaches live **at the next promote** (interim protection = the
daemon-side closer + the launcher defer path above). Pins:
`tests/test_launcher_cooldown_arm.sh`.

### 9.1 The two-sided release-bump requirement (giter-owned, stage-time)

The release bump commit MUST set **BOTH** of these to the **SAME merge
commit** (the commit that introduces this lane's ceremony-relevant
`scripts/upgrade` + promote semantics):

| Channel | Site |
|---|---|
| the daemon-side arm-time floor | `daemon/tools/upgrade_tools.py` → `PIPELINE_SCRIPTS_FLOOR_COMMIT` |
| the scripts-side stamp | `scripts/upgrade/lib.sh` → `PIPELINE_SCRIPTS_REV` |

They are two provenance channels for one fact ("the two travel together",
D6-8/T6.15/AC15). `stage.sh` **refuses to stage (exit 78)** when either side
is unset / not a sha / unresolvable / not an ancestor of the built tree, or
when the two differ; the staged manifest carries
`pipeline_scripts_floor_commit` so the artifact is self-describing. The
executable proof lives in `tests/test_pipeline_scripts_floor_stamp.sh`
(P3-PIN-13/-14 + the in-tree equality pin).

### 9.2 The USER-OWNED ceremony precondition (stated — not this lane's work)

> **Before the next scripted ceremony, the live `.env`
> `ENSEMBLE_UPGRADE_SCRIPTS_DIR` pin must be advanced to a tree whose HEAD
> has the new floor commit as an ancestor.**

* Enforcement: the **arm-time provenance guard**
  (`daemon/tools/upgrade_tools.py`, phase 6 Check 4) is judged **BEFORE**
  `consume_pending_action` — a refusal **never burns the nonce**. An
  **explicit** pin that predates the floor ⇒ **REFUSE pre-nonce** (the guard
  working, not a regression); a **fallback** resolution is a WARNING only.
* The current pin target (`ensemble-src-wt-scripts-pin` @ `22fe83317`)
  predates this lane's floor ⇒ as-is, the ceremony **refuses pre-nonce by
  design**. Advance the pin (or ff the pinned checkout) to a tree containing
  the new floor.
* Second enumerated pre-step: confirm the launcher kill-switch
  **`SWEEP_SERVING_GREEN_ENABLED=1`** (the default) is in force on the
  ceremony's launcher, and **state the value in the ceremony notes** (`=0`
  restores the pre-lane unconditional auto-rollback — an escape hatch,
  never a steady state).
* **Third enumerated pre-step (council A-1, final fold):** if the ceremony
  raises `HANDBACK_VERIFY_BUDGET_S`, the raised value must live in the
  **INSTALL `.env`** — NOT the ceremony shell. `launcher.sh` never sources
  `lib.sh`, so the lib.sh `export` reaches only the pipeline's own
  children (promote/stage/rollback shells); the daemon child sees the knob
  ONLY through the `.env` seam (launcher.sh:226 exports every `.env`
  key). A shell-exported raise is INVISIBLE to the daemon-side grace
  floor (`max(UPGRADE_CLOSER_BOOT_GRACE_S, HANDBACK_VERIFY_BUDGET_S)`).
* **Fourth enumerated pre-step (council A-4, final fold):** ensure
  **`PORT` is set** in the install `.env` before the ceremony. A PORT-less
  boot makes the launcher's serving probe **unprobeable** (never counted,
  never rollback-eligible) — and therefore **defers even a
  `rollback_requested`** rather than executing it unverified; the request
  rides the next correctly-configured boot. While unset, also verify
  `config.yaml` carries a `daemon.port` key — otherwise the daemon
  silently binds the pydantic default (8079) and the probe's target would
  be wrong even with `PORT` set (the launcher now WARNs on that shape).

### 9.3 The disposition doctrine at the gate (the reconciled sentence)

**Serving-green ⇒ NEVER rolled back** (the owner ruling, absolute) ·
**serving-unhealthy ⇒ the existing chain still fires, BOUNDED** by the
absent-ceiling (≥3 qualifying AMBIGUOUS observations ∧ owner-dead ∧
`intent_flip` ∧ never-green-observed). The commission's literal *"NEVER
rollback"* wording is **not** the ratified rule — the bounded ceiling is a
leader-ratified bounded ceiling, and this runbook and the register agree.
---

## 10. Invoke-path policy — release-staged PRIMARY, pinned-worktree RECOVERY (ENSEMBLE-32 Family-3)

This section is the close of the invoke-path story §9 began with the
scripts pin (§9.2). It states the operator-facing hierarchy of how the
promote executor is invoked, post-Family-3.

### 10.1 The primary path — release-staged scripts (complete, fail-closed)

As of Family-3 (commit `fix(upgrade): ENSEMBLE-32 repair lane — payload
plugin-staleness slice, darwin executor self-detach, pinned-scripts policy`),
the staged release payload is the **complete, self-contained invoke path**:

* The payload carries the **whole executor family** — `scripts/upgrade/*`
  (promote.sh, lib.sh, stage.sh, restart.sh, rollback.sh, adopt-unit.sh,
  ledger_check.py, journal_read.py, journal_splice.py, _build_frontend.sh,
  executor_family.sh, status.sh) + `scripts/stop-ensemble.sh`
  + `scripts/install-dir-guard.sh` + the **plugin-staleness predicate slice**
  (`daemon/plugin_subsystem/promote_staleness.py`).
* The plugin-staleness gate (`lib.sh promote_plugin_staleness_check`) resolves
  the predicate module as `<lib.sh-dir>/../../daemon/plugin_subsystem/
  promote_staleness.py` — i.e. two levels up from `scripts/upgrade` — which
  is the payload's own top-level `daemon/` slice. A release-staged promote
  therefore runs its **own** staleness gate from its own payload, with no
  dependency on a repo checkout.
* `stage.sh` runs a **fail-closed staging assertion** before signing the
  manifest: it resolves the staged module, resolves an interpreter with
  PyYAML, and EXECUTES the staged module against a scratch plugin dir,
  expecting a fresh verdict. A payload whose promote would fail its own
  staleness predicate (module absent, module broken, no PyYAML host) is
  **refused at stage time (exit 78)** — never a warning. This closes the
  defect-3 class that killed the v0.30.5 and v0.30.9 release-staged promotes
  at 11:53:15 and 00:49:01 (incident `docs/incidents/
  2026-11-14-macos-launchd-handback-halt.md` §3.3 + §7).

**Rule:** a release-staged promote is the **default**. Operators stage with
`stage.sh`, point `current` at the staged release, and promote from inside
it. No pinned checkout is required for the normal ceremony.

**DEMO/CONFIG CURRENCY (D-2, E2E round 1 — 2026-11-15):** `config.yaml` does
NOT travel with releases (only `launcher.sh` swaps per-release) — the demo
env's `config.yaml` must be **current-schema** before promoting new-era code
onto it. The v0.10.8 rollback binary rejected the refreshed v0.30-era config
with a deterministic pydantic `extra_forbidden` and crash-looped (E2E
evidence, 2026-11-15 08:02–08:05Z). Guarded now: promote's ENTRY carries a
**config-compat check** (`lib.sh _config_compat_check` — slice modules
`daemon/plugin_subsystem/config_compat_{check,contract}.py`) that validates
the install config's key shape against the TARGET release's model contract
BEFORE any stop/flip, refusing (exit 78, `config-incompatible` / remedy:
"migrate config or pin a compatible release") and failing CLOSED when the
contract cannot be evaluated. `stage.sh` mints the contract into the payload
from the target tree; legacy payloads without one are refused at promote
entry (re-stage). DEFERRED (incident §9.4(e)): per-release config transport
(config traveling in the payload like launcher.sh) — the structural fix,
NOT built by this lane.

### 10.2 The recovery / escape hatch — `ENSEMBLE_UPGRADE_SCRIPTS_DIR` pinned worktree

The pinned-worktree pattern (`ensemble-src-wt-scripts-pin`, must contain
`PIPELINE_SCRIPTS_FLOOR_COMMIT`, `upgrade_tools.py` `_resolve_scripts_dir`
~:2029–2061, runbook §9.2) remains the **documented recovery/escape hatch**,
not the default. It is used when:

* the release-staged scripts are damaged or absent (a partial/old install
  predating the D3 packaging lane);
* a sandbox drill needs a specific scripts commit ahead of the staged one;
* the operator is explicitly pinning a scripts tree for a one-off repair
  (the `ENSEMBLE_UPGRADE_SCRIPTS_DIR` knob in `_resolve_scripts_dir`).

When the pin is used, its HEAD **must contain `PIPELINE_SCRIPTS_FLOOR_COMMIT`**
(the daemon-side arm-time floor, `upgrade_tools.py` `PIPELINE_SCRIPTS_FLOOR_COMMIT`
= `68c6ee0558a93a7d519862f2cdca4b0c8c1e320c` at the time of writing). An
explicit pin that predates the floor is refused **pre-nonce** by the
arm-time provenance guard (phase-6 Check 4) — the guard is working, not a
regression. The two channels travel together (§9.1): stamp
(`scripts/upgrade/lib.sh` `PIPELINE_SCRIPTS_REV`) == floor
(`daemon/tools/upgrade_tools.py` `PIPELINE_SCRIPTS_FLOOR_COMMIT`).

### 10.3 Why the hierarchy matters (the regression this closes)

Before Family-3 the *only* working invoke path was the pinned worktree: the
release-staged scripts lacked the plugin-staleness predicate module and refused
FAIL-CLOSED at the gate (incident §3.3, 11:53:15; §7, 00:49:01). Operators
were forced to bypass the release-staged scripts and run from a dev worktree
— which is exactly the "executor scripts must ship with the deployment"
(Nov-11 lesson) promise being untrue. Family-3 makes the release-staged
payload complete AND fail-closes at stage time when it is not, so a
release-staged promote can never reach its own gate without the slice.

### 10.4 Darwin caveat — the executor detaches, the daemon does not

Amendment #1 (no nohup fallback for the DAEMON) is unchanged. On darwin, a
promote invoked from inside the daemon's process tree (the agent-bash lane)
self-detaches via a transient one-shot LaunchAgent (`lib.sh
_executor_detach_self`, `promote.sh` detach block) so the executor survives
the launchd bootout of the daemon job. The daemon itself stays launchd-
supervised. See the incident's §7b (the proven pattern) and
`docs/incidents/2026-09-28-promote-cgroup-teardown.md` (the VM mirror).

---

## 11. Verify satellites after commit — the satellites hand-back check

**Where this comes from:** the roll-silent-exit fix (2026-12-20) — plan
`.agents/shared/planning/satellites/roll-silent-exit-fix-plan.md` (goals G7/G9,
design DD10/DD11; decisions.md §0b rulings 10–11). The promote hand-back now
carries a SECOND verdict besides the main's serving-green one: the managed
satellites'.

**What runs.** After the commit (8a) — i.e. AFTER the main is readyz-green —
and before the final `promote complete` line, `promote.sh` calls
`satellite_handback_check` (`scripts/upgrade/lib.sh`). For each managed
satellite deployment (v1 armed: unit `ensemble-satellite-views@live.service`,
port 9850, livez `/views/livez`) it runs a bounded wait (default 90 s,
env-overridable) asserting: unit ACTIVE with a live MainPID
(`systemctl --user show`), exactly ONE listening socket on the declared port
(`ss`, documented `lsof` fallback), and `/views/livez` answering 200 —
**probed at the deployment's own BIND HOST** (the live views satellite binds
`192.168.1.151:9850`, so a probe at any OTHER address — `127.0.0.1` included —
can never go green on the live host). Host precedence (first that resolves wins):
(1) the literal `ENSEMBLE_SATELLITES_HANDBACK_HOST` override; (2) the
running unit's `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` (from
`systemctl --user show <unit> -p Environment`); (3) the satellite manifest
default for that deployment (`daemon/satellites/manifest.py`
`LIVE_BIND_HOST` = `192.168.1.151` for live/demo, `127.0.0.1` for dev —
mirrored in the shell, the daemon module is never imported). The third
target field (a full `http(s)://` URL) still WINS over every host
derivation. When NO host resolves, the livez stage is UNDETERMINED (never a
fabricated loopback probe): the target reports the DISTINCT verdict
`satellite rolled: UNDETERMINED host-unresolved (…)`, FAILS FAST (no wait
budget burned, no probe) and stays non-fatal — see §11.1.
The listener count is **wildcard-collapsed**: a dual-stack wildcard bind
(`0.0.0.0:P` + `[::]:P`, one logical listener) counts as ONE, each specific
address counts individually, and a wildcard plus a specific address on the
same port is genuinely two sockets (`listener-count=2`).

**Env-scope skip (W5).** The default target is the armed LIVE row, so a
dev/demo/sandbox promote would otherwise burn the full wait on a unit that
is not even armed there and journal a false `FAILED unit-inactive`. The
check resolves the deployment's own env (`_supervision_self_env`:
`ENSEMBLE_SELF_ENV`, then `INSTALL_DIR/.env`, then auto-derive;
dev|demo|live|sandbox) and, when it is not `live` — i.e. when the
satellites manifest is not armed for that env (v1 arms LIVE only —
`daemon/satellites/manifest.py` `load_manifest` `armed_deployments ==
("live",)`) — journals a NAMED skip row
`satellite handback: skipped (not armed for env=<env>)` (event
`satellite_handback`) and returns 0 WITHOUT polling. An UNRESOLVED self-env
does NOT skip (fail-open to the check). This is a distinct, operator-visible
event — never an ok/FAILED row and never a 90 s wait. The same skip
doctrine covers the manager-disabled row
(`satellite handback: skipped (manager disabled)`, from
`ENSEMBLE_SATELLITES_ENSURE` a false token in the ambient env or the install
`.env`, read WITHOUT printing any value) and the check-disabled escape hatch
(`satellite handback: skipped (check disabled)`).

**The empty-target skip (X8).** A target spec that yields NO checkable target
— an all-empty `ENSEMBLE_SATELLITES_HANDBACK_TARGETS` (a spec of separators
only, e.g. `;;`), or a spec whose every entry is malformed — used to return 0
with NEITHER a log line NOR a journal row (the only hand-back exit lacking
both). It now emits the NAMED skip row
`satellite handback: skipped (no targets)` (event `satellite_handback`) plus a
one-line `_warn`: nothing was probed, nothing was waited on, and the promote is
untouched. (An EMPTY value of the variable is NOT an empty spec — it falls
back to the default live target.)

**What the journal says** (event `satellite_rolled`, plus the ceremony log —
`_warn` for the FAILED shapes):

- `satellite rolled: ok (unit=… port=… pid=… elapsed=…s)` — the roll ended in
  a verified, serving satellite.
- `satellite rolled: FAILED unit-inactive | no-mainpid | listener-count=<n> |
  livez=<code> | livez-undetermined | listener-undetermined |
  state-undetermined | timeout` — each named reason is the LAST concrete
  failing observation at the deadline; `timeout` means the state was
  never READABLE (not evidence of a down satellite — check the user bus /
  `systemctl` from the executor's context first); `livez-undetermined` means
  the livez stage could not be READ at all (no probe result — e.g. the curl
  binary was absent), NOT that the satellite answered badly;
  `listener-undetermined` means the listener census could not be READ (neither
  `ss` nor `lsof` usable); `state-undetermined` means the unit state could not
  be READ. Both undetermined reasons name the real gap instead of a stale
  earlier observation (e.g. a `unit-inactive` that contradicts
  `last_state=active`).
- `satellite rolled: UNDETERMINED host-unresolved (unit=… port=… — no bind
  host resolved: set ENSEMBLE_SATELLITES_HANDBACK_HOST or fix the unit
  Environment)` — the satellite was NEVER probed (no bind host resolved): this
  is neither an ok nor a FAILED verdict, and it costs no wait budget. See
  §11.1.
- Skip rows (event `satellite_handback`): `satellite handback: skipped
  (manager disabled)` (`ENSEMBLE_SATELLITES_ENSURE` a false token in the
  ambient env or the install `.env` — read WITHOUT printing any value),
  `satellite handback: skipped (check disabled)`
  (`ENSEMBLE_SATELLITES_HANDBACK_CHECK=0`), and
  `satellite handback: skipped (not armed for env=<env>)` (W5 — the env is
  not an armed satellite deployment), and
  `satellite handback: skipped (no targets)` (X8 — the target spec yielded no
  checkable target).

### 11.0 The RELEASE-AWARE verdicts (2026-12-22 roll-repair)

The hand-back check is RELEASE-AWARE: it reads the running satellite's release
(from `/proc/<pid>/exe` — the same rigid `.../releases/<ver>/ensemble-prod`
shape the E13 resolver requires) and compares it with the PROMOTED version.
A release-blind `ok` is NEVER written.

- `satellite rolled: ok (unit=… port=… pid=… release=<ver> elapsed=…s)` — the
  satellite is alive, serving, AND on the promoted release.
- `satellite rolled: FAILED stale-release (running=<ver> promoted=<ver> unit=…)`
  — the satellite is alive and serving but on ANOTHER release than the one
  that was promoted. Operator-actionable: the default-ON re-ensure monitor
  retries the roll (satellites-cutover runbook §9); escalate on
  `reensure:exhausted`.
- `satellite rolled: UNDETERMINED release-unresolved (…)` — the running
  release could not be read from `/proc/<pid>/exe` (the process is gone, the
  path is not the standard `releases/<ver>/ensemble-prod` shape, or the read
  was denied). NOT an ok: the satellite's release is UNKNOWN.
- `satellite rolled: UNDETERMINED release-unknown (…)` — the PROMOTED version
  is unknown to the check. NOT an ok.

Environment:

- `ENSEMBLE_SATELLITES_HANDBACK_PROMOTED=<ver>` — the promoted version the
  verdict is compared against. `promote.sh` exports it (the promote's
  `$VERSION`); a caller that sources `lib.sh` directly must set it (or export
  `VERSION`). Unset ⇒ the `release-unknown` verdict, never a false ok.
- `ENSEMBLE_PROC_ROOT=<dir>` — **TEST-ONLY** (2026-12-22, M3): honoured
  **only** when `ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1` is also set AND the
  target's unit name carries a **non-live** `@<env>.service` token (dev/sandbox
  only — 2026-12-23; the token IS the gate: the target's own identity). Default
  `/proc`. For a **live** token the seam is **disabled with a loud warn** (it
  can never arm in a live promote), and an UNRESOLVED token (no `@`, or an
  empty segment) **fails closed**. The **skip** applies to the no-`@` variant
  ONLY: a name that carries `@` — even `x@.service`, whose token is empty — is
  accepted by the parser and checked normally against `/proc`; only the SEAM
  fails closed for it. When the seam IS honoured, every `satellite_rolled` row
  it produces carries the disclosure **`testmode=1`** — a redirected read can
  never be mistaken for a production verdict (the ROW is marked, not merely
  the narrative log). This is NOT an operator knob.
  * The env token is taken after the **first** `@` and cut at the **first** `.`
    — `a@b@dev.service` ⇒ the token `b@dev` ⇒ the dev/sandbox branch (the
    explicit test marker is still required). The LIVE comparison is
    **case-insensitive**: `@LIVE`/`@Live` are live targets too (the seam off).
  * An **empty** `ENSEMBLE_SATELLITES_HANDBACK_TARGETS` is **NOT** "no targets":
    the `:-` default falls back to the LIVE row (fail-safe — the hand-back
    still judges the live satellite). "No targets" needs an explicitly empty
    target list (e.g. `;;`).
- The comparison is BYTE-IDENTICAL on the v-prefixed basename (`v0.32.131` ==
  `v0.32.131`): a non-v label reads as a MISMATCH — a FAILED verdict, never a
  false ok.

### 11.1 The UNDETERMINED verdict — no bind host resolved

When NONE of the three host sources resolves, the livez stage cannot be
probed at all. That is NOT a failure verdict and NOT a timeout — the check
emits a DISTINCT verdict, fails fast and says so loudly:

```
satellite rolled: UNDETERMINED host-unresolved (unit=… port=… — no bind host resolved: set ENSEMBLE_SATELLITES_HANDBACK_HOST or fix the unit Environment)
```

* **What it means.** The satellite was NEVER probed: the verdict says NOTHING
  about the satellite's health (it may be perfectly serving). It is the
  operator's cue that the CHECK could not see — the mirror image of
  `FAILED timeout` (where the check could not READ the unit state).
* **Fail fast.** No wait budget is burned — no 90 s poll and no livez probe;
  the target returns immediately. The verdict stays NON-FATAL: the check
  returns 0 and the promote's exit codes (0 committed · 1 rolled back ·
  78 refusal) are untouched.
* **The two ways to fix it.**
  1. **The operator override** — set `ENSEMBLE_SATELLITES_HANDBACK_HOST=<bind
     host>` for the promote (it wins over every host derivation).
  2. **The unit's own Environment** — fix
     `ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST` in the satellite unit's
     systemd `Environment=` so the running unit reports its real bind address.
     (The manifest default for an unknown `@env` is deliberately ABSENT — the
     shell never fabricates a host.)
* A full-URL target (the third target field, `http(s)://…`) bypasses the host
  derivation entirely and is therefore never UNDETERMINED.
* **Loudness.** The verdict rides the ceremony log at WARN level (`_warn`)
  and the journal (event `satellite_rolled`) — grep
  `satellite rolled: UNDETERMINED` in the promote log.

**Placement — after `lock_release`, non-fatal.** The hand-back runs AFTER
`lock_release` (outside the pipeline lock) and is non-fatal by contract:
the function always returns 0, never exits, and the call site is
`satellite_handback_check || true` — the promote's exit codes (0 committed ·
1 rolled back · 78 refusal) are UNCHANGED by a FAILED verdict. The
default-ON re-ensure monitor owns the retry; this check is the operator's
LOUD signal. The placement is deliberate: the hand-back verifies a
COMMITTED promote (it must not hold the pipeline lock for its bounded wait
— concurrent promotes are already serialized by the commit itself) and it
probes the live deployment's bind host.

**Kill switches** (full table in the satellites-cutover runbook §9.4):
`ENSEMBLE_SATELLITES_ENSURE=0` (the manager's §2.7 switch — the hand-back
check skips with it), `ENSEMBLE_SATELLITES_REENSURE=0` (the monitor loop),
`ENSEMBLE_SATELLITES_HANDBACK_CHECK=0` (this check only — escape hatch,
never a steady state).

**Escalate when:** the audit tail shows `reensure:exhausted` (the monitor
burned its bounded retries — the satellite is down and automatic recovery
gave up), a `start-refused:*` / `ensure:exception` / `start-failed:unit-busy`
row is the newest terminal, or a `satellite rolled: FAILED` line persists
across two promotes. A `satellite rolled: UNDETERMINED host-unresolved` line
is a DIFFERENT signal: the check could not see the satellite at all — fix the
host resolution (§11.1) before reading anything into the satellite's health. The full reading — the audit tail per env, the monitor's
`reensure:attempt|recovered|exhausted` rows and the escalation ladder — lives
in `docs/runbooks/satellites-cutover.md` §9 (the authoritative operator
procedure for the satellite side).

