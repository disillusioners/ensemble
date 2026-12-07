---
version: 1.1.0
category: maintenance
auto_load: false
---

# Worktree Reclaim

Reclaim abandoned git worktrees and standalone clones WITHOUT losing a single commit or a single uncommitted edit. Every number in this skill is a measured value from a real run, labelled with its date — never a remembered one.

## Provenance — read this before you trust a number

This skill is extracted from three real cleanup commissions, plus the Emperor's binding rulings of 2026-12-01.

| Source | Reference | What it measured or ruled |
|---|---|---|
| house worktree reclaim | BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (branch tip, unmerged — the merge sha does not exist yet) + ARTIFACT-LEVEL: none — this run left NO durable artifact of its own; its numbers live only in this skill file (uncommitted working-tree content; re-derive with `sha256sum agents/giter/skills-template/worktree-reclaim.md` at commit time) + POINTER `.agents/shared/planning/disk-safety/` → `plan-overview.md` §3 “The durable-cite convention (verbatim)” (= `decisions.md` D9 — the directory records NO per-run entry for this run; it records no dispatch ids by design) | 76 registrations → 33 removed, 23,996 MiB, 0 branches touched |
| Code-area reclaim | BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (branch tip, unmerged — the merge sha does not exist yet) + ARTIFACT-LEVEL sha256 `1d93c5a087ebec73d9df6ce874796391cd18fd1579319782d259614946f4b6c7` (= the run’s evidence index `/home/nea/agents-ensemble/data/evidence/code-reclaim-20261201/README.txt` — the INSTALL evidence store, OUTSIDE the repo; it records “21 REMOVE / 55 KEEP” over 76 registered worktrees) + POINTER `.agents/shared/planning/disk-safety/` → `plan-overview.md` §3 “The durable-cite convention (verbatim)” (= `decisions.md` D9 — the directory records NO per-run entry for this run; it records no dispatch ids by design) | 89 entries / ~20G → 21 REMOVE / 55 KEEP over 76 registered worktrees, 0 standalone clones; the `git -C` cwd trap and the ignored-file/symlink-secret facts |
| emergency maintenance run (2026-12-01) | POK slug `wt-reclaim-01-worktree-membership-check` (leader-written, last verified 2026-12-01T07:08:23Z — the STABLE, resolvable cite for this run, and it travels with the repo) + BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (a COMMITTED branch tip, still UNMERGED — the merge sha does not exist yet) + POINTER `.agents/shared/planning/disk-safety/residuals.md` §R14 (the DISPATCH RECORD: the three corroborating surfaces, the unit finding, and the artifact reading) + ARTIFACT-LEVEL: none — NO reachable artifact carries this run’s totals, so they are UNVERIFIED (the 2026-11-18 artifact is a DIFFERENT run in a DIFFERENT unit: it counts /tmp TOP-LEVEL ENTRIES, not PATHS) | 11,251 PATHS / 49.88 GB du / df 13.53 GB → 81.88 GB free / inodes 7.48M → 4.98M — run 2026-12-01, unit as named, UNVERIFIED (no reachable artifact); what the record DOES carry for this run is a RATE series in TREES + GB at four timestamps — 17G/71 trees @05:10 · 20G/68 @05:11 · 21G/65 @05:12 · 25G/58 @05:14 — and the 2026-12-01 TOTALS are NOT in the record |
| board ruling — protected set | `wi-45796753` note 1115 (05:57:18Z) | Android system.img + AVD qcow2 are never reclaimable |
| board ruling — registration fence | `wi-45796753` note 1113 (05:54:58Z) | never remove a registered worktree; class rules are never sufficient alone; root cause + root-owned inventory |
| board ruling — dirty-worktree policy | `wi-45796753` note 1118 (4) (06:17:18Z) | the 14-day policy for dirty trees of unknown owner |
| board ruling — passwordless sudo | `wi-45796753` note 1118 (2) | an ACCEPTED capability, not an anomaly |
| archive precedent | `wi-45796753` note 1119 | the archive root and the archive format |

The full instruction texts of the three commissions live on TWO carriers — `job_queue_items.message` and `event.message_received` (`data->>'content'`, role=user) — and for all three the two carriers are BYTE-FOR-BYTE identical (lengths 3015 / 3360 / 3347, LF-only newlines).

**This skill was authored from VERBATIM EXCERPTS of those texts, not from the full texts.** The authoring lane's access path was fenced: its worktree `.env` is fenced to `ensemble_dev`, live QUEUE rows were deliberately not read, and the environment was never printed. That is a limitation of this skill, not of the commissions.

**Author as if the full text governs.** Where an excerpt here and the full commission text could differ, the full text wins — correct this skill, never the commission.

## Who runs this

A **leader/giter lane**. Never the maintenancer's weekly lane: by contract that lane reports worktree drift and never deletes a worktree (`lane-disk-sweep`, id `ccc2e378-56a4-4725-986f-2a895b651b38`).

**A known gap in that other lane, reported not fixed here.** The Emperor's ruling states: *"The maintenancer's weekly lane carries the same gap and must be fixed before its next run."* The gap is the registration fence below. That lane's contract belongs to another lane — this skill does not edit it. Until it is fixed there, this skill's fence is the only place the rule is written down in a reviewable form.

## Dispatch grammar — end the commission text with the token

The in-flight detector recognises the typed token ONLY as the FINAL NON-EMPTY LINE of the commission text, matching `^kind=[a-z][a-z-]*$` exactly — nothing before it, nothing after it on that line, and **NO LEADING WHITESPACE** (the parser does `lines[-1].rstrip()` and NO `lstrip`, so an indented token is a miss). When this lane is dispatched, end the commission text with this as the FINAL non-empty line:

```text
kind=worktree-reclaim
```

**The counter-examples, so the failure is recognisable:** a mid-string form (`COMMISSION — kind=worktree-reclaim — …`) and an INDENTED form (four leading spaces before `kind=worktree-reclaim`) both return `None` — an indented token is as invisible as a mid-string one. Either way the row is INVISIBLE to the detector FOREVER if it was created after `2026-12-01T05:52:43.970991Z`, because the legacy fallback is gated to rows created BEFORE that boundary ONLY. Trailing text after the token, the colon form (`kind: worktree-reclaim`), uppercase, underscores, or digits are all `None` too.

## House doctrine — the two lines that govern this skill

> if prose and code disagree, the code wins and the prose is the defect

> a destructive rule enforced only in prose is not a rule

The first says which side of a disagreement is wrong. The second says that a rule nothing enforces is not a rule at all — which is why `scripts/maintenance/disk_sweep_fence.sh` exists, and why "worktrees are report-only" is a refusal class in code rather than a briefing line.

## The headline rule

> A dirty tree is someone's work. Work whose owner is unknown or unclear, and whose SOURCE FILES have been silent for 14 days, may be reclaimed — but only archived-first (git diff patch + untracked non-ignored tarball + tip SHA + manifest into /home/nea/reclaim-archive/), never bare, and never on a class rule as the only warrant.

Two conditions, both load-bearing: **archiving is mandatory before such a removal**, and **a class rule alone never authorises it**. The registration fence (RULE 1) and the protected set (RULE 2) still gate everything.

## THE FOUR RULES THAT GATE EVERY REMOVAL

Everything below in this skill is subordinate to these four. If any of them says KEEP, the answer is KEEP.

### RULE 1 — THE REGISTRATION FENCE (a class rule is NEVER sufficient on its own)

Before removing ANY path:

1. Consult `git worktree list --porcelain` **across the house repos** — not just the repo you think the path belongs to.
2. **Skip any registered worktree regardless of class match.** A path that appears in that listing is never removable by a class rule, no matter how perfectly it matches a disposable-clone, base-extract, lane-scratch, or any other class.

**Canonical clause tokens (the house scheme; MIRRORS the fence's authoritative order, first match wins):** `(0) REFUSED_PROTECTED`, `(1) REFUSED_ENUMERATION_ERROR`, `(2) REFUSED_LINKED_WORKTREE`, `(3) REFUSED_REGISTERED_WORKTREE`, `(4) FENCE_OK`. Mapping for this skill: the `.git` that is a FILE is clause (2) REFUSED_LINKED_WORKTREE; the registered worktree and its descendants are clause (3) REFUSED_REGISTERED_WORKTREE; the protected set (RULE 2) is clause (0) REFUSED_PROTECTED; an enumeration failure is clause (1) REFUSED_ENUMERATION_ERROR; (4) FENCE_OK means the candidate cleared every clause above. Membership and protection are evaluated against BOTH forms of the candidate (as-written and resolved); refuse if EITHER matches.

> if the start-check says a path is a registered member and the fence says `FENCE_OK`, that is a DIVERGENCE => HARD STOP.
> Two implementations disagreeing is the signal; one implementation agreeing with itself is not evidence.

This is a binding check for whoever runs a destructive pass by hand: the fence's membership comes from `git worktree list --porcelain`; the start-check's is Python-derived. They are independent derivations of the same fact, so their agreement is evidence and their disagreement is a hard stop.

> **THE FENCE'S REFUSAL SET IS BOUNDED BY ITS DISCOVERY.** A worktree of a repo the fence never discovered cannot be matched against the registry. The guard that walks up for a `.git` DIRECTORY is discovery-independent and closes the "inside a repo working tree" case; but the registry-membership check is only as complete as the derived repo set. The completeness guarantee therefore comes from the operator's **independent enumeration** — the envelope's ground-truth leg — not from the fence. That is a disclosure, not a defect.

> **THE DEPTH IS PART OF THE CONTRACT.** The fence's default `--max-depth` is **4** — it was 3, and 3 was a false-clear configuration: on this host it derived 12 roots and missed 19 registered worktrees including 7 main checkouts. A nesting deeper than 4 requires an explicit `--max-depth`; the envelope pins `--max-depth 4` explicitly and never relies on the default. `/home/nea/Code` is a load-bearing root — never drop it.

Post-B1 (implemented this round, with receipt): "never removable" above now covers the registered root AND its descendants — equality or component-wise descendant — not exact match alone. The fence also refuses legitimate lane-scratch trees nested UNDER a registered worktree (base-extract clones, `-base` clones) — that is the SAFE direction and is now the IMPLEMENTED behaviour, a CHANGE in sweep behaviour. The accepted consequence stands: lane-scratch trees nested under a registered worktree are refused even when they are disposable.

**Why this rule exists — the measured cause, verbatim from the ruling:**

> CULPRIT: the MAINTAINER's phase-2 sweep — disk-phase2-actions.log:10 records `05:16:27Z B010 class=base-extract-clone n=1 deleted=1 bytes=405069824`, with /tmp/wt-base-c2 in disk-phase2-deleted.tsv:61 (same batch, same byte count) and its candidate row showing the fence set `zero-hit / no-ref / none` — i.e. NO git-worktree-registration membership check, so a REGISTERED, DIRTY worktree matched the disposable-clone class. Consequence: 3 uncommitted tester RESULTS edits unrecoverable (no commits lost; tip in feature/sonic-sonic-integration). The Code-area lane (30f1ca18) is EXONERATED with receipts: zero removals, scope /home/nea/Code only, first command 05:21:16Z (after the 05:18Z vanish).

**No worktree may ever be registered under `/tmp`.** `/tmp` scratch is one of the approved regenerable classes, so a `/tmp` cleaner can take a registered worktree — that is exactly how `/tmp/wt-base-c2` died. A `/tmp` path must be treated as regenerable by everyone, including you.

**Necessary but not sufficient.** `FENCE_OK` (the fence's verdict) is a verdict about the fence's gates only — protected, enumeration error, linked worktree, registered worktree — not an authorisation to delete. Passing the fence is necessary; it is never sufficient. A path that clears the fence still has to clear RULES 2-4 and the dirty-tree policy before any removal. Do not treat a clear fence as a deletion licence.

> **A GUARD IS NOT A GUARD UNTIL IT IS EXECUTED AGAINST THE SHAPE IT EXISTS TO STOP.** Reading a fence proves it compiles; only running it against a trailing slash, a strict descendant, and a registered root proves it fences.

### RULE 2 — THE PROTECTED SET (never reclaimable, by any lane)

> the Android system.img (4.31 GB decimal (4,306,501,632 B)) and the AVD qcow2 (2.08 GB decimal (2,082,471,936 B)) in the root-owned inventory are REQUIRED by the vkey project — they are PROTECTED, never reclaimable, by the disk sweep, the weekly maintenance lane, the worktree-reclaim lane or any future root-side cleanup. The disk-cleanup SKILL must carry this protected set explicitly (Phase 2 inputs are read from these board notes): Android SDK images and AVD qcow2 = vkey build environment = never reclaim.

Plus the archive root, ruled protected in the same round:

| Protected path | Size | Why |
|---|---|---|
| Android `system.img` | 4.31 GB decimal (4,306,501,632 B) | REQUIRED by the vkey project — the Android build environment |
| Android AVD `qcow2` | 2.08 GB decimal (2,082,471,936 B) | REQUIRED by the vkey project — the Android build environment |
| `/home/nea/reclaim-archive` | — | the archive root — reclaiming it would destroy the recoverability of every archived removal |

**No class rule, sweep class, threshold, or size heuristic may select these.** Not as a fallback, not as a "clearly regenerable" judgement, not under a changed threshold. They are excluded at the class level, **before** any matching. **The weekly sweep's protected set must include all three.**

### RULE 3 — THE DIRTY-WORKTREE 14-DAY POLICY

> DIRTY-WORKTREE POLICY (the Emperor's rule, to be INCLUDED IN THE SKILL verbatim): for a dirty worktree whose owner/purpose is UNKNOWN or UNCLEAR — REMOVE it if it has had 2 WEEKS (14 days) of no activity; activity is measured by the LAST-MODIFIED TIME OF SOURCE FILES in the tree. Implementation constraints (Ari's, each from a defect observed today): (a) source files = tracked + untracked NON-ignored files; exclude .git, venvs, node_modules, build outputs; (b) mtime via ABSOLUTE-path join — `git -C <t> ls-files -z --cached --others --exclude-standard | xargs -0 -I{} stat -c %Y "<t>/{}"` (the relative-path form returned 0 lines for 21/76 trees), cross-checked with `find <t> -newermt '<now - 14d>'` restricted to the same class; (c) EXCLUSIONS that override the policy: the canonical checkout, boundary trees, `-base` trees (POK reclaim-02), any tree named in a live commission or carrying a `wt.active.*`/`wt.claim.*` census row, any tree with live /proc cwd/exe handles, any worktree under a repo whose removal the Emperor has not authorized; (d) ARCHIVE BEFORE REMOVE — the tree is dirty, so `git worktree remove` needs --force; before that, save recoverability OUTSIDE the tree (git diff patch + tarball of untracked non-ignored files + tip SHA + manifest into a retention dir), so nothing unrecoverable is lost — the /tmp/wt-base-c2 lesson (3 uncommitted edits vanished); (e) never delete branches; (f) REPORT PER TREE before removing.

Applied in this order:

1. **Determine the owner/purpose.** KNOWN or UNCLEAR-as-ours ⇒ the headline rule: KEEP, report, never `--force`. UNKNOWN or UNCLEAR ⇒ this policy.
2. **Measure activity** — 14 days of no activity, by the last-modified time of source files, using constraint (b)'s absolute-path recipe and its `find` cross-check. A tree with ANY source file newer than 14 days is **kept**.
3. **Apply the (c) exclusions.** Any one of them overrides the policy and the tree is kept.
4. **ARCHIVE BEFORE REMOVE** — constraint (d). Save recoverability OUTSIDE the tree: a `git diff` patch, a tarball of the untracked non-ignored files, the tip SHA, and a manifest, into `/home/nea/reclaim-archive/<ts>-<label>/`.
5. **Then** `git worktree remove --force` is permitted for that tree — and for that tree only.
6. **Never delete branches** — constraint (e).
7. **REPORT PER TREE before removing** — constraint (f).

#### Live precedent for the policy

The 14-day policy was APPLIED AT 06:19Z by the house reclaim follow-up lane (instance `ba2c54de` (a LIVE-SESSION INSTANCE id, NOT a commit — `git cat-file -e ba2c54de` does not resolve it, and an instance id evaporates with its session)) to the 5 KEEP(dirty) trees — `revive-wedge`, `retention-evict`, `pok-family-strict`, `durability`, `ari-stop-int` — with **"under-14-day activity = kept"**. That is the current, correct handling of those five trees.

### RULE 4 — THE IGNORED-FILE AND SYMLINK-SECRET CHECK (before ANY removal)

Two measured facts from the Code-area lane (BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (branch tip, unmerged — the merge sha does not exist yet) + ARTIFACT-LEVEL sha256 `1d93c5a087ebec73d9df6ce874796391cd18fd1579319782d259614946f4b6c7` (= `/home/nea/agents-ensemble/data/evidence/code-reclaim-20261201/README.txt`, the INSTALL evidence store, OUTSIDE the repo) + POINTER `.agents/shared/planning/disk-safety/` (`plan-overview.md` §3; `decisions.md` D9)):

**(a) `git worktree remove` deletes IGNORED files SILENTLY.** The Code pass carries **35,568 ignored build-cache entries** (0 secrets, 0 config, 0 uncommitted work). Nothing warns you; the removal simply takes them with it. So before ANY removal you must:

- **COUNT** the ignored entries in the tree.
- **ASSERT** that the count contains **0 secrets, 0 config, and 0 uncommitted work**. A non-zero count in any of those three classes is a **KEEP**.
- Put **both the count and the assertion** into the Emperor-facing pre-removal notice.

**(b) Secret-class files in worktrees may be SYMLINKS to a target outside the tree** — here `/home/nea/opt/vkey-signing/keystore.properties`. **Only the link dies**, not the target. But you must not assume that. The skill therefore requires:

- A **sha256 of the TARGET** taken **before and after** the removal, as proof the target survived.
- The target directory (`/home/nea/opt/vkey-signing/`) treated as a **HARD BOUNDARY** — never touched, never counted as reclaimable, never entered by a removal.

## Classify BEFORE you choose a tool

Measure what actually holds the bytes before deciding which skill applies. The Code-area lane REFUTED the npm/python-package hypothesis at depth <= 4 — **0 `node_modules`, 0 `.venv`** — and found the mass was worktree/clone proliferation: 18 registered worktrees of Code/vkey as of 2026-12-01 (per `git -C /home/nea/Code/vkey worktree list --porcelain`), 287-475M each. Do not assume the npm hypothesis, or any hypothesis. Measure, then classify.

But classification never authorises a removal on its own — **RULES 1–4 gate every removal**, whatever the class.

## Phase 1 — census (measure, never assume)

Emit one TSV row per tree:

`path | HEAD | branch | HEAD committer date | size | liveness | status-lines | newest non-ignored mtime | ignored-entry count | owner/purpose KNOWN? | registered? | protected? | verdict | reason`

Plus, before anything is judged: `df` before (bytes AND inodes); local branch count and remote-tracking branch count before; the visible `wt.active.*` / `wt.claim.*` KV census; and the `git worktree list --porcelain` output **across the house repos**.

### Reconciled house-repo numbers (2026-12-01, labelled, MOVING SET)

Measured 2026-12-01, method = `find <root> -maxdepth 3 -name .git` filtered to `.git` DIRECTORIES (a `.git` FILE is a linked worktree, not a repo root) + `git -C <repo> worktree list --porcelain | grep -c '^worktree '`:

- **19 repos, 88 registrations total** — ensemble-src **41**, Code/vkey **18**, llm-supervisor-proxy **11**, data-center-scripts **2**, mcps_client **2**, plus ~14 singletons (1 each).
- **Registered worktrees under `/tmp` = 0 in EVERY repo at that time.** The class-intersection (a registered worktree inside a sweep class) is EMPTY NOW — but that is a snapshot of a MOVING set. A future run showing a non-zero value is the alarm. MEASURE IT AT RUN TIME, never from this number.
- **The 71→18 vkey delta is RESOLVED WITH RECEIPTS — it was 54 REAL removals, not a measurement artefact.** The 05:14Z census (72) PREDATES the Code-area reclaim's removal window **[07:02:45Z, 07:10:27Z]**; the 07:56Z probe (18) POSTDATES it; that lane removed 54 `vkey-wt-*` plus 3 `data-center-scripts` trees in that window (no `--force`, branches retained, all tips reachable). **72 − 54 = 18 exactly.** Board note 1113's "zero removals as of 06:25Z" was ACCURATE AT 06:25Z — before the window. The authoritative 2026-12-01 measurement of the surviving set is **18 registrations** for Code/vkey (`git -C /home/nea/Code/vkey worktree list --porcelain`: 17 `vkey-wt-*` dirs on disk + the main repo), labelled with its date and method. One nuance I can evidence and carry honestly: the vkey admin dir `/home/nea/Code/vkey/.git/worktrees/` had an entry removed at 2026-12-01 07:10Z (its mtime), so at least ONE registration was retired inside the 05:14Z→08:00Z window; the other 17 surviving registrations all date 2026-11-22 → 2026-11-29.
- **A count read twice is not a contradiction until you have the timeline and the operation between the readings.** Operationally: the census records the READ TIME and any OPERATION WINDOW between reads; a count compared across a removal window is not a contradiction; and when two counts disagree, the FIRST question is "what happened between the two reads", not "which number is wrong".
- **The census is a STALE SUPERSET** (215 of 261 named paths gone, measured 2026-12-01) and is **NOT a removal receipt** — it names trees that were already reclaimed. Registration membership is `git worktree list --porcelain` ONLY; the census's sole role is to add repos to consult.
- The repo set is DERIVED at run time and MUST span the house — it is not scoped to one repo. The earlier Phase-1 enumeration WAS scoped to ensemble-src alone, and so MISSED Code/vkey's and llm-supervisor-proxy's trees.

### The `git -C` cwd trap — a liveness scan must never race a `git -C`

**Measured:** `git -C <abs-path> ...` **parks the CHILD's cwd inside the target tree**. A PID was caught in the act. Two consequences, both mandatory:

1. A `/proc`-based liveness scan must **NEVER run alongside a `git -C` on the same tree**. The scan will see the scan's own `git` child sitting in the tree and report the tree as LIVE.
2. The scanner must **exclude ITSELF and its own children**, or **every tree looks live**.

Order the pass so liveness is measured without a concurrent `git -C` on the same tree, and filter your own PID and descendants out of the `/proc` scan by PID, not by path pattern.

### Census recipe defects that produce silent zeros

- **CWD-scoping defect.** `git -C <tree> ls-files | xargs stat` resolves the RELATIVE paths in the CALLER's cwd. It returned 0 lines for 21 of 76 trees. **Re-derive with ABSOLUTE paths** — constraint (b) of RULE 3 gives the exact recipe. A healthy tree yields 16k-17k files, never 0. A zero is a RECIPE BUG, not an empty tree.
- **The index-refresh trap.** A plain `git status` refreshes the index and updates mtimes, which fakes the COLD filter. Set `GIT_OPTIONAL_LOCKS=0` on EVERY git call in the census.
- **Never `cd` into a candidate.** Your own shell's cwd is a liveness hit you inflicted on yourself.

## Phase 2 — the four filters (ALL must pass, or KEEP)

### 1. LIVENESS — scanned FIRST, before any git or du touches the tree

No process may have its `cwd` or `exe` under the path. Scan `/proc/*/cwd` and `/proc/*/exe` readlink targets. `fd` and `maps` are a supplementary LIVE signal.

Order matters: liveness before git/du means your own transient children cannot self-trigger — and, per the `git -C` trap above, you must also exclude your own PID and children.

**`/proc` liveness beats commit-date.** The reference run's best catch: `records-capacity` — 812 MiB, 0 status lines, looked abandoned by every date-based heuristic, and had **19 gate processes running**. A tree is not abandoned because its newest commit is old.

**THE ROOT-OWNED WRITER BLIND SPOT.** 239 of 283 `/proc/*/cwd` links were UNREADABLE to the `nea` user (224 of them root-owned). A nea-space probe therefore CANNOT rule out a root-owned process parked in a tree. **This limit is unchanged, and it is the reason passwordless sudo is an accepted capability below.** A future run must ASK FOR ROOT (escalate) rather than assume a tree is free — and a missing root-owned consumer is a REPORT finding, never a licence to escalate privileges on your own.

### 2. CLEANLINESS

`git -C <tree> status --porcelain --untracked-files=all` must print 0 lines, **or** the tree is a RULE-3 candidate (owner UNKNOWN/UNCLEAR + 14 days of no activity + no exclusion). Any other dirty tree ⇒ KEEP.

### 3. COLD

Newest non-ignored mtime older than **48h**. Use `GIT_OPTIONAL_LOCKS=0` (see the index-refresh trap).

### 4. CENSUS

The path must not appear in a visible `wt.active.*` or `wt.claim.*` KV row. Widen the check to BOTH prefixes. If the census read returns `{}` for your own partition, liveness + the 48h filter are the only real protection for other lanes' trees — say so in the report rather than implying the census covered them.

### Named candidates are a CLASS, not a removal list

An authorized named candidate — the reference pair is `/home/nea/ensemble-src-wt-release-v0.32.0` and `/home/nea/ensemble-src-wt-stage-v0.32.0` — is a **named candidate class**, still subject to filters (1)–(3) **and to RULES 1–4**. If either is live or dirty, KEEP and report.

The pair is **TIME-GATED**. Measured per-tree sizes were 1538 MiB + 616 MiB (the commission's pre-measurement estimate was ~9 GB); both were warm at 8.9h when first adjudicated, so filter (3) kept them, and they stay until **2026-12-02T20:03Z**. Re-derive the sizes and the cold state on every run — the estimate and the measurement disagree, and only the measurement counts.

## Phase 3 — commit safety, by kind

Removing a tree deletes its local refs. This check is what prevents commit loss. **The two kinds have DIFFERENT proofs — do not substitute one for the other.**

**REGISTERED WORKTREE** — its tip must be reachable from a SURVIVING REF. A local branch counts as surviving: branches live in the shared `.git` and survive the removal, even though `git worktree remove` deletes the worktree's checkout and its administrative entry. `git worktree list` must stay consistent afterwards. Reference measurement: 15 tips merged into `latest`, 18 held by `branch`/`archive`/`unmerged-*` refs, **0 unreachable** ⇒ no commit could be lost by any removal.

**STANDALONE CLONE** — `git -C <clone> log --branches --not --remotes` must be EMPTY (no unpushed commit), or the clone is KEPT and reported with its unpushed commits. A clone removal is NOT a worktree removal: it deletes the working copy AND the local refs. Therefore:

- **TELL-BEFORE-REMOVE.** Report the clone list BEFORE removing them. Never remove a clone silently.
- If a clone holds **ANY** unpushed commit **or any untracked file**, keep it.
- Two further clone-only KEEP triggers: any `stash list` entry; ignored files that look like local config/data rather than build artifacts.

## Phase 4 — removal

1. **Re-run the FULL filter set on each tree IMMEDIATELY before removal** — exists / liveness / clean / cold / tip-reachability / unlocked / **registered? (RULE 1)** / **protected? (RULE 2)** / **owner-known? + archived? (RULE 3)** / **ignored-count + secret/config assertion + symlink-target sha256 (RULE 4)**. **Any failure or refusal = KEEP.** The gap between census and removal is exactly where a tree becomes live.
2. **REPORT PER TREE before removing** — RULE 3 constraint (f), and RULE 4's count + assertion + symlink-target sha256 in the same notice.
3. `git worktree remove <path>` — **WITHOUT `--force`**. `--force` is permitted only for a RULE-3 tree that has been ARCHIVED first.
4. **NEVER PRUNE.** `git worktree prune` is WITHDRAWN in reclaim lanes — POK `git-delete-lane-01-no-prune`. `git worktree remove` retires its own registration, so the prune is unnecessary. The measured consequence: the house lane's own tree count landed at **42 instead of 43** because a prune retired another lane's tree registration SILENTLY — `prune` is quiet unless `-v`. If a prune is ever genuinely needed, run `prune --dry-run -v` FIRST and **STOP if it names anything foreign.**
5. **One tree at a time.** Never a loop that removes on a stale verdict.

**Never:** `rm -rf`, `git clean`, `git worktree prune`, deleting a branch, touching the shared `.git`, `--force` on anything that is not an archived RULE-3 tree.
**A locked worktree ⇒ KEEP.** **A prunable entry ⇒ report only.**

**Dry run first.** Always. A dry run that matches the plan is the only thing that licenses the real pass.

## HOLD MARKER vs STALL — leave a heartbeat

A DELIBERATE BOUNDED HOLD is read as a STALL by the stale-running detector: a single long tool call produces no activity signal, and a correct sleep-until-a-tree's-48h-crossing was flagged as a 48-minute wedge.

**So a bounded hold MUST leave a hold marker.** Before starting the hold, write a marker file; clear it when the hold ends.

| Field | Value |
|---|---|
| path | a stable, absolute, per-lane path — NOT under `/tmp`, NOT under any sweep class |
| content | the tree path, the wake/deadline timestamp, and the refresh cadence |
| refresh cadence | re-write the marker at least every N minutes, so its mtime is a live signal |
| removal | delete the marker when the hold completes — a stale marker is itself a false signal |

**The duty:** leave the marker BEFORE the hold, refresh it DURING the hold, and clear it AFTER. A hold with no marker is indistinguishable from a wedge, and the detector will treat it as one.

## Hard boundaries — never touched, whatever the filters say

- the canonical checkout
- the scripts-pin tree (the live `ENSEMBLE_UPGRADE_SCRIPTS_DIR` — it runs promotes)
- the records-capacity worktree
- the v0.32.1 ragprobe recovery worktree
- the tool-usage-digest worktree (holds a local `latest`)
- `hbfix` (contaminated — report-only)
- the install dir, and `releases/`
- the shared `.git`
- **everything under `/tmp`** — see below
- **the protected set** — the Android `system.img` (4.31 GB decimal (4,306,501,632 B)), the AVD `qcow2` (2.08 GB decimal (2,082,471,936 B)), and `/home/nea/reclaim-archive` — RULE 2
- **`/home/nea/opt/vkey-signing/`** — the symlink-secret target directory, RULE 4(b)
- every `-base` tree whose lane is OPEN (see below)
- any tree a POK row names as lane-owned (e.g. the revive-wedge lane pointer)

### The `-base` rule (this skill's refinement — NOT a POK ruling)

POK `reclaim-02-bases-and-scripts-pin-are-owned` holds that any `-base` tree is LANE-OWNED ⇒ KEEP even when clean and merged. Six such trees were measured: `gate-base-ed8ab508c`, `tool-usage-digest-base`, `sched-supervisor-base`, `v3154-base`, `blr-base`, and `gate61-l3base` (which is `-base` in substance).

This skill refines it, and the refinement is deliberately confined to this skill until a curator rules on the POK row:

> A `-base` tree whose lane is **CLOSED** — no live process, no census row, tip merged into a surviving ref — **MAY be reclaimed**. An **OPEN** lane's `-base` tree stays untouchable.

Candidates for a closed-lane reclaim, ~1.9 GiB total: `v3154-base`, `blr-base`, `tool-usage-digest-base`. Do not treat that list as permission — re-derive closure per tree, per run. Note that RULE 3 constraint (c) also excludes `-base` trees outright — the refinement applies only to the CLEAN-tree path.

## Root-owned space — passwordless sudo is an ACCEPTED capability

> PASSWORDLESS SUDO for the daemon user: KEEP — 'our system need it to self manage'. Ruled; the standing security flag is CLOSED as an accepted, deliberate capability. (The maintenancer's allow-listed read-only practice stays the de-facto standard for what lanes use it for.)

> the daemon user holds PASSWORDLESS SUDO (used read-only and allow-listed here: du/find/stat/ls/lsof/journalctl --disk-usage).

So:

- Passwordless sudo for the daemon user is a **DELIBERATE, Emperor-accepted capability**.
- The standing security flag is **CLOSED**. Do **not** report passwordless sudo as an anomaly.
- Lanes may use it **READ-ONLY and ALLOW-LISTED**: `du`, `find`, `stat`, `ls`, `lsof`, `journalctl --disk-usage`.
- It is **never** a licence to write, and it is never a licence to widen your own privileges beyond that list.
- **Never touch the database.** Report-only, always, even when you are certain you know what is wrong with it.

**This is the honest fix for the nea-space blind spot.** A lane WITH root can see what a nea-space probe cannot — which is exactly what the `/proc` measurement demands. Use the allow-listed read-only set to answer the question the blind spot raises, instead of escalating blindly. The measured root-side class inventory is below.

## Reporting contract

Every run reports exactly this:

1. **removed** — `(path, size)` per tree.
2. **kept** — `(path, reason)` per tree.
3. `df` before and after (bytes and inodes).
4. confirmation that the `git branch --list` count is **unchanged** (no branch deleted), and that `git worktree list` is **consistent** afterwards.
5. **anything surprising** — e.g. a tree that looked abandoned but was live, or a dirty tree whose content looks like real work.
6. **per-tree pre-removal notice** — the Emperor-facing notice carrying: the archive path and tip SHA (RULE 3 (d)), the **ignored-entry count** and the **0 secrets / 0 config / 0 uncommitted work assertion** (RULE 4), and the **symlink-target sha256** before and after (RULE 4(b)).
7. **any hold** — `held until <ts>, marker at <path>`.

### The branch-preservation proof is a REFS DIFF, never an assertion

`git for-each-ref refs/heads refs/remotes` before vs after must be EMPTY. Reference run: 224 local / 889 remote-tracking, 1112 lines each side, diff empty.

### Attribution honesty (mandatory)

Separate your own measured reclaim from concurrent reclaim. In the reference run this pass measured **>= 23.4 GiB** of its own, while the observed step-A→C delta of **+48.2 GiB** also included concurrent `/tmp` frees by another lane. Claiming the whole step is a false claim.

Also state that **hardlinked venvs make per-tree `du` UNDERCOUNT the real freed space** — the per-tree sum is a lower bound on what `df` will show.

### Name the actor you actually observed

A run reports what it OBSERVED other actors doing — a tree that vanished mid-pass, a class freed by another lane — rather than silently reconciling its own numbers to the filesystem total. **Name the actor with receipts when you can.** The `/tmp/wt-base-c2` case shows why: the first reading was "a concurrent actor", and the receipts (`disk-phase2-actions.log:10`, `disk-phase2-deleted.tsv:61`, the candidate row's fence set `zero-hit / no-ref / none`) proved it was the **maintainer's own phase-2 sweep**, class `base-extract-clone`, with NO registration-membership check. The Code-area lane was exonerated with receipts. Never absorb another actor's bytes into your own claim, and never name an actor you cannot evidence.

### Observation, not a rule

The maintenance lane's own verification logged `livez`/`readyz` = **connection refused** at 05:31:51Z on 127.0.0.1:8000 during the sweep. A sweep may coincide with a daemon restart. Record it if you see it; do not build a rule on it.

### Sidecar patterns must match the ACTUAL basename

A pattern written as `wt-stage-*` matches nothing when the trees are named `ensemble-src-wt-stage-*`. Nine trees were unmatchable in the reference run. Derive the pattern from the census, never from memory.

## Feedback — record the lesson with the RIGHT id

The lesson from a run reaches the next run only if it is recorded as **feedback on this skill**. Call `skill_feedback` with the id **AS RENDERED IN YOUR INJECTED SKILL BLOCK** (the project-scoped clone uuid). A NAME or a BANK id is silently wrong: you get "No usage record found for skill ... Feedback cannot be applied." and the lesson is dropped.

    skill_feedback(skill_id="<uuid as rendered in the injected skill block>", applied=True, usefulness=1-10, note="<what happened this run>", improvement_note="<what the next run should change>")

The uuid exists only after this skill has been cloned into the project scope. The dispatching lane reads it from the injected block at dispatch time.

## The measured sweep receipt — the 2026-12-01 emergency run (as authored, totals UNVERIFIED) and the 2026-11-18 run (durable, unit: /tmp TOP-LEVEL ENTRIES)

**2026-12-01 emergency maintenance run — the receipt as authored (unit: PATHS). NO reachable artifact carries these figures, so they are UNVERIFIED and must not be quoted as measurements.** A digit-aware search of the install evidence store returns ZERO standalone occurrences of 11,251 / 49.88 / 13.53 / 81.88 / 7.48 / 4.98 / 26.56 / 5,733 — every textual hit for those strings is a NANOSECOND TIMESTAMP FRAGMENT inside a mtime (e.g. `2026-11-11+18:30:05.1125150740`), never a count.

**11,251 PATHS / 49.88 GB du / 54 bounded batches / 0 rm errors / 0 aborts / 0 sudo deletions.** (run 2026-12-01 · unit: PATHS · **UNVERIFIED** — no reachable artifact)

| Class | Paths (2026-12-01, unit PATHS, UNVERIFIED) | Size |
|---|---|---|
| base-extract clones | 60 | **26.56 GB** |
| shakedown-fleet | 5,733 | 10.13 GB |
| nestops-audit | 3,556 | 6.28 GB |
| mktemp | 186 | 4.83 GB |
| scheduler_test | 756 | |
| tmp-db | 531 | |
| ens-fake-home | 224 | |
| lane-scratch | 10 | |
| uv-lock | 192 | |
| `_MEI` | 2 | |
| node-compile-cache | 1 | |

- `df`: **13.53 GB → 81.88 GB free (95% → 67%)** (run 2026-12-01 · unit: GB · UNVERIFIED — no reachable artifact).
- inodes: **7.48M → 4.98M (25% → 17%)** (run 2026-12-01 · unit: inodes · UNVERIFIED — no reachable artifact).
- Set reconciliation: **deleted == approved (A−B = 0, B−A = 0)**.
- **Zero paths outside the three roots.** One adjudication exclusion.
- **The arithmetic is DISCLOSED, not smoothed:** du 49.88 GB, batch df deltas 53.42 GB, end-to-end df delta 67.67 GB (run 2026-12-01 · unit: GB · UNVERIFIED like every figure above), **residual = concurrent-lane churn between the 04:26 baseline and deletion start**.

**The `base-extract clones` class is the one that killed a registered dirty worktree** — that is why RULE 1 exists. It was also the biggest class by far (26.56 GB of 49.88 GB — run 2026-12-01, unit GB, UNVERIFIED), so a missing fence there does the most damage.

Residue classes, all KEEP_RECENT or newly minted (run 2026-12-01 · unit: RESIDUE ENTRIES · UNVERIFIED — no reachable artifact): `mktemp tmp.*` 46, `ensemble-hbk*` 64, `gate*`+`sched-*` 128, `shakedown-fleet-*` 92, `nestops-audit-*` 108, `pytest-of-nea/pytest-*` 8.

**What the record DOES carry for 2026-12-01 — a RATE series, not a total (unit: TREES + GB at four timestamps):** 17G/71 trees @05:10 · 20G/68 @05:11 · 21G/65 @05:12 · 25G/58 @05:14. **The 2026-12-01 TOTALS ARE NOT IN THE RECORD** — a rate series cannot become a total without the run’s duration, and no total was manufactured. The durable home of this series is the dispatch record `.agents/shared/planning/disk-safety/residuals.md` §R14, beside the POK row `wt-reclaim-01-worktree-membership-check` (the stable, resolvable cite) and BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (a committed branch tip, still unmerged).

**The 2026-11-18 run — a DURABLE receipt, and a DIFFERENT unit (TMP TOP-LEVEL ENTRIES, not PATHS).** Artifact: `/home/nea/agents-ensemble/data/evidence/giter-disk-round2-20261118T1430Z/` (the install evidence store, OUTSIDE the repo) — `README.md` sha256 `bc9e392c0ec11b7662a682db5b9ead4fc3bc940f3f41225b75d18ac77cb066ed`, `delete-log.txt` sha256 `f4382df519d105744dfd549d144b8146fbd0417f5717bf1e175174f4c92264ef`, `delete-list3.tsv` sha256 `f895c8049b928c397fc5a16848126f98244f5c83c213514c6d03e3b63364e47b`, `classified-all.tsv` sha256 `ed7f274fb4709819f029696c93076878a0854de5dbd740574b67952e4e912c73`, `tmp-toplevel.raw` sha256 `61405ed99d9ae3ddb54fc600f0d293011a590246f732bce454b430ceb3e05d29`. Its own words, verbatim: “deleted: 20197 /tmp top-level entries (fenced: 48h-idle + not-open + not-evidence-refed) + 3 ancient pytest roots” · “worktrees: 34 -> 21 (13 reclaimed; sidecars in wt-sidecars-20261118T1435Z)” · “df: 162G->102G used; inodes 6.24M->3.92M” · the window “giter disk-cleanup round 2 — 2026-11-18T14:27Z-14:55Z” · and from `delete-log.txt` the terminal line “DONE deleted=20197 failed=1 skipped=0”. So: **20,197 /tmp top-level ENTRIES deleted** (+3 ancient pytest roots) and **26,654 ENTRIES scanned** (derived by line count in `tmp-toplevel.raw` and `classified-all.tsv`, not quoted) — a DIFFERENT run and a DIFFERENT unit from the 2026-12-01 receipt above. A path count and a tree count are not the same measure: the two runs’ numbers cannot be compared or swapped.

## The root-owned inventory — MEASURED (2026-12-01)

| Root-side class | Measured size | Note |
|---|---|---|
| PG16 data dir | **19 GB TOTAL** | see the correction below — do NOT plan a reclaim on a stale figure |
| swapfile | 8 GB | |
| Android `system.img` | 4.31 GB decimal (4,306,501,632 B) | **PROTECTED** — vkey build environment, never reclaimable |
| journald archive | 3.9 GB | **no size caps configured** |
| coredumps | 2.9 GB | |
| AVD `qcow2` | 2.08 GB decimal (2,082,471,936 B) | **PROTECTED** — vkey build environment, never reclaimable |
| `/tmp/rectf` | 1.6 GB | Android RE scratch — see the archive precedent below (note 1119 records it as 1.8 GB) |
| `/var/crash` | 1.0 GB | |
| `/tmp/fw.dump` | 578 MB | 578,113,959 B — see the archive precedent below |
| `/root` | 214 MB | |

**The correction, verbatim:**

> the live PG16 DATA DIR measures 19 GB TOTAL; the 24.62 GB TOAST figure came from an older POK anatomy note — the bloat claim must be RE-DERIVED before anyone plans a reclaim on it.

An older POK row carries the stale 24.62 GB figure. **Do not propagate it.** Re-measure before planning any reclaim on the data dir.

## The 2026-11-30 burn — SOLVED, and it was not a root-owned writer

> ROOT CAUSE OF THE 2026-11-30 BURN: SOLVED — /tmp scratch churn, NOT a root-owned writer. No root-owned path carries an mtime/ctime in the 19:45-22:15Z window; the PG16 log shows no temp/checkpoint/WAL anomaly; journald's entire archive is 3.9 GB and cannot carry a 17 GB swing; 139 /tmp top-level entries were touched in-window and the swept classes ARE that churn. The 'unidentified writer' was scratch. The 17 GB reappearance was the sweep plus concurrent lanes.

**What changed:** the 17 GB swing is attributed. It was `/tmp` scratch churn, not a root-owned writer.

**What did NOT change — and must not be lost:** the nea-space blind spot is real and measured. **239 of 283 `/proc/*/cwd` links were UNREADABLE to the `nea` user (224 of them root-owned).** A root-owned process parked in a tree cannot be ruled out by a nea-space probe.

**Reframe it honestly:** the blind spot is no longer the explanation of the 2026-11-30 burn — it is a **standing risk for FUTURE burns**. That is why it stays in this policy, and why the fix is a capability (passwordless sudo, read-only and allow-listed) rather than a report.

## The archive retention dir — protected

`/home/nea/reclaim-archive/<ts>-<label>/`

The archive root is **nea-owned, outside `.cache` and outside `/tmp`, mode 700, with a README**. The 36 KB archive moved there at 06:26Z; `~/.cache/reclaim-archive` no longer exists.

**`/home/nea/reclaim-archive` is a PROTECTED path** — never reclaimable by the weekly sweep, by `/tmp` or `.cache` cleaners, or by any reclaim lane. **The weekly sweep's protected set must include it.** The root was moved out of `.cache` precisely because `.cache` is a REGENERABLE class (the sweep already adjudication-excluded `/home/nea/.cache/code-server`, 239 MB) — and it is named protected anyway as defence in depth. **An archive the sweep can delete is not an archive.**

### The archive format precedent (note 1119)

`/tmp/fw.dump` (578,113,959 B) and `/tmp/rectf` (1.8 GB Android RE scratch — `android/`, `framework.jar` 40 MB, `fwj/`, `p2.img` 64 MB, `p2head.img` 1 MB, `base_probe.cpp`, 3 run logs) were DELETED after a pre-check (both nea-owned, zero open handles, zero process cwds inside) and were **ARCHIVED FIRST** — 36 KB: `base_probe.cpp`, `clean-check.txt`, `full-run.txt`, `nonum.txt`, plus `MANIFEST.txt` listing and sha256 of the large regenerable files — into `/home/nea/.cache/reclaim-archive/20261201T0617Z-tmp-fw-rectf/`, the archive that has since MOVED to `/home/nea/reclaim-archive/20261201T0617Z-tmp-fw-rectf/` at 06:26Z.

### The canonical archive recipe

> HEAD + BRANCH + status + log + unstaged/staged/combined patches + untracked.tar.gz + a manifest with the restore recipe + SHA256SUMS verified BEFORE and AFTER the deletion, PLUS an `ignored-runtime/` copy of git-ignored artifacts (cmp-verified) — that last one closed a real gap, because ignored WAL sidecars are invisible to the measured universe and therefore were outside the archive.

This EXTENDS the RULE 3 (d) form — do not drop any element. Directory form: `/home/nea/reclaim-archive/<ts>-<tree>/` for a worktree archive; the general form is `<ts>-<label>/` when the archived thing is not a tree (the `fw.dump`/`rectf` instance used a label). **Permissions: directory 700, files 600.**

| Element | What it is |
|---|---|
| `HEAD` | the tip SHA |
| `BRANCH` | the branch name |
| `status` | `git status --porcelain --untracked-files=all` at archive time |
| `log` | `git log` at the tip |
| unstaged patch | `git diff` |
| staged patch | `git diff --cached` |
| combined patch | `git diff HEAD` |
| `untracked.tar.gz` | tarball of the untracked non-ignored files |
| `ignored-runtime/` | a copy of the git-IGNORED artifacts, **cmp-verified** against the source |
| `MANIFEST.txt` | the file listing PLUS **the restore recipe** (not just a list) |
| `SHA256SUMS` | verified BEFORE and AFTER the deletion |

**The `ignored-runtime/` copy closes a real gap:** ignored WAL sidecars are invisible to the measured universe and were therefore outside the earlier archive. **`SHA256SUMS` is verified BEFORE and AFTER the deletion** — the after-verification is what proves the archive survived the removal.

## Reference runs

**House (2026-12-01 — BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (branch tip, unmerged — the merge sha does not exist yet) + ARTIFACT-LEVEL: none — no durable artifact of this run (its numbers live only in this skill file; uncommitted) + POINTER `.agents/shared/planning/disk-safety/` (`plan-overview.md` §3; `decisions.md` D9)).** 76 registrations / 58,310 MiB → 33 abandoned worktrees removed, 23,996 MiB by `du`, **0 branches touched**, 43 kept with reasons, `df` 95% → 67% (81.9 GB free), independent post-state verification 10/10 PASS. Executor giter `02afe988`; independent verifier wanderer `72402551` — both are AGENT/INSTANCE ids, NOT commits (`git cat-file -e` resolves neither; they evaporate with their sessions).

**House follow-up (2026-12-01, 06:19Z, instance `ba2c54de` (a LIVE-SESSION INSTANCE id, NOT a commit — `git cat-file -e ba2c54de` does not resolve it, and an instance id evaporates with its session)).** Applied RULE 3 to the 5 KEEP(dirty) trees — `revive-wedge`, `retention-evict`, `pok-family-strict`, `durability`, `ari-stop-int` — all **kept on "under-14-day activity"**.

**Code area (BRANCH TIP `a21c6e2b00e2e72d661a4bf1648ef6fba26ad338` (branch tip, unmerged — the merge sha does not exist yet) + ARTIFACT-LEVEL sha256 `1d93c5a087ebec73d9df6ce874796391cd18fd1579319782d259614946f4b6c7` (= `/home/nea/agents-ensemble/data/evidence/code-reclaim-20261201/README.txt`, the INSTALL evidence store, OUTSIDE the repo) + POINTER `.agents/shared/planning/disk-safety/` (`plan-overview.md` §3; `decisions.md` D9), `/home/nea/Code` — the user's OWN project area, NOT ensemble source) — THE POSITIVE REFERENCE RUN, and the strongest one in this skill.** 89 entries, ~20G. In the window **[07:02:45Z, 07:10:27Z]** (the **07:02:45Z-07:10:27Z REMOVAL SET**, evidenced by the per-path audit log `50-phase2-removal-log.txt` plus a results TSV) this lane removed **54 `vkey-wt-*` trees plus 3 `data-center-scripts` trees — 57 removals** — and it did it RIGHT: every removal via `git worktree remove` **WITHOUT `--force`** (rc=0), path gone + registry entry gone + **branch retained**; a **per-path audit log** (`50-phase2-removal-log.txt`) plus a results TSV; an **INDEPENDENT Tester re-derivation** — registries vkey 18 / dcs 2 / mcps 2, admin dirs 17 / 1 / 1 with **NO ORPHANS**, **ALL 57 tips reachable** (`cat-file -t=commit` AND `for-each-ref --contains`, NOT a sample), all 53 attached branches still at their exact tips, branch-set diffs vs BEFORE empty (95 / 38 / 2), `fsck --connectivity-only` rc=0; plus an independent directory count at 07:16Z (**71 → 17**).

That is what a CORRECT reclaim looks like: no `--force`, branches retained, tip reachability proven for ALL tips rather than a sample, independent verification, no orphans. It is the positive counterweight to the sweep's class-rule failure in RULE 1, and it is the standard this skill is held to.

**05:32Z Phase-1 DRY-RUN CLASSIFICATION over 76 registered worktrees:** **21 REMOVE / 55 KEEP / 0 standalone clones** (a classification snapshot, NOT a removal count). Code/vkey now carries **18** registered worktrees (method `git -C /home/nea/Code/vkey worktree list --porcelain`, 2026-12-01); the pre-removal figure was **72** — **72 − 54 = 18 exactly**. Also present: 4 `data-center-scripts-wt-*`, 1 `mcps_client-wt-*`, the canonical repos, and 83 standalone `.git` dirs at depth 2.

**The 21/55 figure and the 57 figure are DIFFERENT MOMENTS and DIFFERENT POPULATIONS and are NOT COMPARABLE.** The 21/55 is the 05:32Z Phase-1 DRY-RUN CLASSIFICATION over 76 registered worktrees (a snapshot classification); the 57 is the 07:02:45Z-07:10:27Z REMOVAL SET (an executed removal window). The removal receipt (`50-phase2-removal-log.txt` + results TSV + independent Tester re-derivation) is the AUTHORITY. Do not reconcile the two by arithmetic; do not treat 21+55 vs 57 as a discrepancy to explain.

**This lane is SEPARATELY EXONERATED of the `/tmp/wt-base-c2` deletion** — a DIFFERENT claim about a DIFFERENT window: zero removals in that window, scope `/home/nea/Code` only, first command 05:21:16Z (after the 05:18Z vanish). Both facts belong here; neither contradicts the other. Guardrails baked in there: `GIT_OPTIONAL_LOCKS=0` on every git call; no `cd` into candidates; locked worktrees KEEP; prunable entries report-only; every canonical repo read-only for census `du`/porcelain baselines only.

## Never register a worktree under /tmp

`/tmp` scratch IS one of the approved regenerable classes, so a `/tmp` cleaner can legally take a registered worktree. Measured incident: `/tmp/wt-base-c2` was a REGISTERED worktree, `-base`-named and DIRTY (3 uncommitted tester RESULTS edits, **UNRECOVERABLE**; no commits lost) and it **VANISHED between 05:06Z and 05:18Z** to the **maintainer's own phase-2 sweep** (RULE 1's cause), not to an outside actor — anomaly `47c32a0b` (a NEST-REPORT ANOMALY id, NOT a commit — `git cat-file -e 47c32a0b` does not resolve it; anomaly rows live in the daemon’s own store). A `/tmp` tree must be treated as regenerable by everyone, including you — so **do not touch anything under `/tmp` from this skill**, and treat a `/tmp` path as suspect even when it is registered. The registration fence (RULE 1) is the primary rule; this exclusion is one instance of it.

## Detector invocation (moved from `resource-threshold-response`)

The in-flight detector is invoked through its fail-closed envelope wrapper (mode 100755, path `/home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh`, read 2026-12-01T14:30:20Z) — NOT the bare detector (mode 100644). The wrapper verifies the pinned git object — pinned commit `00fda63df21fe2df0a99791eebf921cb6635ab82` (cat-file -t == commit; cat-file -e path `scripts/maintenance/disk_inflight_detector.py`) — and the blob sha256 `5193e6dfc0484f7388b5f50d22b0a125cdb149b4b3b1fabe370702d01a4b9f32` of that path at that commit BEFORE executing, then pipes the script from the object into python. Interface: `$1` = repo root (REQUIRED, must be a git checkout that contains the pinned commit — the wrapper fails closed otherwise), `$2` = DB name (REQUIRED), `$@` = extra detector args (passed through). The wrapper itself passes `--allow-db "$DB_NAME"` to the detector; do NOT add a second `--allow-db` (it appends and widens the allow-list).

    /home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh /home/nea/ensemble-src <FENCE_DB_NAME> --path /home/nea --threshold 90 --relay-threshold 95

`--allow-db`/DB name is REQUIRED — the detector refuses any DB not explicitly allowed; never pass a live DB name. stdout is JSON only; read `measurement` FIRST, then `disk_pct`, `sustained_pct`, `in_flight`. Proceed ONLY when `measurement == "ok"` AND `error` is absent or empty AND `in_flight` is a REAL empty list (`[]` — not null, not absent). An absent `measurement` token, `measurement` = `degraded` or `capture`, any non-empty `error`, or a null `in_flight` is UNKNOWN-IN-FLIGHT: refuse to act and report it as unknown-in-flight — NEVER as "nothing in flight". Never branch on `in_flight` (or `action_needed`) alone — `not in_flight` is True for BOTH `[]` and `null`, and `action_needed=false` is pass-shaped on a degraded body. `sustained_pct` = min(previous, current) if the previous sample is < 2h old, else null.

Moved here from the ari skill to keep that auto-loaded skill inside its token budget. Old home: `agents/ari/skills-template/resource-threshold-response.md` (Measure section). New home: this section. Token delta (corrected accounting, M8): ari lost 58 o200k tokens of detector detail; giter gained ~70. Trim accounting (the baseline is this lane's own round-by-round measurements, NOT a git ancestor — the ari skill is new at this commit, so no pre-trim blob exists in git history and the delta cannot be checked against git): prose trim -9 o200k (measured: 1217 -> 1208); moved detail -58 o200k (measured: the `--allow-db` detail line cost 77 tokens; the pointer replacement costs 19 tokens; net -58); invocation line +44 o200k (measured cost of the real invocation line, not ~38). Sum of the three components: -23 o200k. The trim round itself ran 1199 -> 1179 = -20; the +3 difference between the component sum (-23) and the observed trim-round delta (-20) is the header rewording (`DETECTOR — PATH PENDING` -> `DETECTOR (Phase 1 merges ...)`) and the pointer text refinement in the same pass. Baseline 1199 o200k = this lane's round-1 measurement of the file as delivered (1199 o200k / 1192 cl100k / 4,617 B), recoverable as the git blob 5a17fb43d (measured 1199 o200k) but not a git ancestor of the branch merge-base, so the delta cannot be verified against git.

## Lessons this skill exists to carry

1. A dirty tree is someone's work — and work whose owner is unknown or unclear, and whose SOURCE FILES have been silent for 14 days, may be reclaimed — but only archived-first, never bare, and never on a class rule as the only warrant.
2. `/proc` liveness beats commit-date — and a `git -C` parks its child's cwd inside the tree, so the scanner must exclude itself and its own children.
3. The 48h cold rule, with `GIT_OPTIONAL_LOCKS=0`.
4. The root-owned writer blind spot — passwordless sudo read-only + allow-listed is the accepted way to look, and it is never an anomaly.
5. Never register a worktree under `/tmp` — and never remove a registered worktree on a class match.
6. `git worktree remove` deletes IGNORED files silently — count them, assert 0 secrets / 0 config / 0 uncommitted work, and put both in the pre-removal notice.
7. Secret-class files may be symlinks to a target outside the tree — sha256 the TARGET before and after, and treat its directory as a HARD BOUNDARY.
8. The census recipe's cwd-scoping defect — absolute paths or you get silent zeros.
9. Prove branch preservation with a refs diff, not an assertion.
10. Attribution honesty, the hardlinked-venv undercount, and the duty to name the actor you can evidence.
11. Sidecar patterns must match the actual basename.
12. Named candidates are a class, not a list; the two kinds have different commit-safety proofs; clones get tell-before-remove.
13. Classify before you choose a tool — the npm hypothesis was refuted by measurement. But classification never authorises a removal on its own.
14. The protected set is excluded at the class level, before any matching: Android system.img (4.31 GB decimal (4,306,501,632 B)), AVD qcow2 (2.08 GB decimal (2,082,471,936 B)), and the archive root `/home/nea/reclaim-archive`.
15. Archive before remove — into `/home/nea/reclaim-archive/`, which is itself protected. An archive the sweep can delete is not an archive.
16. Thresholds and sizes are MEASURED, never remembered — the disk moved 17 GB inside one day on 2026-11-30.
17. NEVER prune — POK `git-delete-lane-01-no-prune`; `prune` is silent unless `-v` and it retired a FOREIGN registration (42 instead of 43).
18. Leave a hold marker before a bounded hold — a hold with no marker reads as a wedge.
19. House gap (MINOR-12): no house test pins that ari/giter may carry auto-loaded skills. Noted, not fixed here — do not add a test in this commission.
