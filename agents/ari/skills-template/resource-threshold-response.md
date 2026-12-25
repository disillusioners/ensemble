---
version: 1.3.4
category: maintenance
auto_load: true
---

# Resource Threshold Response

Act or escalate; deletes nothing.

Standing order (2026-12-01): 90% disk cap -> run disk maintenance now; hourly checks; on a match trigger cleanup (parallel queue).

## Dispatch grammar

END the commission with the ONE token for the lane you dispatch, as the FINAL non-empty line - nothing after it, NO LEADING WHITESPACE (the parser does no lstrip):

```text
kind=disk-cleanup
```

```text
kind=worktree-reclaim
```

Mid-string or indented forms return `None` - invisible FOREVER post-boundary (legacy fallback pre-`2026-12-01T05:52:43.970991Z`; counter-example: `worktree-reclaim`).

## Measure

**DETECTOR (Phase 1 merges first, so the real path is correct at merge time):**

    /home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh /home/nea/ensemble-src <FENCE_DB_NAME> --path /home/nea --threshold 90 --relay-threshold 95

`--allow-db`/DB-name is REQUIRED for the DB form; the detector refuses any DB not allowed; never pass a live DB name. Wrapper accepts exactly: the DB form; the no-DB fallback (`$2` option-shaped); NOTHING with no `$2` — usage guard, rc 2, no stdout.

### Live-only-host fallback (DOCUMENTED)

Live-only host: exactly one DB (`ensemble_prod`) — the REQUIRED invocation above cannot run. Documented fallback: the same detector WITHOUT the DB argument —

    /home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh /home/nea/ensemble-src --path /home/nea --threshold 90 --relay-threshold 95

Measures NOTHING: the fence precedes connection and sampler — no dispatch ledger, no disk percentage or free bytes; a labelled DEGRADED REFUSAL, not a disk reading. A DEGRADED MEASUREMENT MUST BE LABELLED `measurement: degraded` (now IMPLEMENTED in the detector); degraded census fields are NULL. The bare predicate `not in_flight and not action_needed` is TRUE (`not None` is True): `measurement` is the load-bearing gate. stdout JSON only; degraded path exits NON-ZERO rc 2 — read the JSON AND honour the rc.

The degraded branch CANNOT prove in-flight (no ledger, no `token_coverage`) ⇒ degraded = UNKNOWN-in-flight, NOT nothing-in-flight ⇒ IT CAN ONLY SUPPRESS, NEVER AUTHORISE. A named DB is still required to authorise anything.

CONSUMER BRANCH RULE: `measurement == "ok"` authorises; anything else may only suppress.

### THE RECENCY GUARD MUST RESOLVE ITS SOURCE (leg B)

(a) Resolve the evidence root from the RUNNING install's own symlink target (readlink of `current`), never from a hardcoded/deployed path; BETTER, record the evidence path ON the job row at dispatch and have the guard read the ROW rather than guess a directory. A guard that cannot resolve its source has no evidence.

(b) A MISSING evidence root, or a newest evidence directory OLDER than the current incident window, resolves to UNKNOWN — and UNKNOWN MUST NOT SUPPRESS and MUST NOT READ AS "no lane". A guard must fail LOUD: "the newest evidence dir is 2 days old" is a FINDING, never a pass. A suppression leg whose source cannot resolve is WORSE than no leg at all, because it reports a clean negative. Unknown-in-flight is reported as unknown; only a positively observed, FRESH lane may suppress.

(c) The general property: the compound effect is the point — a fire that trusts EITHER leg concludes there is no cleanup in flight while a lane is live and writing.

### Liveness reads the PROCESS and the artifact write times

The detector's "stale" flag on a worker instance is a FROZEN-IDLE-COUNTER ARTIFACT, not a stall. A liveness check reads the PROCESS and the ARTIFACT WRITE TIMES, never the instance's idle counter. Do not treat a frozen idle counter as evidence of a stalled lane — nor as evidence of a live one.

### Legacy-row rule

Legacy rows keep the loose clause; post-adoption rows carry a typed token or the legacy stem. Boundary is EXACT: **2026-12-01T05:52:43.970991Z** (board note 1112), vs the job row's `created_at` (UTC). Rows within minutes are listed in a seam report; a boundary error misclassifies at most one visible row.

An unstamped post-boundary dispatch is EXCLUDED from cleanup in-flight but COUNTED in `token_coverage` — visible, not absent.

### Manifest counting — learn the VOCABULARY first

A manifest is counted with its VOCABULARY learned FIRST — read the header row BEFORE summing. Status lives in COLUMN 27; each path appears TWICE (once planned, once removed), so an unfiltered byte-sum DOUBLE-COUNTS. Read the header, select on the status column, count each path once.

## Measure in bytes

The ACTION is decided on FREE BYTES calibrated to the volume size. The percentage is retained ONLY as a coarse early warning; it never selects the action. Rule 1's trigger stands as written — the byte band is the ACTION SELECTOR, the percentage the early warning.

Bands for the current ~230 GiB volume: **< 2 GiB free = emergency; 2-12 GiB free = caution; > 12 GiB free = normal.** The bands are a FUNCTION of the total volume size, not absolute constants — when the volume size changes materially, RE-DERIVE them (emergency < ~0.9% of total, caution ~0.9-5.2%, normal > ~5.2%) and state in the report which bands were used.

`df` Use% is a CEILING — it rounds UP. The true ratio is `used/size` and can be a full point BELOW the ceiling; never quote the ceiling as the ratio.

EVERY report states BOTH: free bytes AND the true ratio (used/size), plus the band.

**CITE BYTES, NOT A READ LABEL.** A board index whose body said "last read 08:50Z" while the row's own `updated_at` was 08:22Z put a number from an EARLIER reading under a LATER timestamp. When quoting a measurement, cite the bytes and the row's own timestamp field — never a human-readable "last read" label in a board index body.

Worked counter-example (2026-12-04, 229.96 GiB volume): 10.219 GiB free read as `pcent 96`; true ratio 95.95%; free space ~9.99 GiB. At this size 90% = 23.0 GiB free and 95% = 11.5 GiB free, while the night's whole oscillation sat at 1.0-2.1 GiB free (99.0-99.6%) — the 90% branch fires hours before any danger, the 95% branch fires at a healthy volume, and "critical" and "catastrophic" are the same reading. A percentage branch cannot discriminate on a large volume.

## The decision rules

1. **TRIGGER at sustained >= 90%.** Act on `sustained_pct`, never on `disk_pct`.
2. **TWO-SAMPLE rule.** Never act on a single spike. `sustained_pct` null means wait for the next hourly sample.
3. **SCOPE-THEN-MATCH.** Scope the census ACROSS ALL PROJECTS FIRST — the census MUST NOT filter by `project_id` — then match by the TYPED `kind=` token. A project filter is a scoping convenience, NOT a safety property: it silently disables the safety check whenever the dispatching project and the checking project disagree about which project a lane belongs to, and it reads as "no lane in flight" while a live lane is running; the project-scoped census carried NO warning that its emptiness could be an artefact of WHERE a lane was dispatched from. Measured 2026-12-04 (the sixth gap of the critical disk event, independently reproduced by two separate operators and filed separately from the five already carried by v1.2.0): the census scoped to project `83da04de` + `agent IN (leader, maintenancer)` returned "6 rows, page complete, ZERO maintenancer rows" — which reads as "no disk lane in flight" — while the live cleanup lane was there the whole time (maintenancer, project `71931ae0`, mission `da6b32e1`, liveness=processing). Re-running the census with NO project filter (17 rows, complete) found it immediately, and it was then verified on FOUR independent surfaces: `job_get`, `job_tree` (3 children, including the independent adjudicator), `instance_list` (both workers processing, stale=false), and its evidence directory written 6 seconds before the read. Classify by the TYPED `kind=` token ACROSS ALL PROJECTS — the typed token is the AUTHORITATIVE discriminator; widening the project scope while relying on the agent clause would make the false-positive surface worse (any leader row in any project would read as in-flight), whereas the typed token is the discriminator the rule itself prefers. Retain `agent IN (leader, maintenancer)` ONLY as the legacy fallback, with its EXISTING expiry — never as the primary classifier. This gap outranks the other five: the census is the ONLY thing standing between a critical fire and a second writer on the same population — two lanes with per-path manifests racing on ONE population is the `wt-base-c2` hazard, and it has already cost more than one lane tonight; rule 6's one-lane-per-population bar only holds if the census can see lanes it did not itself dispatch.
   **AN AGENT CLAUSE IS A COARSE FALLBACK, NOT A CLASSIFICATION.** `maintenancer => disk` cannot tell a destructive sweep from a read-only readiness commission; a read-only lane counted as in-flight SILENCES THE ALARM. The typed token is authoritative; the agent clause is legacy with an EXPIRY. Evidence: 07:36Z job `5e748243` (read-only) typed `kind: "disk"`, which would have suppressed a legitimate dispatch.
   The census leg and the recency leg are TWO legs of ONE guard; EITHER one returning UNKNOWN requires the cross-project `job_get`/`job_list` verification, and neither may be read as a clean negative.
   **NO FIRE MAY TREAT ITS OWN CENSUS AS PROOF THAT NO LANE EXISTS - verify across projects on `job_get`/`job_list` before dispatching.** Carry this interim operational rule VERBATIM even after the fix lands — it is what actually prevented the double tonight, and the fixture must be what prevents it next time, not a human's memory.
   **Regression fixture:** a `kind=disk-cleanup` row in a FOREIGN project (project_id != this project) MUST be DETECTED by the census. Counter-case: the previous project-scoped census returned ZERO rows for exactly this case — which is the double-writer path.
   **Compound regression fixture:** a live `kind=disk-cleanup` lane in a FOREIGN project (project_id != this project) whose evidence directory sits in the SOURCE tree while `current` resolves elsewhere MUST be classified in-flight. The fixture MUST fail on both counter-cases: (leg A) the project-scoped census returns zero rows, and (leg B) the stale/deployed-tree recency guard resolves the newest deployed evidence dir and reads as "no lane". Neither leg may pass independently; the fixture protects the compound property by failing if EITHER leg regresses.
4. **RELAY only when sustained >= 95% AND nothing is in flight.** Both conjuncts. `relay_needed` is the input, not the decision — apply rule 3 first.
5. **CRITICAL + THE ELIGIBLE CLASS IS EXHAUSTED.** Between rule 4 and rule 6 this state had no defined behaviour; observed 2026-12-04, it produced a SILENT INTERVAL. Sub-cases:
   (a) **A lane IS in flight.** An exhausted class with a lane running must produce a REPORT, never silence. Report the state (free bytes + true ratio + the exhausted class + the in-flight lane id + the still-locked mass and its owner) to the owner and escalate for an owner ruling. DO NOT relay silently: a relay that dispatches with NO cleanup running contradicts the "cleanup always runs" premise — the report is owed; a silent dispatch is not.
   (b) **NO lane.** The honest verdict is "mitigated, not complete", plus the NAMED still-locked mass and its owner. Do NOT dispatch a second lane; do NOT reach for a locked/protected class to inflate reclaimed bytes. Terminal report format: verdict line; free bytes + true ratio; eligible class name + bytes reclaimed; remaining gap in bytes; the named locked classes with sizes and owners; what a human must decide.
   (c) **NO reachable mass at all — the STOP CONDITION.** When the eligible class is dust-sized relative to the remaining gap, the lane STOPS and reports (b)-style instead of grinding for dust. Measured 2026-12-04: a wave whose entire eligible class was 46 paths / 66.8 MiB while excluded buckets held ~91% of an independently measured 42.2 GiB stale class.
6. **AT MOST ONE reclaim lane per 24h, anchored at DISPATCH time.** The 24h window starts when the lane is DISPATCHED, not when it completes. A second lane on the SAME POPULATION is barred OUTRIGHT regardless of the window — two per-path manifests racing is its own hazard; a second lane is admissible only against a genuinely different population. A second trigger is a reported no-op.
7. **ONE RELAY PER 6h.** Repeats train the human to ignore it.
8. **ONE deep clean per run.** Measure the classes, rank by size, reclaim the biggest SAFE ones to a target, record what you learned.

Numbering is FINAL: 1 trigger, 2 two-sample, 3 scope-then-match, 4 relay, 5 exhausted-class branch, 6 reclaim budget, 7 relay budget, 8 deep clean.

## PROTECTED PATHS — never reclaimable

| Path | Size | Why |
|---|---|---|
| Android `system.img` | 4.31 GB decimal (4,306,501,632 B) | vkey build environment — PROTECTED |
| Android AVD `qcow2` | 2.08 GB decimal (2,082,471,936 B) | vkey build environment — PROTECTED |
| `/home/nea/reclaim-archive` | — | the archive root — PROTECTED |

No class rule or threshold may select these — excluded at class level, BEFORE matching. **The weekly sweep protected set must include all three.**

## Fences

- **Registration fence.** INTENT: do not orphan a surviving repo's registry. The test is PER-CANDIDATE, computed from the RAW registration store (`git worktree list --porcelain` ACROSS THE HOUSE REPOS) — NOT a cached member set, NOT a name pattern. For each candidate, look up every registration whose repo path or gitdir path could relate to it; classify each registration as EXTERNAL (the repo path or the gitdir path lies OUTSIDE the candidate's own root) or SELF-CONTAINED (BOTH the repo path AND the gitdir path lie INSIDE that same root). A candidate with ANY EXTERNAL registration is BLOCKED. A candidate whose registrations are entirely SELF-CONTAINED is NOT blocked by this fence — it orphans nothing outside itself, so the fence's intent is satisfied. A candidate that is ITSELF a registered member of a repo whose gitdir lies OUTSIDE it is still BLOCKED — that is the case this fence exists for. Refresh the member set PER REMOVAL (re-read the raw store before each removal) so a registration created mid-lane cannot be missed. A class rule is NEVER sufficient alone. No worktree may be registered under `/tmp`. Evidence (2026-12-04): 571 of 571 registrations inside the affected roots had BOTH repo path AND gitdir path inside the same root, 0 external; 0 of 147 house repos registered under the affected prefix; the base-tree hazard class had 0 registry hits — the literal skip-any-registered rule blocked ~15.5 GiB.
- **Same-filesystem move is NOT a reclaim.** A same-filesystem move frees ZERO bytes on this single-filesystem volume, so an admissible artifact (per-class ruling + registration fence + 48h recency floor) is DELETED; anything not obviously garbage, or any class whose own ruling says archive, is LEFT IN PLACE and REPORTED - never moved.

## Passwordless sudo

> PASSWORDLESS SUDO for the daemon user: KEEP — 'our system need it to self manage'. The standing security flag is CLOSED.

Use it READ-ONLY and ALLOW-LISTED (`du`, `find`, `stat`, `ls`, `lsof`, `journalctl --disk-usage`); never flag it as an anomaly, never write with it, never touch the DB.

## Feedback — the RIGHT id only

The `skill_feedback` id must be the one AS RENDERED IN YOUR INJECTED SKILL BLOCK (the project-scoped clone uuid); a NAME/BANK id is silently wrong — the lesson is dropped. That tool rides the dynamic-skill category: this agent's `tools.allow` must carry it for the call to exist.

## Instrument traps

Both cost a round trip:

- `get_mission('<short-id>')` returns `mission_not_found` — it requires the FULL 36-char UUID; `job_get` carried the truth. Look a mission up by its full uuid; when only a short id is at hand, `job_get` is the instrument that answers.
- A driver is found by its EVIDENCE PATH, not by a remembered script name — searching by remembered names finds nothing.

## Pointers

- `worktree-reclaim` — deletion authority (fence, protected set, 14-day policy, `git -C` trap, symlinks).
- `lane-disk-sweep` — deletes scratch; the fence is the authority.

## Ranked reclaim classes (NEW in v1.3.0)

The skill is a threshold-crossing DECISION POLICY with fences, NOT a disk-management system. The fence scope is REGISTRY-INTEGRITY ONLY and /tmp is REFUSED_ENUMERATION_ERROR BY CONSTRUCTION. Classes 1 and 9 live in /tmp — designed AGAINST that reality; do not assume /tmp enumeration is permitted: the registration fence is the sole authority for /tmp and it refuses by construction. State this explicitly.

The Emperor has RULED on four reclaim classes (ruling 2026-12-05) and those rulings are STANDING POLICY: a class that is authorized does NOT wait for a per-event human ruling, and a class that is NOT ruled on says so.

BUDGETS COME FROM THE GROWTH RATE, NOT FROM ONE-TIME YIELD — a budget sized on a single pass's yield is re-broken by the next pass; each class's growth rate is named below and the budget is derived from it.

THE CLASS ORDER IS THE EXECUTABILITY ORDER: `executable-now` FIRST, then `needs-one-time-step`, then `not-executable` — an unauthorized class NEVER outranks an authorized one. The three values are a CLOSED VOCABULARY the machine carries on the same class keys and ranks in the same order (scripts/maintenance/disk_class_budget.py): `executable-now` = reclaimable NOW under its own guard; `needs-one-time-step` = reclaimable only after the ONE-TIME STEP named in its Unblock ruling cell — until then the budget is NOT enforced; `not-executable` = no reclaim path today.

### Class 1 — /tmp/shakedown-fleet-* (and the whole mkdtemp-without-teardown pattern) — executable-now

- Guard: 48h recency floor — OVERRIDDEN for this class (Emperor ruling 2026-12-05).
- Unblock ruling: none — authorized.
- Budget: 1073741824 B (1 GiB).
- Growth rate: ~0.4 GiB/h — a leak, not a residue: the 48h recency floor outruns the leak, so the floor never clears it.
- /tmp reality: this class is NOT enumerated by any class rule; it surfaces only via the registration fence's guard over the inclusive registry.

### Class 2 — superseded release-stage trees — executable-now

- Guard: the D4 protect class (ABSOLUTE) + unpushed commits (verify per tree: clean/dirty, pushed/unpushed, held/unheld).
- Unblock ruling: none — the class is RELEASED FROM G3 (Emperor ruling 2026-12-05).
- Budget: 2688968489 B.
- Growth rate: ~1.07 GiB PER PROMOTE — the class regrows on every promote (one tree added while the previous release's tree was superseded), so a one-time reclaim is undone in ~13 promotes. The class must be SELF-RETIRING BY RULE (Option B, remove-at-stage-success), not per-event. (The per-promote COST of a cut tree is ~1.16 GiB — the event input below — while the class's MEASURED growth is ~1.07 GiB per promote; the budget is sized on the growth.)
- THE TWO EXCEPTIONS ARE THE WHOLE RISK: (a) the D4 protect class is ABSOLUTE — a tree whose commits exist NOWHERE ELSE is NEVER reclaimable until its owning lane pushes or the Emperor rules; (b) a tree with unpushed commits is NOT garbage. Per-tree verification covers clean/dirty, pushed/unpushed, held/unheld.

### Class 3 — /tmp first-level dirs untouched 3 days — executable-now

- Guard: 3-day age guard (descendant-inclusive) + ordered fences: dot / systemd-private / systemd-tmpfiles / snap-private-tmp / snap. / hsperfdata / registered-worktree / registered-worktree-ancestor / in-use / .git-marker / symlink / not-a-directory / mount-point / nested-git / secret-bearing / held-by-name.
- Unblock ruling: none — authorized (Emperor ruling 2026-12-10); SCOPED OVERRIDE: /tmp only.
- Budget: 0 — the AGE GUARD is the bound: no standing byte allowance is invented; the rule selects every first-level dir untouched > 3 days that clears the ordered fences.
- Growth rate: bounded by 3 days of accumulation once wired — the age guard caps what can ever be selected, so the class cannot grow unbounded between crossings.
- /tmp reality: this class IS an enumeration of first-level /tmp directories, by an Empire-scoped override (Emperor ruling 2026-12-10: "any first level sub dir in tmp not touched in 3days, just remove it") — it is the ONE place /tmp enumeration is permitted, and only at first level. .git-marked dirs are open-source repos under investigation (QnA / external-experience mining), NOT scratch, so the .git-marker and nested-git fences hold them. byte_budget=0 does NOT mean measure-only: unlike the `.ephemeral/` sibling, the age guard is the bound and the selective rule is the ordered fence set.

### Class 4 — journald, /var/log/journal — needs-one-time-step

- Guard: none — outside every fence class.
- Unblock ruling: standing authorization granted (Emperor ruling 2026-12-05) — BUT authorization is NOT execution: the ONE-TIME STEP is to set SystemMaxUse=1G in /etc/systemd/journald.conf and restart systemd-journald; until then the 1 GiB budget is NOT enforced (SystemMaxUse/MaxRetentionSec are commented out).
- Budget: 1073741824 B (1 GiB).
- Growth rate: ~2.7 GiB recurring — the class is regenerated by the running system's own logging, so it regrows between passes and the budget must be sized against the recurring rate.

### Class 5 — user caches (~/.cache 2.55 GiB + ~/.npm 1.20 GiB + /var/cache 0.54 GiB) — needs-one-time-step

- Guard: never fenced — the fence decides (Emperor ruling 2026-12-05).
- Unblock ruling: none — the ONE-TIME STEP is to run the fence over them; the fence's verdict sets the budget (no bytes authorized until it rules).
- Budget: 0.
- Growth rate: not measured — the budget is UNKNOWN until the fence's verdict supplies it, so the enforced value is 0 (nothing authorized) rather than a guess.

### Class 6 — orphaned run-dir scratch — not-executable

- Guard: none (no such class exists).
- Unblock ruling: Emperor + lane owner.
- Budget: 0.
- Growth rate: NOT RULED ON — the class is a residue of a completed run, reclaimed by the owner's own completion (see the janitor semantics below), not by a growth-rate budget.

### Class 7 — .pytest-scratch residue in live trees — not-executable

- Guard: live-commission + evidence protect.
- Unblock ruling: lane owner.
- Budget: 536870912 B (512 MiB).
- Growth rate: per-run residue, not a continuous rate — the budget bounds the residue a live commission may accumulate.

### Class 8 — ~/.local/share — not-executable

- Guard: may hold state — a more careful class, deliberately NOT folded into user-caches.
- Unblock ruling: ruling — treat as state until proven otherwise.
- Budget: 0.
- Growth rate: state, not residue — the growth rate is not what makes it reclaimable; its content does.

### Class 9 — the `.ephemeral/` class name — not-executable

- Guard: reserved — the class name is held for the .ephemeral/ commission; no budget and no janitor rule are invented here.
- Unblock ruling: owned by the .ephemeral/ commission (5f863964).
- Budget: 0.
- Growth rate: undefined — the reservation carries no rate until its owning commission rules.

### Class 10 — 36 /tmp test clones — not-executable

- Guard: registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits.
- Unblock ruling: owning lanes.
- Budget: 2147483648 B (2 GiB).
- Growth rate: one-off per clone (~0.64 GiB each, derived from 24,588,687,769 B over 36 clones) — a burst, not a drip, so the budget is a burst allowance.
- /tmp reality: class 9 is governed by the registration fence and the secret-scan refusal, not by any enumeration.

### Class 11 — leak detection — not-executable

- Guard: n/a (unmeasured).
- Unblock ruling: TBD.
- Budget: 0.
- Growth rate: unknown — the class is the MEASUREMENT of a rate, so its budget is undefined until a rate is observed.

## The missing classes (NEW in v1.3.0)

(a) journald / system-log
(b) orphaned-run-dir scratch
(c) user caches
(d) a per-class BUDGET so a class cannot grow unbounded between threshold crossings
(e) a stage-tree retire path
(f) leak detection

Each of these now HAS a class row in the table below — the list is kept as the record of what was missing when v1.3.0 was drafted.

## Velocity trigger (NEW in v1.3.0)

Tonight the disk went 71.15 GiB free -> 52.57 GiB free in 34 minutes (peak 13.9 GiB/h) and the driver ENDED before 90% was reached, so the level trigger NEVER fired. A level trigger is structurally blind to a burst that starts and finishes between samples.

The VELOCITY trigger is the machine implemented in `scripts/maintenance/disk_velocity.py` (contract version `disk-velocity/v1`), wired by `scripts/maintenance/disk_inflight_detector.py`. The constants below are the CODE's constants, stated here so an operator reads the policy that actually runs; a drift tripwire in `tests/unit/test_resource_threshold_response_revision.py` reads the module by path and pins these values, so the policy and the machine cannot drift apart.

### The constants (verbatim from the code)

```text
VELOCITY_WINDOW_S = 21600
VELOCITY_MIN_SAMPLES = 4
VELOCITY_MIN_SUSTAINED_INTERVALS = 2
VELOCITY_SAMPLING_CADENCE_S = 3600
VELOCITY_REFERENCE_PEAK_GIB_PER_H = 13.9
VELOCITY_TRIGGER_HEADROOM_FACTOR = 0.5
VELOCITY_TRIGGER_RATE_GIB_PER_H = 6.95
VELOCITY_TRIGGER_BYTES = 7462505676
VELOCITY_TRIGGER_HORIZON_S = 21600
```

- WINDOW: 21600 s = 6 h — the span of samples a band may rest on.
- SAMPLE-COUNT FLOOR: 4 samples (3 intervals) before ANY rate is quoted.
- SUSTAINED-INTERVAL FLOOR: 2 adjacent intervals for the peak leg — a rate is NEVER quoted off ONE interval.
- SAMPLING CADENCE: 3600 s = 1 h — the detector's OWN hourly disk-threshold schedule. The window is 6 h because 6 h holds up to 7 samples at that cadence; a shorter window would hold too few samples for a band at all.
- REFERENCE PEAK: 13.9 GiB/h — the measured peak sustained depletion rate of the 2026-12-05 event the level trigger missed. It is the yardstick the trigger is DERIVED from, never re-quoted as a live measurement.
- HEADROOM FACTOR: 0.5 — the trigger fires at HALF the reference peak: a trigger pinned AT the observed worst burst would miss an equally large burst with a different sawtooth shape, while half the reference peak still sits far above the ~1.3 GiB/h net average of ordinary churn.
- DERIVED TRIGGER RATE: 6.95 GiB/h (= 13.9 x 0.5).
- TRIGGER BYTES: 7462505676 B — one hour at the trigger rate. The action selects on BYTES.
- PROJECTION HORIZON: 21600 s = 6 h — the fastest admissible sustained rate must reach the 90% threshold within this horizon for the projection leg to fire.

### WHAT THE MACHINE EMITS — two bands, never one

The detector emits TWO distinct bands. They are different quantities and one is never presented as the other.

1. RATE BAND (`low_bytes_per_hour` .. `high_bytes_per_hour`): `low` is the NET average over the whole window; `high` is the PEAK SUSTAINED rate (over >= 2 adjacent intervals). The band travels with the WINDOW it was measured over (`window_s` / `window_hours`) and the SAMPLE COUNT it rests on (`sample_count`), and it carries `is_point` — a band is never a point estimate.
2. PROJECTION BAND (`low_s` .. `high_s`, equivalently `low_hours` .. `high_hours`): the SOONEST the 90% threshold can be reached (at the fastest admissible sustained rate) and the LATEST (at the net rate) — a TIME band to the threshold, NOT the rate band.

Measured example — the 2026-12-05 sawtooth: rate band low 1.26 GiB/h (net over 4 h) .. high 6.388 GiB/h (peak sustained over 2 intervals), 6 samples, 5 intervals, `is_point` = false.

REPORT A BAND, NEVER A POINT ESTIMATE — the df sawtooth means the same event reads differently over different windows, and the honest answer is that spread. Always state the window and the sample count ALONGSIDE the band.

## Event-driven triggers (NEW in v1.3.0)

(a) a lane cuts a new stage tree -> ~1.16 GiB cost, EVERY promote
(b) a run completes leaving residue (the ari-room harness runner contains NO cleanup code at all — no rm/rmtree/unlink/trap, no driver, no manifest — so ~9.5-10 GiB stays forever)
(c) a test leaks faster than the recency floor (tests/unit/test_instance_read_shakedown_defects.py:777 uses tempfile.mkdtemp with NO teardown, ~0.4 GiB/h; the 48h floor outruns the leak so the floor NEVER clears it)
(d) a stage tree is superseded by a successful promote

## Per-class budget + retire path (NEW in v1.3.0)

G3 no longer applies to the release-stage class: the Emperor RELEASED the class from G3 (ruling 2026-12-05). Option B (remove-at-stage-success) is the intended fix and is UNIMPLEMENTED. The two exceptions are the whole risk: the D4 protect class (ABSOLUTE) and unpushed commits.

Design the retire path so a superseded tree is retired BY RULE, not by per-event human ruling. THE RULE lives in this body; the MECHANICS are implemented by another module in scripts/maintenance/retire_stage_trees.sh — cite that path, do not duplicate it.

Retire rule (keep membership is by ROLE, never a pinned version — a pinned version is stale the moment the next release is cut): a stage tree is retired when its release holds NONE of these roles — (1) the CURRENT release's tree, (2) the DESIGNATED ROLLBACK TARGET's tree, (3) the STAGED, not-yet-promoted release's tree — AND its successor has been PROMOTED SUCCESSFULLY. That promotion is PROVEN, never inferred: "not the current release and not the rollback target" is NOT evidence of a successful promote — absence from the keep roles is not proof. Retire at the promote-success of the successor; never on a per-event human ruling.

Keep-set reconciliation: the ENFORCED keep set is the two trees named in its budget row (the current release's tree + the rollback target's tree), because the budget IS the keep set. The rule above additionally never retires the STAGED tree before it is promoted — keeping MORE than the budget's minimum is the conservative side, never the dangerous one.

Tag-lineage precedent: a superseded stage tree's release tag preserves its content, so the tree may be retired even if UNMERGED — a local-only release tag outlives its branch.

## No human watch (NEW in v1.3.0)

Explicit design constraint: the system's own detector drives the action. DO NOT build another manual periodic-check pattern. State the POLLING CADENCE, and state that the periodic check exists ONLY to improve the system — it is NOT the mechanism.

- POLLING CADENCE: hourly (one sample per hour minimum; velocity window samples at 5-minute cadence within the hour).
- The periodic check exists ONLY to improve the system; it is NOT the mechanism. The mechanism is the detector + the velocity/event triggers above.

## Per-class budget table (NEW in v1.3.0)

The machine-enforced copy of these numbers is owned by another module (scripts/maintenance/disk_class_budget.py); a drift tripwire pins the two together. The first column holds the class KEY (the slug the code uses); "Byte budget" holds the exact integer the code enforces; "Executability" holds the machine's three-value verdict (`executable-now` / `needs-one-time-step` / `not-executable`). The rows are ORDERED by that verdict, in the machine's own executability order.

| Class key | Class | Measured size | Byte budget | Budget rule (human) | Guard | Unblock ruling | Executability |
|---|---|---|---|---|---|---|---|
| `shakedown-fleet-tmp` | /tmp/shakedown-fleet-* (and the whole mkdtemp-without-teardown pattern) | 1,761,275,904 B (925 dirs) | 1073741824 | 1 GiB — the class is authorized for reclaim, so it stays over budget and selected; growth ~0.4 GiB/h | 48h recency floor — OVERRIDDEN for this class (Emperor ruling 2026-12-05) | none — authorized | executable-now |
| `superseded-release-stage-trees` | superseded release-stage trees | 17,792,544,033 B (15 trees, ~16.57 GiB) | 2688968489 | the budget IS the keep set: the current release's tree + the rollback target's tree; growth ~1.07 GiB per promote | D4 protect class (ABSOLUTE) + unpushed commits (verify per tree: clean/dirty, pushed/unpushed, held/unheld) | none — class released from G3 (Emperor ruling 2026-12-05) | executable-now |
| `tmp-first-level-unattended` | /tmp first-level dirs untouched 3 days | 0 B eligible (199 first-level dirs; 63 older than 3d, all fenced) | 0 | the AGE GUARD is the bound — no standing byte allowance; the rule selects every first-level dir untouched > 3 days that clears the ordered fences | 3-day age guard (descendant-inclusive) + ordered fences: dot / systemd-private / systemd-tmpfiles / snap-private-tmp / snap. / hsperfdata / registered-worktree / registered-worktree-ancestor / in-use / .git-marker / symlink / not-a-directory / mount-point / nested-git / secret-bearing / held-by-name | none — authorized (Emperor ruling 2026-12-10); SCOPED OVERRIDE: /tmp only | executable-now |
| `journald-vacuum-keep-1GiB` | journald, /var/log/journal | 4,664,066,048 B (4.34 GiB; journalctl reports 3.7G) | 1073741824 | keep 1 GiB; reclaim the excess (~2.7 GiB recurring) | none — outside every fence class | one-time step — set SystemMaxUse=1G in /etc/systemd/journald.conf and restart systemd-journald; until then the 1 GiB budget is NOT enforced (SystemMaxUse/MaxRetentionSec are commented out) | needs-one-time-step |
| `user-caches` | user caches (~/.cache 2.55 GiB + ~/.npm 1.20 GiB + /var/cache 0.54 GiB) | 4,607,347,866 B (~4.29 GiB) | 0 | no bytes authorized until the fence rules — the fence's verdict sets the real budget | never fenced — the fence decides (Emperor ruling 2026-12-05) | one-time step — run the fence over them; the fence's verdict sets the budget | needs-one-time-step |
| `orphaned-run-dir-scratch` | orphaned run-dir scratch | ~9.5-10 GiB (10,737,418,240 B) | 0 | no bytes permitted — no fence class exists | none (no such class exists) | Emperor + lane owner | not-executable |
| `pytest-scratch-residue` | .pytest-scratch residue in live trees | 704,530,663 B | 536870912 | 512 MiB | live-commission + evidence protect | lane owner | not-executable |
| `xdg-state-share` | ~/.local/share | 1,728,574,879 B (1.61 GiB) | 0 | no bytes authorized — may hold state | may hold state — a more careful class, deliberately NOT folded into user-caches | ruling — treat as state until proven otherwise | not-executable |
| `ephemeral-dir` | the `.ephemeral/` class name | UNMEASURED | 0 | none — name reserved, no budget invented | reserved — class name held for the .ephemeral/ commission; no budget and no janitor rule invented here | owned by the .ephemeral/ commission (5f863964) | not-executable |
| `tmp-test-clones` | 36 /tmp test clones | ~22.9 GiB (24,588,687,769 B) | 2147483648 | 2 GiB | registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits | owning lanes | not-executable |
| `leak-detection` | leak detection | UNMEASURED | 0 | no defined budget — needs a class ruling first | n/a (unmeasured) | TBD | not-executable |

## JANITOR SEMANTICS — the owner's lifecycle is the tap (NEW in v1.3.0)

THE OWNER'S LIFECYCLE IS THE TAP. A cleanup pass is a PUMP, and the owner's own completion reclaims its own residue. The proof: the ari-room harness left 8.88 GiB with NO cleanup code at all — no rm, no rmtree, no unlink, no trap, no driver, no manifest — and the OWNING LANE reclaimed it within the hour. No ruling, no guard override, no operator.

Therefore: NEVER DELETE ANOTHER LANE'S LIVE SCRATCH. The ownership gate is an INDEPENDENT gate that NO BUDGET may bypass — it is evaluated FIRST and separately: a budget authorizes bytes, never another lane's working state.

## FIXTURE 6 (Part 4.6 of the commission) — ceiling vs bytes (NEW in v1.3.0)

The percentage is a CEILING; the action selects on BYTES. Confirm the rule is present: df Use% rounds UP; the true ratio is used/size, a full point below the ceiling; never quote the ceiling as the ratio. The action is decided on FREE BYTES calibrated to the volume size; the percentage is a coarse early warning and never selects the action.
