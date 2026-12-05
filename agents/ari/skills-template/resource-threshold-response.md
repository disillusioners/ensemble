---
version: 1.3.0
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

`--allow-db`/DB-name is REQUIRED — wrapper passes DB name; detector refuses any DB not allowed; never pass a live DB name. (detail: `worktree-reclaim`.)

### Live-only-host fallback (DOCUMENTED)

The live deployment has exactly one DB (`ensemble_prod`) — so the REQUIRED invocation above CANNOT be run when the rule needs it. Documented fallback: the same detector WITHOUT the DB argument —

    /home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh /home/nea/ensemble-src --path /home/nea --threshold 90 --relay-threshold 95

Covers: the path scan, live processes, artifact mtimes. Does NOT cover: the dispatch ledger (typed/legacy rows) or `token_coverage`. A DEGRADED MEASUREMENT MUST BE LABELLED `measurement: degraded` — never treated as a clean reading, never used to satisfy "nothing is in flight", never used to justify a relay. A degraded reading that cannot prove in-flight state is reported as unknown-in-flight — not the same as nothing in flight.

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
- **Archive-first.** Anything removed under a dirty-tree policy is archived into `/home/nea/reclaim-archive/<ts>-<label>/` with a manifest; never bare.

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

The skill is a threshold-crossing DECISION POLICY with fences, NOT a disk-management system. The fence scope is REGISTRY-INTEGRITY ONLY and /tmp is REFUSED_ENUMERATION_ERROR BY CONSTRUCTION. Classes 3 and 7 live in /tmp — they are designed AGAINST that reality; do not assume /tmp enumeration is permitted. No class rule may enumerate /tmp; the registration fence is the sole authority for /tmp and it refuses by construction. State this explicitly.

### Class 1 — journald vacuum (keep 1 GiB) — ~2.7 GiB
- Guard: none (outside every fence class).
- Unblock ruling: needs Emperor + sudo.

### Class 2 — orphaned run-dir scratch after a completed run — ~9.5-10 GiB
- Guard: none (no such class exists).
- Unblock ruling: needs Emperor + lane owner.

### Class 3 — /tmp/shakedown-fleet-* (924 dirs) — 1,761,275,904 B
- Guard: 48h recency floor only.
- Unblock ruling: needs Emperor recency override.
- /tmp reality: enumeration of /tmp is REFUSED_ENUMERATION_ERROR by construction; this class is NOT enumerated by any class rule. It surfaces only via the registration fence's guard over the inclusive registry, and any ruling requires an Emperor recency override — never a class rule.

### Class 4 — 12 superseded release-stage trees — ~13.5 GiB
- Guard: G3 = "reported, never removed".
- Unblock ruling: needs Emperor class ruling.

### Class 5 — .pytest-scratch residue in live trees — 704,530,663 B
- Guard: live-commission + evidence protect.
- Unblock ruling: lane owner.

### Class 6 — user caches (~/.cache 2.8 GiB, ~/.npm 1.4 GiB) — ~4.2 GiB
- Guard: unexamined / unfenced.
- Unblock ruling: Emperor.

### Class 7 — 36 /tmp test clones — ~22.9 GiB
- Guard: registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits.
- Unblock ruling: owning lanes.
- /tmp reality: /tmp enumeration is REFUSED_ENUMERATION_ERROR by construction; class 7 is governed by the registration fence and the secret-scan refusal, not by any enumeration.

## The missing classes (NEW in v1.3.0)

(a) journald / system-log
(b) orphaned-run-dir scratch
(c) user caches
(d) a per-class BUDGET so a class cannot grow unbounded between threshold crossings
(e) a stage-tree retire path
(f) leak detection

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
- HEADROOM FACTOR: 0.5 — the trigger fires at HALF the reference peak, because a trigger pinned AT the observed worst burst would miss an equally large burst with a different sawtooth shape. Half the reference peak still sits far above the ~1.3 GiB/h net average of ordinary churn, so it does not fire on the sawtooth's own noise.
- DERIVED TRIGGER RATE: 6.95 GiB/h (= 13.9 x 0.5).
- TRIGGER BYTES: 7462505676 B — one hour at the trigger rate. The action selects on BYTES.
- PROJECTION HORIZON: 21600 s = 6 h — the fastest admissible sustained rate must reach the 90% threshold within this horizon for the projection leg to fire.

### WHAT THE MACHINE EMITS — two bands, never one

The detector emits TWO distinct bands. They are different quantities and one is never presented as the other.

1. RATE BAND (`low_bytes_per_hour` .. `high_bytes_per_hour`): `low` is the NET average over the whole window; `high` is the PEAK SUSTAINED rate (over >= 2 adjacent intervals). The band travels with the WINDOW it was measured over (`window_s` / `window_hours`) and the SAMPLE COUNT it rests on (`sample_count`), and it carries `is_point` — a band is never a point estimate.
2. PROJECTION BAND (`low_s` .. `high_s`, equivalently `low_hours` .. `high_hours`): the SOONEST the 90% threshold can be reached (at the fastest admissible sustained rate) and the LATEST (at the net rate). This is a TIME band to the threshold and is NOT the rate band.

Measured example — the 2026-12-05 sawtooth: rate band low 1.26 GiB/h (net over 4 h) .. high 6.388 GiB/h (peak sustained over 2 intervals), 6 samples, 5 intervals, `is_point` = false.

REPORT A BAND, NEVER A POINT ESTIMATE — the df sawtooth means the same event reads differently over different windows, and the honest answer is that spread. Always state the window and the sample count ALONGSIDE the band.

## Event-driven triggers (NEW in v1.3.0)

(a) a lane cuts a new stage tree -> ~1.16 GiB cost, EVERY promote
(b) a run completes leaving residue (the ari-room harness runner contains NO cleanup code at all — no rm/rmtree/unlink/trap, no driver, no manifest — so ~9.5-10 GiB stays forever)
(c) a test leaks faster than the recency floor (tests/unit/test_instance_read_shakedown_defects.py:777 uses tempfile.mkdtemp with NO teardown, ~0.4 GiB/h; the 48h floor outruns the leak so the floor NEVER clears it)
(d) a stage tree is superseded by a successful promote

## Per-class budget + retire path (NEW in v1.3.0)

G3 currently makes release-stage trees permanently untouchable, so the class grows ~1.16 GiB per promote forever (15 trees / ~17-19 GiB observed; only v0.32.23 current, v0.32.18 rollback target and v0.32.24 staged serve a purpose — twelve are superseded). Option B (remove-at-stage-success) is the intended fix and is UNIMPLEMENTED.

Design the retire path so a superseded tree is retired BY RULE, not by per-event human ruling. THE RULE lives in this body; the MECHANICS are implemented by another module in scripts/maintenance/retire_stage_trees.sh — cite that path, do not duplicate it.

Retire rule: a stage tree is retired when its release tag is neither the current release, nor the designated rollback target (v0.32.18), nor the staged release (v0.32.24), and its successor has been promoted successfully. Retire at promote-success of the successor; never on a per-event human ruling.

Tag-lineage precedent: a superseded stage tree's release tag preserves its content, so the tree may be retired even if UNMERGED — a local-only release tag outlives its branch.

## No human watch (NEW in v1.3.0)

Explicit design constraint: the system's own detector drives the action. DO NOT build another manual periodic-check pattern. State the POLLING CADENCE, and state that the periodic check exists ONLY to improve the system — it is NOT the mechanism.

- POLLING CADENCE: hourly (one sample per hour minimum; velocity window samples at 5-minute cadence within the hour).
- The periodic check exists ONLY to improve the system; it is NOT the mechanism. The mechanism is the detector + the velocity/event triggers above.

## Per-class budget table (NEW in v1.3.0)

The machine-enforced copy of these numbers is owned by another module (scripts/maintenance/disk_class_budget.py). This table is the operator-facing copy; a drift tripwire pins the two together. The first column holds the class KEY (the slug M5's code uses); the "Byte budget" column holds the exact integer M5 enforces.

| Class key | Class | Measured size | Byte budget | Budget rule (human) | Guard | Unblock ruling |
|---|---|---|---|---|---|---|
| `journald-vacuum-keep-1GiB` | journald vacuum | ~2.7 GiB (2,899,102,924 B) | 1073741824 | 1 GiB retained; reclaim the excess | none (outside every fence class) | Emperor + sudo |
| `orphaned-run-dir-scratch` | orphaned run-dir scratch | ~9.5-10 GiB (10,737,418,240 B) | 0 | no bytes permitted — no fence class exists | none (no such class exists) | Emperor + lane owner |
| `shakedown-fleet-tmp` | /tmp/shakedown-fleet-* | 1,761,275,904 B | 2147483648 | 2 GiB working budget | 48h recency floor only | Emperor recency override |
| `superseded-release-stage-trees` | superseded release-stage trees | ~13.5 GiB (14,495,514,624 B) | 12884901888 | 3 trees — current + rollback target + staged | G3 = "reported, never removed" | Emperor class ruling |
| `pytest-scratch-residue` | .pytest-scratch residue in live trees | 704,530,663 B | 536870912 | 512 MiB | live-commission + evidence protect | lane owner |
| `user-caches` | user caches (~/.cache 2.8 GiB + ~/.npm 1.4 GiB) | ~4.2 GiB (4,509,715,660 B) | 4294967296 | 4 GiB | unexamined / unfenced | Emperor |
| `tmp-test-clones` | 36 /tmp test clones | ~22.9 GiB (24,588,687,769 B) | 2147483648 | 2 GiB | registration fence (22 refused), 9 with Tier-1/Tier-2 secret hits | owning lanes |
| `leak-detection` | leak detection | UNMEASURED | 0 | no defined budget — needs a class ruling first | n/a (unmeasured) | TBD |

## FIXTURE 6 (Part 4.6 of the commission) — ceiling vs bytes (NEW in v1.3.0)

The percentage is a CEILING; the action selects on BYTES. Confirm the rule is present: df Use% rounds UP; the true ratio is used/size and can be a full point below the ceiling; never quote the ceiling as the ratio. The action is decided on FREE BYTES calibrated to the volume size; the percentage is retained ONLY as a coarse early warning and never selects the action.
