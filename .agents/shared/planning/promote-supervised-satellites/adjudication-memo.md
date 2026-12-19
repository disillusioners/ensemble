# ADJUDICATION MEMO — satellites carve-out vs promote-supervised-satellites design

**Date:** 2026-12-19 · **Scope:** adjudication only (no code changed by this lane).
**Inputs read (quoted below):** `origin/latest` (`49ce1a7f`) — `.agents/shared/planning/satellites/{plan.md, decisions.md, architecture-recommendation.md}` and `scripts/upgrade/lib.sh` / `scripts/stop-ensemble.sh`; plus this worktree's **uncommitted** state.
**Prior design under review:** `.agents/shared/planning/promote-supervised-satellites/architecture-recommendation.md` (mine).

---

## 0. OPERATIONAL HEADLINE — read this first

**An implementation of the SUPERSEDED design is already in flight in this worktree, uncommitted.**

`git status --porcelain` (worktree `/home/nea/ensemble-src-wt-promote-supervised-satellites`):

```
 M scripts/upgrade/lib.sh          (+1215 lines)
 M scripts/upgrade/promote.sh      (+51)
 M scripts/upgrade/restart.sh      (+31)
 M scripts/upgrade/rollback.sh     (+26)
 M daemon/tools/upgrade_journal.py (+344)
 M tests/test_supervision_twins.sh (+381)
?? tests/test_satellite_classification.sh
?? tests/packs/promote_satellite_hooks_test.sh
```

It implements **my** design, not the satellites plan — `scripts/upgrade/lib.sh:10938` carries my invariant verbatim: *"I1  `_supervision_owned_pids` is BYTE-UNCHANGED — satellite pids STAY"*; `:10926` opens a "SUPERVISED SATELLITE TIER"; `:7615`/`:7654` are my settled gate; `:10472`/`:10600` are my R-U1/R-U2 resolver. The two untracked test files are the exact filenames my §6.1 specified.

**`scripts/stop-ensemble.sh` is UNTOUCHED** — the stop-tier carve-out the satellites plan requires (`_classify`, `stop-ensemble.sh:483-530`) has not been started.

**Consequence: the two designs are mutually exclusive (§1), so this in-flight work must be halted or re-scoped before it lands.** It is not a partial overlap that can be reconciled by merging.

---

## 1. Same mechanism or divergent? — **STRUCTURALLY DIFFERENT, and intent-divergent**

| | satellites plan | prior design (mine) |
|---|---|---|
| Where | carve-out **inside the ownership entry filter** — `_supervision_owned_pids` (`lib.sh:10055`) + the Tier-1b comm tier `_classify` (`stop-ensemble.sh:483-530`) | a **disposition tier** in Check A's `*)` arm (`lib.sh:10999-11003`); ownership set byte-unchanged |
| Effect on the owned set | satellite pids **removed** — never owned | satellite pids **stay owned**; only their class changes |
| Effect on the promote | promote neither halts on **nor touches** the satellite | promote **stops it before the sweep and hands it back** (`satellite_stop_before_sweep` / `satellite_start_if_down` / `satellite_post_verify` / settled gate) |
| Governing intent | `decisions.md:18` **E2**: *"A SATELLITE IS AN INDEPENDENT PROCESS, NOT A SUBPROCESS — survives main stop/restart; not in the main's session/process group; no main signals."* | `phase-a-standalone-role.md:696`: *"the promote now OWNS the views unit's lifecycle at stop and start."* |

**These cannot both hold.** The plan's `plan.md:229` NC is explicit: *"the pid-scoped stop shapes / `restart.sh` stop tiers … must skip a satellite sitting in a satellite cgroup — without this the sanctioned house restart TERMs the satellite and NC2 fails."* NC2 (`architecture-recommendation.md:169`) demands *"SAME satellite pid + starttime before/after; audit `left-alone`; no `kill-pending`, no new unit."*

**Verdict: implementing the plan's wording satisfies the classification intent (a supervised satellite must not trip the stray halt) and DIRECTLY CONTRADICTS my lifecycle intent. The plan wins — my stop-before-sweep / start-if-down / post-verify / settled-gate legs must be withdrawn, not merged.** They would violate E2 and NC1/NC2.

**Where the plan is structurally better than my design:** removing satellite pids from the owned set **dissolves the resolver problem as a side effect** — `head -1` over an owned set that contains no satellite can only resolve the main unit. My R-U1/R-U2 two-phase resolver (`lib.sh:10453`, `:10577`, `promote.sh:1015`) becomes unnecessary. The plan's own text notes the hazard (`plan.md:196`: *"auto-mode unit resolution takes the LOWEST owned pid … ⇒ `SUPERVISION_UNIT` mis-resolves to the satellite unit"*) and then removes it at the source.

---

## 2. Terms the release-tooling fix MUST use (quoted from the plan)

| Term | Plan wording (verbatim) | Source |
|---|---|---|
| Carve-out kind | **"carve-out by cgroup leaf"** — *"never path-based"* | `plan.md:229`, `plan.md:181`, `decisions.md:114` |
| Leaf names | *"`ensemble-views.service` pre-cutover, `ensemble-satellite-*@*.service` after"* | `plan.md:229` |
| Single carve point | *"**Single carve point (G):** the Tier-1b comm tier (`_classify`, `scripts/stop-ensemble.sh:483-530`) and `_supervision_owned_pids` (`lib.sh:10055`; 11 call sites)"* | `plan.md:181` |
| Scope of the carve | *"the census/DUAL_FIGHT tiers **and** the pid-scoped stop shapes / `restart.sh` stop tiers (`scripts/stop-ensemble.sh:11-25,:35-42`) must skip a satellite sitting in a satellite cgroup"* | `plan.md:229` |
| `restart.sh` | *"`restart.sh` has no stop shape of its own (`:527`, `:582` — it delegates to `stop_via_stop_script`)"* | `decisions.md:114` |
| Negative control | **NC12** — *"with a live satellite, `supervision_preflight` for promote / rollback / `restart.sh` is `conforming`; satellite pid + starttime unchanged across `restart.sh`; pid-scoped stop shapes leave it untouched (no TERM on its pid)"* | `plan.md:229`, `architecture-recommendation.md:179` |
| ID for the carve-out | **C4** | `decisions.md:114`, `plan.md:229` |
| Vocabulary | **satellite-node** / **kingdom-node** (E4); role `public-surface`; satellite name `views`; unit `ensemble-satellite-views@<self-env>.service`; ExecStart mode `satellite-exec`; `armed_deployments: [live]`; `deployments:` map; audit table `satellite_audit_events` | `decisions.md:20,41,63,114,119` |

⚠️ **Call-site count discrepancy — reconcile before implementing.** The plan says `_supervision_owned_pids` has **11** call sites. In this tree I count **17** references in `scripts/upgrade/lib.sh` (definition at `:10055` on `origin/latest`; uses at `:7416, :7437, :7459, :10159, :11475, :11477, :11601, :12125, :12785, :12877` plus comment anchors) and **3** in `scripts/upgrade/adopt-unit.sh` (`:11`, `:128`, `:162`, the last being a real call). **Carving inside the function changes behaviour at every one of them** — the implementer must recount on the target tree and re-derive the blast radius, not trust either number.

---

## 3. Front-door test — the census's OWN entry filter

### 3.1 Which filter? — **argv string + cwd. NOT `/proc/<pid>/exe`.**

`scripts/upgrade/lib.sh:10055-10084` (`origin/latest`), quoted:

```sh
10061          pgrep -f "${esc}/launcher\.sh( |$)" 2>/dev/null
10062          pgrep -f "${esc}/ensemble-prod( |$)" 2>/dev/null
10063          pgrep -f "${esc}/current/ensemble-prod( |$)" 2>/dev/null
10064          ps -axo pid=,comm=,args= 2>/dev/null \
10065              | grep -E '[e]nsemble-prod|[l]auncher\.sh' \
10066              | awk '{
10067                  pid=$1; comm=$2; $1=""; $2=""; args=$0; sub(/^  */, "", args)
10068                  if (args ~ /(ensemble-prod)( |$)/ || comm ~ /ensemble-prod/ || \
10069                      args ~ /(^|\/)launcher\.sh( |$)/)
10070                      print pid}'
...
10077              if ! ps -o args= -p "$pid" 2>/dev/null | grep -Eq \
10078                  "(${esc}|${esc_phys})/(current/)?ensemble-prod( |$)|${esc}/launcher\.sh( |$)"; then
10079                  cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
10080                  [ "$cwd" = "$INSTALL_DIR" ] || [ "$cwd" = "$phys" ] || continue
10081              fi
10082              printf '%s\n' "$pid"
```

**No tier resolves `/proc/<pid>/exe`.** The only filters are `pgrep -f` / `ps -o args=` (argv text) and `lsof -d cwd` (working directory).

### 3.2 The admitting lines

- **Tier 1a admits at `:10061-10063` and is emitted at `:10082` with NO further check** — the per-pid filter at `:10077-10078` only *adds* a cwd requirement when the anchored-args grep **fails**; when it succeeds, the cwd branch at `:10079-10080` is never evaluated.
- **Tier 1b admits at `:10064-10070` on token/comm alone**, then requires cwd at `:10080`.

### 3.3 Defeat analysis

| Vector | Verdict | Deciding line |
|---|---|---|
| **(a) argv[0] spoofed to our install path** | **ADMITTED** — argv text matches, exe never resolved; emitted with no cwd/exe gate | `:10061-10063` (admit) → `:10077-10078` succeeds → `:10082` emits |
| **(b) symlink/hardlink placed inside our tree** | **ADMITTED** — argv shows the invoked path; nothing resolves the link target | same as (a) |
| **(c) foreign binary with cwd inside our install dir** | **ADMITTED** — token matches, anchored-args fails, cwd gate passes | `:10068-10070` → `:10077` fails → `:10080` passes → `:10082` |
| **(d) a foreign install's own daemon, running normally** (foreign argv, foreign cwd) | **EXCLUDED** — tier 1a path mismatch; tier 1b token matches but cwd gate rejects | `:10080` `|| continue` |

### 3.4 FINDING — **B** (hole is real ⇒ the anchor is a **completion**, not a divergence)

The census admits pids **without** any exe-path resolution, and the filter is defeatable by argv spoofing, a symlink/hardlink inside our tree, or a foreign binary with our cwd. So the plan's carve-out does **not** inherit an exe anchor from the census.

**But the scope correction matters, and I will not overstate it:**

- For the **plain** foreign-install case the front door named — *"a foreign install's unit that merely declares `PartOf=ensemble-main.service`"* — the entry filter at `:10080` **already excludes it**. **My `ExecStart`/`.wants` guards are NOT needed for that specific attack, and I should not claim they are.**
- The hole the entry filter leaves open is the **rogue unit under OUR install** (ExecStart = our `current/ensemble-prod`, argv anchored to our path → tier 1a admits at `:10063`, emitted at `:10082`), plus vectors (a)/(b)/(c).

### 3.5 Split-brain check — census vs pid-scoped stop tiers

`_list_candidates` (`scripts/stop-ensemble.sh:477-497`, `origin/latest`) is shape-identical to the census's tier block — same three anchored `pgrep -f` lines and the same `ps -axo pid=,comm=,args=` + bracketed-grep + awk token sweep — and, quoted, it contains **no cwd filter at all**:

```sh
_list_candidates() {
    # Tier 1a: anchored executable paths via pgrep -f (ERE, anchored token).
    pgrep -f "${ESC_DIR}/launcher\.sh( |$)" 2>/dev/null
    pgrep -f "${ESC_DIR}/ensemble-prod( |$)" 2>/dev/null
    pgrep -f "${ESC_DIR}/current/ensemble-prod( |$)" 2>/dev/null
    # Tier 1b: ps-based sweep for ensemble-shaped processes ...
    ps -axo pid=,comm=,args= 2>/dev/null | grep -E '[e]nsemble-prod|[l]auncher\.sh' \
        | awk '{... print pid}'
}
```

The cwd gate in `stop-ensemble.sh` lives in `_classify` (`:510`; documented at `:526` *"Tier 1b: ensemble-shaped + cwd is the install dir"*), whereas lib.sh **inlines** it in the emit loop (`:10079-10080`).

**Structural finding (not a defect, a constraint):** the same logical entry filter is realised in **two places with different shapes** — census emits after an inline cwd gate; the stop path emits candidates first and classifies later. **A carve-out applied to one and not the other is a split brain.** This is precisely why the plan names *two* carve points (`plan.md:181` "Single carve point (G)" = `_supervision_owned_pids` **and** `_classify`'s Tier-1b comm tier). **The plan is right about the two carve points; my design's single Check-A arm would have left `stop-ensemble.sh` untouched — which is exactly the gap visible in this worktree today (stop-ensemble.sh unmodified).**

**Residual (not verified by me):** I read `_list_candidates` in full and `_classify`'s documented contract, **not `_classify`'s body**. Whether every candidate emitted by `_list_candidates` passes through `_classify` before a signal must be confirmed by the implementer — if any path signals a raw candidate, the cwd gate is bypassed on the stop side only.

---

## 4. Verdict on the plan's carve-out — **correct mechanism, unsafe as worded, and carrying a false premise**

### 4.1 What is right (and where my prior design was wrong)

The carve-out-at-ownership mechanism is the correct expression of **E2** (satellite survives main stop/restart; no main signals) and of NC1/NC2. My ownership-preserving design plus lifecycle hooks is **wrong for that world** and must be withdrawn (§1). The plan also removes the resolver hazard at the source, which my R-U1/R-U2 did not.

### 4.2 What is unsafe as worded — **the carve-out is a forgeable NAME whitelist**

The plan's criterion is *"carve-out **by cgroup leaf** … `ensemble-views.service` pre-cutover, `ensemble-satellite-*@*.service` after — never path-based"* (`plan.md:229`). **Nothing in the wording requires a unit file on disk, a `PartOf=` declaration, an `ExecStart` anchor, or a `.wants` link.** Post-cutover that is unavoidable — `plan.md:99`: *"NO `PartOf=`/`BindsTo=`/`Requires=`/`Wants=` toward the main"* — so the `PartOf` predicate **cannot** be the criterion after cutover. The mechanism is therefore **name-shape only**, which is the exact anti-pattern my security lane and council identified (*"classifying by unit NAME only … lets any same-named cgroup bypass the stray halt"*; name shape is **decorative** without file/relationship backing).

**The concrete attack, and the plan itself documents the forge path.** `plan.md:91` (W2): *"`--unit=`/`-u` values are consumed as OPTION VALUES and never analysed against `LIVE_NAME_PATTERNS` … ⇒ an agent can mint a transient unit under the king's name."* Combined with the post-cutover glob:

1. An actor mints `ensemble-satellite-evil@live.service` via `systemd-run --unit=…` (guard gap per W2) running `<INSTALL_DIR>/current/ensemble-prod` — argv anchored to our path ⇒ **tier 1a admits it at `lib.sh:10063`, emitted at `:10082`** (§3.3 vector (a)/(b)).
2. The plan's carve-out matches the leaf name `ensemble-satellite-*@*.service` ⇒ the pid is **removed from the owned set**.
3. The promote therefore neither halts **nor stops it** — an unmanaged full-main daemon keeps serving the **old binary across the flip**. That is the split-brain the exit-78 guard exists to prevent.

**Required completion (not divergence):** anchor the carve-out on a **satellite-ROLE proof**, keeping the leaf-name shape as a necessary-but-insufficient gate. Candidates, in order of cost:

- **`/proc/<pid>/environ` contains `ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface`** — present in **both** phases (pre-cutover via the wrapper's unit-owned env, `plan.md:141`; post-cutover via `env_unit_owned`, `plan.md:137`/`:141`). Unreadable ⇒ **fail closed to stray**. NC11 (`plan.md:229`) already requires satellite uid == kingdom-node uid, so the environ is readable.
- **argv contains the `satellite-exec` subcommand** (`plan.md:127` `command: ["{release}/ensemble-prod", "satellite-exec"]`) — post-cutover only; note it **still matches tier 1a** (`…/current/ensemble-prod( |$)` = space-or-end). A forger who includes `satellite-exec` gets a public-surface standalone, **not** a second main — the forge becomes harmless by construction.

**My prior guards must be re-specified, not carried over:**

| Prior guard | Post-cutover status |
|---|---|
| **N2** `ExecStart` argv[0] under `realpath($INSTALL_DIR)/scripts/systemd/` | **UNSATISFIABLE** — the transient unit's ExecStart is `{release}/ensemble-prod satellite-exec`, not a wrapper under `scripts/systemd/`. Would refuse every real satellite. |
| **N3** `.wants`/`.requires` realpath match | **UNSATISFIABLE** — `plan.md:99`: no `Wants=`/`PartOf=` toward the main; transient units are not wants-linked. Would refuse every real satellite. |
| Base-file unit parsing / shipped-template pin | **UNSATISFIABLE** — transient units have no fragment on disk (and my search-dir list deliberately excluded `/run/systemd/transient`). Keep as **diagnostic only**, as the in-flight code already does (`lib.sh:11258` *"diagnostic only — never a gate"*). |

### 4.3 A factually false premise in the satellites docs — **must be corrected before implementation**

`decisions.md:184`: *"**Supervision census halt (C4):** PRE-EXISTING on this host (**unit mtime after the last promote**)"*; `decisions.md:114` and `plan.md:196`: *"unit mtime 2026-12-18T22:40Z vs last promote `r-20261218-222845` (commit 22:33:43Z)"*.

**No mtime-vs-last-promote comparison exists anywhere in `scripts/upgrade/*.sh`.** Verified on `origin/latest`: the only mtime uses are lock pruning (`lib.sh:4752-4815`), release eviction (`:12610-12769`), executor-lock staleness (`executor_family.sh:636-759`) and ISO journal timestamps (`lib.sh:493-507`). The halt is caused **solely** by the cgroup-leaf mismatch at `lib.sh:10996`. An implementer who believes the mtime framing may build a recency rule — which would (a) not fix anything, and (b) violate the relationship-based requirement. `architecture-recommendation.md:169`/NC12 inherits the same framing.

### 4.4 One more scoping trap

NC1/NC2 ("satellite pid + starttime unchanged after `systemctl stop/restart ensemble-main`") are **post-cutover-only**. Pre-cutover, `ensemble-views.service` carries `PartOf=ensemble-main.service` (`ensemble-views.service:14`), and `PartOf=` propagates **STOP unconditionally** (verified against systemd v255 docs; host is 255). While the old unit is active, the satellite **cannot** survive a main stop — which is why the plan sequences cutover **disable-first → promote → verify** (`plan.md:179`). The NC wording should say "post-cutover" or an implementer will chase an unachievable pre-cutover target.

---

## 5. Bottom line

1. **Mechanism: divergent, and the plan's is correct for its intent.** Carve-out at the ownership entry filter (both carve points) supersedes my disposition-tier + lifecycle design. My `satellite_stop_before_sweep` / `satellite_start_if_down` / `satellite_post_verify` / settled-gate / R-U1 / R-U2 work must be **withdrawn**, not merged.
2. **Halt the in-flight implementation** in this worktree (§0) — it implements the superseded design and leaves `stop-ensemble.sh` uncarved.
3. **The plan's wording is NOT sufficient as written.** It is a forgeable name whitelist with a forge path the plan itself documents (W2). Add a **role anchor** (`ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface` in `/proc/<pid>/environ`, fail-closed on unreadable; and/or the `satellite-exec` argv post-cutover). Keep the leaf-name shape as a necessary gate.
4. **Cut my N2/N3 guards** — not because the census already closes the hole (it does **not**; §3.4 Finding B), but because they are **unsatisfiable** in the post-cutover transient-unit world. Replace them with the role anchor.
5. **Correct the mtime premise** in `decisions.md:114`/`:184` and `plan.md:196` before implementation.
6. **Recount `_supervision_owned_pids` call sites** (plan says 11; this tree shows 17 references in `lib.sh` + 3 in `adopt-unit.sh`) and re-derive the carve blast radius.
7. **Unverified by me:** whether every `_list_candidates` candidate passes `_classify` before a signal (I read `_list_candidates` in full and `_classify`'s documented contract, not its body).

---

# AMENDMENTS (2026-12-19, post-scope-ruling) — these SUPERSEDE §3.4, §4.2 and §5.3

**Revision note.** Two amendments were issued after the memo above. §6 answers the narrowed guard question; §7 re-does the split-brain check at the **base** revision; §8 answers whether the fix applies to its own promote. **§4.2's conclusion ("required completion") is withdrawn** — see §6.4.

---

## §6 AMENDMENT 1 — the guard turns on ONE non-adversarial question

### 6.1 Scope ruling accepted

The argv/cwd-vs-`/proc/<pid>/exe` weakness is **pre-existing and out of scope**; the promote preflight is a safety check against accidentally-unsupervised processes, not a security boundary against a local actor who can already run processes as the daemon user. **I therefore do not rule "keep the guard" on adversarial grounds.** The only thing that can keep the anchor alive is an honest hole.

### 6.2 The test

> an **honest** process that passes BOTH census tiers, sits in a unit declaring `PartOf=ensemble-main.service`, and is **NOT ours**.

### 6.3 Evidence — both tiers bind every admitted pid to OUR install

**BASE** (`1ffdb75c2`; byte-identical to `origin/latest` for both files — verified in §7.1), `scripts/upgrade/lib.sh:10055-10084`:

```sh
10061          pgrep -f "${esc}/launcher\.sh( |$)" 2>/dev/null
10062          pgrep -f "${esc}/ensemble-prod( |$)" 2>/dev/null
10063          pgrep -f "${esc}/current/ensemble-prod( |$)" 2>/dev/null
...
10077              if ! ps -o args= -p "$pid" 2>/dev/null | grep -Eq \
10078                  "(${esc}|${esc_phys})/(current/)?ensemble-prod( |$)|${esc}/launcher\.sh( |$)"; then
10079                  cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
10080                  [ "$cwd" = "$INSTALL_DIR" ] || [ "$cwd" = "$phys" ] || continue
10081              fi
10082              printf '%s\n' "$pid"
```

The code states the intent itself at `:10074-10076`:

> *"Tier-1b candidates without an anchored path need the cwd ownership check (foreign installs / dev daemons / editors must never be probed). Anchored-path pids (tier 1a) pass."*

**Honest candidates, each excluded:**

| Honest candidate | Excluded by |
|---|---|
| A **foreign install's daemon** (its own argv path, its own cwd) | Tier 1a path mismatch (`:10061-10063`); tier 1b token matches but cwd gate rejects at `:10080` |
| A **dev / source-tree daemon** (`python -m daemon.main`, worktree cwd) | never reaches the awk print — no `ensemble-prod` / `launcher.sh` token at `:10068-10069` |
| `tail -f <DIR>/launcher.sh.log` | the `(^|\/)launcher\.sh( |$)` anchor at `:10069` requires space-or-end; the `.log` suffix defeats it (documented as a must-never-match at `stop-ensemble.sh:17-18`) |
| `vim launcher.sh` (bare relative) | same anchor at `:10069` — a space precedes the token, not `/` or start-of-string |

**One honest shape IS admitted:** `less /home/nea/agents-ensemble/launcher.sh` — it matches `(^|\/)launcher\.sh( |$)` at `:10069` **and** the anchored-args grep at `:10077-10078`, so it is emitted at `:10082` with no cwd check. But it is a pager on our file, and clause (ii) additionally requires it to be running **inside a unit that declares `PartOf=ensemble-main.service`** — which is not an honest configuration of the satellite unit. **The conjunction has no honest instance.**

### 6.4 FINDING A — the plan's cgroup-leaf wording is SUFFICIENT; the anchors are REDUNDANT ⇒ **CUT**

No honest process satisfies all three clauses. Both census tiers bind an admitted pid to our install — anchored argv under `$INSTALL_DIR`/`$phys`, or ensemble-shaped with cwd equal to `$INSTALL_DIR`/`$phys` — and a unit declaring `PartOf=ensemble-main.service` is by construction a unit of our install's own supervision graph.

**Therefore: cut the `ExecStart` argv[0] anchor (my N2) and the `.wants` realpath match (my N3).** The plan wins on structure. My §4.2 conclusion is withdrawn. (They were also unsatisfiable post-cutover — `plan.md:99` gives the transient unit no `PartOf=`/`Wants=` and no fragment on disk — so keeping them would have refused every real satellite.)

### 6.5 Residual, recorded but NOT a guard justification

A **second instance of our own install's daemon** placed under a satellite-named unit is *ours* — so it fails clause (iii) of the test — yet the leaf-name carve-out would exempt it from both the halt and the stop sweep. Under the stated ruling this does **not** keep the anchor alive, and the anchor would not be the right fix regardless. Recorded for the leader as a separate, out-of-scope observation.

---

## §7 AMENDMENT 2 — split-brain check, read at the BASE

### 7.1 Revisions (stated explicitly)

- **Base = `1ffdb75c2`.** `git diff --stat 1ffdb75c2 origin/latest -- scripts/upgrade/lib.sh scripts/stop-ensemble.sh` → **empty** ⇒ base and `origin/latest` are identical for both files, so every quote I took via `git show origin/latest:` in §3 and below is a **base read, not a working-tree read**.
- **The working tree has since moved.** `git log --oneline -3` now shows `5986311b6 feat(upgrade): supervised satellite tier — classify supervised satellite units, carry them across the release swap, resolver R-U1/R-U2, python twin, tests` and `d1d588216 docs(...)` on top of `1ffdb75c2`. **The developer has committed the superseded design.** Its commit subject — *"carry them across the release swap"* — is the ownership-preserving model the satellites plan forbids (E2 / NC1 / NC2).
- `scripts/stop-ensemble.sh`: `git diff --stat 1ffdb75c2 -- scripts/stop-ensemble.sh` → **empty** — untouched at base **and** now. **The plan's second carve point is unstarted.**

### 7.2 The stop-tier filter at base — `_classify`, `scripts/stop-ensemble.sh:510-546`

```sh
510  _classify() {
511      local pid="$1" args="" comm="" cwd=""
512      args="$(ps -o args= -p "$pid" 2>/dev/null)" || return 1
...
516      # Tier 1a: anchored executable path token in the command line.
517      if printf '%s\n' "$args" | grep -Eq "${ESC_DIR}/launcher\.sh( |$)"; then
518          echo "launcher-path"; return 0
519      fi
521      if printf '%s\n' "$args" | grep -Eq "(${ESC_DIR}|${ESC_PHYS})/(current/)?ensemble-prod( |$)"; then
522          echo "binary-path"; return 0
523      fi
526      # Tier 1b: ensemble-shaped + cwd is the install dir (logical OR physical ...)
532      if printf '%s\n' "$args" | grep -Eq '(ensemble-prod)( |$)' \
533          || printf '%s\n' "$comm" | grep -Eq 'ensemble-prod' \
534          || printf '%s\n' "$args" | grep -Eq '(^| )([^ ]*/)?launcher\.sh( |$)'; then
535          cwd="$(_cwd_of "$pid")"
536          if [ "$cwd" = "$INSTALL_DIR" ] || [ "$cwd" = "$PHYS_DIR" ]; then
...
542              return 0
543          fi
544      fi
545      return 1
546  }
```

Contract comment at `:505-507`: *"path under INSTALL_DIR, or it is ensemble-shaped AND its cwd IS the install dir. Everything else — foreign installs, dev daemons in the repo, editors, tails, Chrome — is NOT ours and is never signaled."*

### 7.3 Same entry filter? — **YES, no split brain at base**

| Tier | census (`lib.sh`, base) | stop sweep (`stop-ensemble.sh`, base) | Same? |
|---|---|---|---|
| 1a | anchored argv **alone** → emit (`:10061-10063` → `:10082`) | anchored argv **alone** → owned (`:517-524`) | **YES** |
| 1b | token + `cwd == $INSTALL_DIR \|\| $phys` (`:10064-10070`, `:10079-10080`) | token + `cwd == $INSTALL_DIR \|\| $PHYS_DIR` (`:532-536`) | **YES** |

**Verdict: no split brain at base.** Both sides apply the identical logical predicate — *anchored argv under our install, OR ensemble-shaped with cwd inside our install*.

**Structural consequence:** they are **two independent realisations** of that predicate (the census inlines the gate in its emit loop; the stop path discovers with `_list_candidates` — which has **no** gate — and gates in `_classify`). **A carve-out applied to only one creates a NEW split brain.** This is exactly why the plan names two carve points — `plan.md:181`: *"**Single carve point (G):** the Tier-1b comm tier (`_classify`, `scripts/stop-ensemble.sh:483-530`) and `_supervision_owned_pids` (`lib.sh:10055`; 11 call sites)"*. **The plan is right; my single Check-A arm would have left the stop side uncarved — which is precisely the state visible in this worktree today.**

**Residual (unverified):** I read `_list_candidates` in full, `_classify` in full, and the contract comment at `:505-507`. I did **not** read the main-flow call site that decides whether every `_list_candidates` candidate passes through `_classify` before a signal. If any path signals a raw candidate, the cwd gate is bypassed on the stop side only.

---

## §8 Does the fix apply to its own promote? — **NO**, and here is the ceremony step

### 8.1 Mechanism

- `daemon/tools/upgrade_tools.py:2314-2348` resolves `ENSEMBLE_UPGRADE_SCRIPTS_DIR` **first**; the live install's `.env:107` pins it to the scripts-pin worktree, so **the pin always wins**, bypassing the release-local bundle.
- `stage.sh:1186-1190` advances the pin at **STAGE** time to the staged release's `SOURCE_COMMIT`.

### 8.2 Answer

**The fix does not apply to its own promote.** A carve-out merged now is in effect only for ceremonies run **after** a stage of a release whose `SOURCE_COMMIT` contains it. Promoting an already-staged release (`.92`/`.93`) runs the pre-fix pin and halts at exit 78 exactly as today.

**It IS in effect for the promote of a release that was staged after the merge** — because staging advances the pin to that release's `SOURCE_COMMIT`.

### 8.3 Ceremony step (ordered)

1. Merge the carve-out (both carve points — §7.3).
2. Cut a release containing it, per the release-cut ordering: integration tip → **bump commit** → **annotated tag AT the bump** → push **explicit refspecs, never `--tags`** → stage detached at the tag.
3. **Stage it.** This is the step that makes the fix effective: `stage.sh:1186-1190` advances the pin.
4. Only then run the cutover: **disable-first → promote → verify** (`plan.md:179-182`).

This matches the plan's own precondition — `decisions.md:106`: *"**Pre:** the ensure release is staged (the C4 carve-out is in the pin via the stage-time scripts-pin self-advance)"*, and `decisions.md:112`: *"the C4 carve-out is merged to the scripts pin BEFORE the cutover promote."*

### 8.4 Window hazard

Between **merge** and **stage**, `promote.sh` / `restart.sh` / `rollback.sh` all run the **old** pin. A house `restart.sh` in that window TERMs the satellite and **NC2 fails**. **No promote, restart or rollback may run in that window** unless the satellite is already disabled.

The cutover's disable-first step (`plan.md:180`) stops the satellite before the promote, so the **cutover promote itself** would not halt even on old scripts — the runs-from gap is harmless *for that promote*, but **not** for the `restart.sh` path.

---

## §9 Amended bottom line

1. **Mechanism: divergent, and the plan's is correct for its intent.** Carve-out at the ownership entry filter, at **both** carve points (`_supervision_owned_pids` + `_classify` Tier-1b), supersedes my disposition-tier + lifecycle design.
2. **CUT my `ExecStart` argv[0] anchor and `.wants` realpath match** — Finding A (§6.4): no honest process passes both tiers, sits in a `PartOf=ensemble-main.service` unit, and is not ours. The census's entry filter already binds every admitted pid to our install. §4.2 withdrawn.
3. **HALT / re-scope the committed implementation.** `5986311b6` implements the superseded ownership-preserving model and leaves `stop-ensemble.sh` uncarved (§7.1).
4. **No split brain at base** (§7.3) — but the two realisations are independent, so the carve-out must land at both points or it creates one.
5. **The fix does not apply to its own promote** (§8.2); the ceremony step is **merge → cut → STAGE → cutover**, and no promote/restart/rollback may run between merge and stage (§8.4).
6. **Correct the mtime premise** in `decisions.md:114`/`:184` and `plan.md:196` — no mtime-vs-last-promote comparison exists in `scripts/upgrade/*.sh`.
7. **Recount `_supervision_owned_pids` call sites** (plan says 11; this tree shows 17 references in `lib.sh` + 3 in `adopt-unit.sh`).
8. **Unverified:** whether every `_list_candidates` candidate passes `_classify` before a signal (§7.3 residual).
