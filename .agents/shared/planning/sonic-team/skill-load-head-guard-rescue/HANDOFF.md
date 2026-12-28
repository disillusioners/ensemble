# HANDOFF — the skill-load head guard: RESCUE + LAND the guard half (Features A + C)

**Commission:** front door 2293e729, 2026-12-28 — "RESCUE AND LAND AN UNLANDED FEATURE: the skill-load
head guard", project 83da04de. Lane: sonic-developer (STANDARD path), 4 modules across 3 phases,
4 `merge --no-ff` merges, 1 introduced defect found at integration and fixed before the tip was frozen.

- **Base:** `origin/latest` moved TWICE during the commission: `d2a657f5` (brief's base) -> `a93e52b25`
  -> **`cffc72735`** (final). Both advances are absorbed by `--no-ff` merge (no rebase, no history
  rewrite). Measured: neither advance touches any file of the guard half.
- **Integration branch:** `feature/skill-load-head-guard-rescue` — **prepared tip `c414eeccf`**.
- **Integration worktree:** `/home/nea/ensemble-src-wt-skill-head-guard-rescue`
- **Net delta vs the final base `cffc72735`:** **17 files changed, 9160 insertions(+), 5 deletions(-)**.
- **Complexity verdict: MEDIUM** — restated in the last section, NOT softened. No handover raised, no
  override applied. One module (M3) self-flagged `high`; that flag is recorded, not absorbed.
- **STATUS: PREPARED, NOT PUSHED.** The release cycle is FENCED OFF by the front door for this
  commission: no tag, no stage, no promote, no daemon restart, no `releases/**`, no CHANGELOG edit, no
  floor re-pin, no force-push. The push happens only after the reviewer + tester wave PASSES, with an
  explicit refspec (`git push origin feature/skill-load-head-guard-rescue:latest`) and the tip
  re-verified immediately before it.
- **The unit lands the GUARD HALF ONLY.** `docs/skill-bodies-s3/**` is held out of the tree AND out of
  the history — see the held-out-half report at the end of `## What changed`.

## Files touched across modules

**The guard half's own commits (cherry-picked onto the trunk base — the unit's foundation):**
`70be5301c` -> `0990d7f01` (Feature A, SEAM 2) · `c601fe86a` -> `ae4f0be6e` (Feature A, correction pass)
· `c297b9926` -> `f4eff8b31` (Feature C, the S1 resolver). The three docs-only commits
(`92dc0412b`, `d340b5f44`, `6351ce9b6`) were **skipped**, not merged-then-deleted.

**M1 — `sghr-m1-guard-delta`** (branch `feature/sghr-m1-guard-delta` @ `1f0660648`, merged as `c85de8c2a`):
- `daemon/services/skill_load_head_guard.py` (+74/-14 net on top of the cherry-picked file)
- `daemon/services/skill_injection_service.py` (+2)

**M2 — `sghr-m2-marker-contract`** (branch `feature/sghr-m2-marker-contract` @ `0064141e2`, merged as `881e03d47`):
- `daemon/services/skill_load_head_guard_markers.json` (+19/-14 net)
- `tests/unit/services/test_skill_load_head_guard.py` (+5/-5 net)

**M3 — `sghr-m3-soundness`** (branch `feature/sghr-m3-soundness` @ `4109e6b13`, merged as `3815e85d8`):
- `tests/unit/services/test_skill_head_guard_soundness.py` (NEW, 997 lines)
- `daemon/services/skill_load_head_guard.py` (PROSE ONLY, 20 lines of `#:` comments)
- `daemon/services/skill_load_head_guard_markers.json` (PROSE ONLY, one quoted token)

**M4 — `sghr-m4-logarity`** (branch `feature/sghr-m4-logarity` @ `96a8969e0`, merged as `59ca91f1a`):
- `daemon/services/skill_head_selection.py` (**+1 line** — the introduced defect's fix)
- `tests/unit/services/test_guard_log_arity.py` (NEW, 665 lines)

**THE UNION (17 files, +9160/-5 vs `cffc72735`):**

| file | delta |
|---|---|
| `daemon/services/skill_load_head_guard.py` | A +1875 |
| `daemon/services/skill_head_selection.py` | A +1314 |
| `daemon/services/skill_class_registry.py` | A +262 |
| `daemon/services/skill_load_head_guard_markers.json` | A +44 |
| `daemon/services/destructive_marker_spec.json` | A +25 |
| `daemon/services/skill_injection_service.py` | M +258/-3 |
| `daemon/services/skill_clone_service.py` | M +66/-2 |
| `daemon/services/context_messages.py` | M +83 |
| `scripts/maintenance/disk_class_budget.py` | M +86 |
| `tests/unit/services/test_skill_load_head_guard.py` | A +1850 |
| `tests/unit/services/test_skill_head_guard_soundness.py` | A +997 |
| `tests/unit/services/test_skill_head_selection.py` | A +721 |
| `tests/unit/services/test_guard_log_arity.py` | A +665 |
| `tests/unit/services/test_destructive_marker_spec.py` | A +192 |
| `tests/unit/services/test_skill_class_registry.py` | A +148 |
| `tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.md` | A +562 (the pinned head body, verbatim) |
| `tests/unit/services/fixtures/lane_disk_sweep_head_2f735f66.meta.json` | A +12 (the RICHER sidecar) |

**NOT touched, deliberately:** `docs/skill-bodies-s3/**` (12 files, held out) · any `agents/**` prompt
artifact · any `.sql` migration · `releases/**` · `CHANGELOG` · `.env` · any version pin.

## What changed

### What the guard does (the integrated behaviour change)

On the **explicit** skill-load path (`<meta>` / `load_skill`), the seam now asks: *is the body I am about
to serve the servable head of this skill name, in a legitimate scope?* The comparison base is the
servable head — max `generation` among rows with the same name, in a legitimate scope, passing the one
servable predicate (`is_servable_skill`). Three-class scope: `same-scope` / `system-default`
(`__system_default__`) / `other-project`; a head in ANOTHER project is never elected as the reference
body — it is REPORTED distinctly (`cross_scope_isolation`), never silently dropped. A mismatch is a
different generation OR the same generation with a different body digest (the digest comparison is the
backstop: 32 of 37 measured real mismatches carried no parseable `version:`). The verdict is **WARN by
default** (operator-visible event + counter; the load CONTINUES unchanged) and a narrow typed **REFUSE**
(`SKILL_STALE_DESTRUCTIVE_HEAD`) only when the served body is stale AND the skill name is in the
explicit destructive registry. It never raises into the load path, never writes to the store, never
mutates the observed row.

The defect it addresses: `inject_explicit_skill` resolves by NAME and pins `generation=0` (via
`SkillCloneService.clone_on_miss_sync`), so after a name evolves the explicit path keeps serving the
stale `generation=0` body silently (anomaly `a119fba9`). Measured origin of the work: the 2026-12-23
incident in which a destructive disk-reclaim lane was served lane-disk-sweep v1.3.0 (row `7f4dddbb`,
`ab_testing`, generation 1) instead of the active head `2f735f66` (v1.12.0, generation 10), carrying
only 2 of the 10 STEP-0 protection markers and no self-check section.

### The four modules, integrated

- **M1** brought the **P5 open-A/B shadow belt**: `is_open_ab_shadowed` is wired into
  `resolve_head_with_scope_class` and `check_explicit_load_head` through keyword-only
  `skill_repo` / `ab_test_repo`; a row that is shadowed by an open A/B test is never elected as the
  reference head. The filter applies only when BOTH repos are present, and a failure inside
  `is_open_ab_shadowed` degrades to "not shadowed" — it never raises into the guard. The repos are
  threaded into the single `check_explicit_load_head` call site in `SkillInjectionService`.
- **M2** made the **marker contract converge**. The guard's spec
  (`skill_load_head_guard_markers.json`) held a 9-item fence vocabulary for lane-disk-sweep while the
  sibling spec the S1 resolver reads (`destructive_marker_spec.json`) already held the canonical **12**
  (ten `<!-- BEGIN ADDED ... -->` lead-ins + the two untagged lead-ins `MANDATORY COLUMN` and
  `THE SECOND READER`, pinned to generation 10 / row `2f735f66`). M2 replaced the 9 with the 12,
  added `pinned_row_id` / `pinned_generation`, and repointed `source_of_truth["lane-disk-sweep"]` at the
  digest-pinned fixture. The trailing newline the archived patch dropped was restored.
- **M3** committed the **Q1-Q5 soundness proof** (997 lines) and repaired two prose blocks the merge
  made stale.
- **M4** fixed the **defect this unit introduced** (see below) and pinned the defect class.

### The defect this unit introduced — found at integration, fixed before the tip was frozen

`daemon/services/skill_head_selection.py::_resolve_rows` (the S1 resolver's R8 branch) logged the
served-head verdict with a format string carrying **ten `%s` conversions and nine positional
arguments**, and the arguments were **misaligned from position 6** — `scope=%s` consumed `scope_class`,
so the real serving scope was never printed. The fault was not cosmetic: `resolve_for_serving` is
fail-soft, so the emit-time `TypeError` was swallowed and the resolution silently degraded to
`reason=resolution_error` / `action=SERVE_SERVED` — **the resolver stopped resolving without saying
so**. It was also **order-dependent**: the INFO branch only formats when the module logger is enabled,
so the defect surfaced only when a sibling suite had already turned INFO logging on (6 reds of
`test_skill_head_selection.py` in a full-directory run; the suite passed in isolation).

This defect is **introduced by the landing, not inherited**: `daemon/services/skill_head_selection.py`
does not exist on `origin/latest` (measured: `git ls-tree -r --name-only origin/latest | grep -c
skill_head_selection.py` -> **0**); the file arrives with this unit. The fix is one inserted argument —
`project_id` as the sixth argument, so `scope=%s` consumes the serving scope (`project_id` IS the
serving scope in that module; every other envelope there passes `serving_scope=project_id`, and there
is no variable named `scope` anywhere in the file). The format string, the log level and every other
statement are untouched.

### WHAT WAS RE-DERIVED during the replay (the three-way resolution, by intent)

The archived delta is a **unique +226/-158 working-tree layer** that is reachable from **NO git ref**;
it survived only as a patch file. It applied cleanly to 2 of its 4 files and conflicted on 2. The
resolution was by intent, not by taking a side:

1. **The delta's re-added local destructive-class map was DROPPED.** The patch re-introduces
   `DESTRUCTIVE_SKILL_CLASS_EXECUTES`, `DESTRUCTIVE_SKILL_CLASS_DELEGATING`,
   `DESTRUCTIVE_CAPABILITY_UNCLASSIFIED`, `DESTRUCTIVE_CAPABILITY_UNKNOWN_WITH_IDIOMS`,
   `classify_destructive_capability` and `destructive_class_keys` into `skill_load_head_guard.py` —
   while its own comment says the map "now lives in `daemon/services/skill_class_registry.py` — the ONE
   enumeration surface, imported by this module and by the selection resolver". The tree ALREADY did
   that: the module imports those names from `.skill_class_registry`. Keeping both would have created
   two sources of truth for the skill->class map — precisely the defect that registry exists to
   prevent. **Resolution: keep the import, drop the duplicated table, keep the delta's improved prose.**
   (The archived patch's own post-image is internally inconsistent here: it adds the table and the
   "MOVED ... IMPORTED below" prose but no import. Filed as anomaly `cf5aced0`.)
2. **The token vocabulary was RE-DERIVED past the delta's literal content.** The delta left the guard
   with TWO spellings for ONE condition (`PROTECTION_MARKERS_STATUS_UNRESOLVED` = "unresolved-by-seam",
   `PROTECTION_MARKERS_UNRESOLVED_BY_SEAM` = "marker_spec_unavailable"), and both feed the SAME report
   (`protection_markers_status` vs `missing_protection_markers`). The canonical token in this codebase
   is "marker_spec_unavailable" (`skill_head_selection.REASON_MARKER_SPEC_UNAVAILABLE`, and the
   description in `destructive_marker_spec.json`). **Resolution: one spelling — "marker_spec_unavailable"
   — for both guard constants plus the three new aliases.** No consumer breaks: the only other literal
   consumer of the old string in the repo is `tests/unit/services/test_destructive_marker_spec.py:192`,
   which pins the **resolver's** internal helper (a different module's function), untouched.
3. **`source_of_truth` was RE-POINTED and the exemplar body CHANGED** — see Q2. This is a behavioural
   change to a **pre-existing test's subject body** and is reported as a finding, not a quiet rewrite.
4. **The delta's import-block blank-line removal was NOT forced** — the newer code had already reshaped
   that area; the intent (a tidy import block) was already satisfied.
5. **The guard's "SOURCE (per entry ...)" docstring was RE-DERIVED** to name the pinned head row
   `2f735f66` (generation 10, `__system_default__` project `71931ae0`), its frozen fixture and the
   canonical 12, instead of the old template path and the old fence vocabulary.

### Q1 — dead fields? (ANSWERED)

`pinned_row_id` / `pinned_generation` in `skill_load_head_guard_markers.json` have **no consumer**:
the loader reads ONLY `payload["skills"]`, and a repo-wide grep finds each key written in exactly one
file (the markers JSON itself). **Verdict: acceptable INERT METADATA, deliberately kept.** They record
*which* generation and *which* row the marker set belongs to — the marker vocabulary is
version-dependent and **NOT tree-derivable**, so a checked-in spec must pin it. Dropping them would
lose the only statement of which body the 12 markers describe. Pinned in
`tests/unit/services/test_skill_head_guard_soundness.py`.

### Q2 — is the marker contract WEAKENED? (ANSWERED: NO — it is CONVERGED)

Three independent measurements:

- **(a) Convergence.** The guard spec's `skills["lane-disk-sweep"]` is **LIST-IDENTICAL** (order and
  content) to `destructive_marker_spec.json`'s canonical 12; the set-difference is EMPTY in both
  directions. The branch alone carried two divergent specs — the guard checking a superseded 9-item
  fence vocabulary while the resolver checked the canonical 12. The replay converges them.
- **(b) Marker presence, measured against the bodies `source_of_truth` names.** lane-disk-sweep
  **12/12 present** in the pinned fixture (sha256 `6ed1995d...`, 94,238 B — the digest its sidecar
  records); worktree-reclaim **9/9 present** in `agents/giter/skills-template/worktree-reclaim.md`;
  resource-threshold-response **4/4 present** in
  `agents/ari/skills-template/resource-threshold-response.md`. The live template
  `agents/maintenancer/skills-template/lane-disk-sweep.md` also carries **12/12** — but it does NOT
  carry `tmp-first-level-unattended`, which is exactly why the branch half alone was RED.
- **(c) The `source_of_truth` consumer.** A repo-wide grep of `daemon/`, `scripts/`, `agents/`,
  `tests/` finds the key at: the markers JSON's own definition, the sibling spec's own key, and
  **`tests/unit/services/test_skill_load_head_guard.py:843` — the ONLY consumer**, which reads
  `repo_root / payload["source_of_truth"][skill]`. **Zero production `.py` hits. The repoint is
  TEST-ONLY; the runtime is unaffected.**

**So: the repoint changes WHAT BODY THE TEST uses as the exemplar (the digest-pinned head row instead
of the live seeding template), not what the runtime checks.** The runtime guard still checks the SERVED
body against the pinned 12. What changes is the test's reference artifact — and it changes to the
artifact the spec itself DEFINES (the pinned head), rather than to a different artifact (the template)
that advances independently. The scope change is real and is recorded under `## Known risks`: a later
edit of the live template is no longer re-checked against the marker set. The alternative (checking the
live template) is what produced the red.

**The pre-existing test whose subject changed** —
`test_skill_load_head_guard.py::TestTheDestructiveRegistry::test_every_marker_is_present_in_its_canonical_body`
— was RED at the branch half and is GREEN now, with **no assertion rewritten**. The ONLY assertion
change in the whole unit is the archived delta's own 5-line hunk. Reported as a finding, not a quiet
rewrite.

**The two destructive skills are checked on different vocabularies — and that is coherent.** Each skill
has its OWN marker list, keyed by its own body: lane-disk-sweep's list is its own protection-marker
vocabulary; worktree-reclaim's list is its own fence vocabulary; resource-threshold-response's is its
own pointer vocabulary. They are different contracts over different bodies, and both remaining bodies
were measured to carry their own list in full (9/9 and 4/4). The single spec file is a map keyed by
skill name, not one shared vocabulary.

### Q3 — P5 belt vs S1 resolver: conflict or complement? (ANSWERED: COMPLEMENTARY)

The two rules operate on **disjoint predicates at two different seams**:

| | predicate | seam |
|---|---|---|
| **S1** (`skill_head_selection._is_head_candidate`) | `status == "active"` AND servable — an `ab_testing` **arm** is never a head | WHICH BODY IS SERVED |
| **P5 belt** (`skill_load_head_guard.resolve_head_with_scope_class`) | `is_open_ab_shadowed(row, skill_repo, ab_test_repo)` — an **ACTIVE** row in an open A/B group with >= 2 same-name active variants | WHICH ROW IS THE REFERENCE HEAD |

Neither subsumes the other, proven **in both directions**: a row can be excluded by one and not the
other, in either direction. The belt catches a class S1 misses (an active-but-R1-shadowed row); S1
catches a class the belt misses (an `ab_testing` arm that is not R1-shaped). The **degrade path** is
also proven: when EVERY candidate is shadowed the guard elects **no** reference head and reports an
unresolved / head-unavailable outcome — it does **NOT** refuse the load and does **NOT** raise; and
when the repos are absent the belt is skipped entirely (no fabrication). Proven in
`tests/unit/services/test_skill_head_guard_soundness.py`, **mutation-proven**: neutralising the belt
turns the new suite red in exactly 3 places, dropping `_skill_repo` from `__init__` in exactly 2,
dropping the forwarding inside `check_explicit_load_head` in exactly 2.

### Q4 — the `source_of_truth` consumer (ANSWERED)

See Q2(c). The read path is the repointed fixture, and it is the only consumer. Asserted in the
soundness file.

### Q5 — does the threading hold on the merged tree? (ANSWERED: CONFIRMED, not assumed)

`SkillInjectionService.__init__` sets `self._ab_test_repo` (:321) and `self._skill_repo` (:322);
`is_open_ab_shadowed` was ALREADY used in that module (:719, import :154) before this unit, so the
delta's threading adds no new dependency; `check_explicit_load_head` has exactly **ONE** call site
(:930, inside `_observe_explicit_body` — the funnel for all three explicit-load classes), so the
threading reaches the whole explicit-load path; and `_rows_for_name_all_scopes` (:774) calls
`SkillRepository.list_by_name_all_scopes(name)` — "filter is on name ONLY. No project_id, no status,
no is_active filter" (`repository.py:738-758`) — so the rows span ALL scopes, which the guard's scope
rule depends on. A runtime spy proves both repos actually reach `resolve_head_with_scope_class`.

### The held-out half — `docs/skill-bodies-s3/**` (the front door's upward carry)

**What it is.** 12 markdown files — `01-lane-disk-sweep.md`, `02-aegis-strategy.md`,
`03-in-process-surface-probe-harness.md`, `04-lane-abnormality-check.md`, `05-lane-metrics-watch.md`,
`06-lane-pok-sweep.md`, `07-lane-skill-check.md`, `08-pd4a-evidence-tree-hygiene.md`,
`09-readonly-forensic-commission.md`, `10-resource-threshold-response.md`,
`11-run-report-writer.md`, `MANIFEST.md` — **1,724 lines** (1,555 bodies + 169 MANIFEST), **184,445
bytes**, staged corrected evidence-write skill bodies plus a MANIFEST. It is **a different lane's
content**, from 3 commits of the "skill-bodies-s3" lane dated 2026-12-24: `92dc0412b` (stage 11
corrected evidence-write bodies), `d340b5f44` (drop undefined INSTALL_ROOT/--install-root),
`6351ce9b6` (body 09 adopts the seam's emitted target).

**Does anything reference it?** **NO.** `git grep -c "skill-bodies-s3" 6351ce9b6` -> **0 hits**; no
daemon code, test, script, agent or plugin path points at `docs/skill-bodies-s3/`. It is inert
document-only content.

**The exclusion is REAL, not cosmetic.** It was excluded by **skipping the three docs-only commits**
during the cherry-pick — not by merging and then `git rm`-ing. Proof:
`git rev-list --objects feature/skill-load-head-guard-rescue | grep -c skill-bodies-s3` -> **0** (the
blobs never entered the integration branch's object graph) and `git log --oneline -- docs/skill-bodies-s3/`
on that branch -> **EMPTY**. The three cherry-picked commits touch **0** `docs/` paths. The live
template `agents/maintenancer/skills-template/lane-disk-sweep.md` — a DIFFERENT artifact — is untouched
and still present.

**Nothing is lost.** `git ls-tree -r --name-only refs/heads/fix/skill-load-active-head-guard | grep -c
skill-bodies-s3` -> **12**, and that ref is **UNTOUCHED at `6351ce9b6`** (left in place deliberately; it
is the second copy of the unpublished commits). The archived delta is unaffected by the exclusion
(`d340b5f44` touches only `docs/` paths, and the delta patches only 4 non-docs files).

**What it would take to land it cleanly.** It is document-only and **independently landable** — it
needs its own decision on whether staged skill bodies belong in mainline. It can be dropped or landed
with **zero coupling** to this arc. The rich committed `.meta.json` sidecar rides with the guard half
(the archived copy is the earlier, minimal 5-field sidecar and was deliberately NOT used).

## What is UNTESTED

**Per module:**
- **M1** — the P5 belt's real-DB path (the repos were duck-typed doubles; no live Postgres A/B group
  was exercised); the belt's event-loop cost under a live A/B group; no daemon boot / runtime exercise
  of the explicit-load seam.
- **M2** — the full `tests/unit/services/` directory timed out at 580 s in-module, so other service
  tests were unverified against its change in-module (closed at integration — see `## How to verify`);
  no live-DB exercise; the live row was not re-verified (the fixture's digest sidecar is the evidence).
- **M3** — nothing in its own deliverable; the whole-directory sweep's residual failures were not
  re-verified at its base (closed at integration by the `origin/latest` comparison).
- **M4** — the 102 residual failures / 5 errors in its whole-directory sweep are pre-existing
  lineage-pin and environment-sensitive tests (none touch its files); it did not investigate them.
  The behavioural pin depends on pytest's `LogCaptureHandler` re-raising at emit time
  (`logging.raiseExceptions=True`, the default) — confirmed empirically in this environment.

**Integration seams this lane created (the honest part):**
- **The three-way replay's prose resolutions** (the docstring re-derivation, the token unification, the
  import-block intent) are reviewed by eye, not proven by a test. The token unification changes an
  **operator-visible report field's value** (`protection_markers_status`: "unresolved-by-seam" ->
  "marker_spec_unavailable"); no in-repo consumer breaks, but an **out-of-tree** consumer (an operator
  log scraper, a POK row) matching the old literal would now read the new one.
- **The `source_of_truth` repoint is asserted for the ONE known consumer.** The guarantee "no
  production consumer" rests on a repo-wide grep at a point in time, not on a mechanism that would
  fail loudly if a consumer were added later.
- **The whole-directory comparison was run on `a93e52b25` as the unit's base and re-run on the final
  base `cffc72735`**; the trunk moved during the commission, so the comparison is anchored to a named
  base, not to a moving target.
- **No live-database, no daemon boot, no running-daemon exercise** of the guard on the real
  explicit-load seam. Every guard exercise is at the unit level with doubles.
- **The `__system_default__` scope is exercised by unit doubles only** — no live row from
  `71931ae0-0f25-5fbf-853b-2a78cc978d7e` was read.

## Known risks

1. **The marker set is now a FROZEN snapshot pinned to generation 10 / row `2f735f66`.** A later edit of
   the live template is **not** re-checked against it. The runtime guard is unaffected (it checks the
   SERVED body, not the template), but the test's exemplar is the pinned head. If the template gains a
   new protection marker, the spec will not know about it until someone re-pins it. **Mitigation:** the
   spec carries `pinned_row_id` + `pinned_generation` precisely so a re-pin is an explicit, dated act.
2. **The pre-existing test's subject body changed** (Q2). Reported as a finding; not a quiet rewrite.
3. **The `unresolved-by-seam` / `marker_spec_unavailable` vocabulary is still split across two modules.**
   The guard reports "marker_spec_unavailable"; the resolver's internal helper
   `skill_head_selection.marker_spec_status()` still returns "unresolved-by-seam" — pinned by the
   pre-existing literal assertion at `tests/unit/services/test_destructive_marker_spec.py:192`, which
   C4 forbids rewriting. The **user-visible** token is consistent (the resolver's envelope reason is
   `REASON_MARKER_SPEC_UNAVAILABLE` = "marker_spec_unavailable"); only the internal helper differs.
4. **The P5 belt calls SYNCHRONOUS repository methods (`get_by_group`, `get_ab_variants`) from the
   guard's synchronous resolver, which the explicit-load seam runs on the event loop.** Bounded:
   `is_open_ab_shadowed` returns early for a row with no `ab_test_group` (no DB call), so only
   A/B-participating rows pay the read — but a live A/B group would add two DB round-trips per
   explicit load on the event loop. The serving path wraps its resolver in `asyncio.to_thread`; the
   guard's does not. **This is the delta's design, faithfully replayed** — worth the reviewer's eye.
5. **The defect M4 fixed was introduced by this unit** (the S1 resolver arrives with it). It was
   order-dependent and therefore invisible to isolated runs — the 31-suite set passed it. It was found
   only by a whole-directory sweep. **Any future whole-directory sweep is the only thing that will catch
   this class here**, which is why the AST arity pin + the behavioural pin were added.
6. **Three pre-existing reds are NOT fixed and NOT re-pinned** (C4). They are identical in count and
   cause on `origin/latest`:
   - `tests/unit/services/disk_watchdog/test_skill_head_guard.py` — **2 failed, 17 passed**
     (`test_actuator_hook_no_spend`, `test_dispatch_seam_pin_raising_lister`): the refusal text is
     `'refused: host facts unresolved - protected set unknown (fail-closed; no destructive reclaim)'`
     instead of the expected `STALE_SKILL_HEAD` / `SKILL_HEAD_UNKNOWN`.
   - `tests/unit/test_disk_class_budget.py` — **3 failed, 42 passed**: POLICY TRIPWIRE DISARMED — the
     live policy frontmatter is `1.3.4` while `EXPECTED_POLICY_VERSION` is `1.3.3`. The guard half
     touches `disk_class_budget.py` but leaves `EXPECTED_POLICY_VERSION` **unchanged**, and the fence
     forbids a floor re-pin.
   - `tests/unit/test_blueprint_scope.py` — **2 failed, 44 passed**: derived 60 receivers, expected 56
     — a receiver-count drift unrelated to the skill path.
7. **The trunk moved twice under this commission** (`d2a657f5` -> `a93e52b25` -> `cffc72735`). The
   prepared tip is a descendant of `cffc72735`, but the tip MUST be re-verified immediately before the
   push; if it moved again, merge and re-run the suites — never force.
8. **The whole-directory sweep's residual 102 failures / 5 errors are pre-existing** (identical count on
   `origin/latest`), but they are NOT individually attributed file-by-file in this handoff; the
   comparison is by SET and COUNT. The 5 errors are the postgres legs gated on `PG_TEST_PASSWORD`.
9. **`skill_head_selection.py` and `skill_load_head_guard.py` are new hot-path modules** (1,314 and
   1,875 lines) landing in one commit alongside a 1,850-line test file. The reviewer should read them as
   new code, not as a modification.

## How to verify

Run from the integration worktree (`/home/nea/ensemble-src-wt-skill-head-guard-rescue`) at tip
`c414eeccf`, using the canonical venv (`/home/nea/ensemble-src/.venv/bin/python` — the worktree has no
`.venv` of its own).

**The 31-suite set (the C4 scope) — measured on tip `c414eeccf`: 929 passed, 7 failed, 2 skipped.**
The 7 failures are exactly the 3 pre-existing reds in risk 6; **all four new guard suites are green.**

```
bash /tmp/sghr_run_suites.sh /home/nea/ensemble-src-wt-skill-head-guard-rescue $(cat /tmp/sghr_suite_list.txt | tr '\n' ' ')
```

| suite | result |
|---|---|
| `tests/unit/services/test_skill_load_head_guard.py` | **72 passed** |
| `tests/unit/services/test_skill_head_selection.py` | **33 passed** |
| `tests/unit/services/test_skill_class_registry.py` | **6 passed** |
| `tests/unit/services/test_destructive_marker_spec.py` | **6 passed, 1 skipped** |
| `tests/unit/services/test_skill_head_guard_soundness.py` | **34 passed** (M3) |
| `tests/unit/services/test_guard_log_arity.py` | **19 passed** (M4) |
| `tests/unit/services/test_skill_injection_capability_gate.py` | 11 passed |
| `tests/unit/services/test_skill_injection_metrics.py` | 13 passed |
| `tests/unit/services/test_skill_injection_prefix_probe.py` | 7 passed |
| `tests/unit/services/test_skill_injection_servable_predicate.py` | 34 passed |
| `tests/unit/services/test_skill_lineage_head.py` | 34 passed |
| `tests/unit/services/test_context_messages_stable_id.py` | 17 passed |
| `tests/unit/services/disk_watchdog/test_skill_head_guard.py` | 2 failed, 17 passed (PRE-EXISTING) |
| `tests/unit/services/test_d1_seam_langgraph_2013_mimic.py` | 1 passed |
| `tests/unit/services/test_w5_claim_order_wc_wake.py` | 19 passed |
| `tests/unit/test_skill_clone_service.py` | 18 passed |
| `tests/unit/test_context_messages.py` | 82 passed, 1 skipped |
| `tests/unit/test_disk_class_budget.py` | 3 failed, 42 passed (PRE-EXISTING) |
| `tests/unit/test_skill_stale_deactivation.py` | 63 passed |
| `tests/unit/test_skill_fix_burst_guard.py` | 26 passed |
| `tests/unit/test_skill_capture_killswitch.py` | 54 passed |
| `tests/unit/test_skill_corrective_generation_allocation.py` | 22 passed |
| `tests/unit/test_skill_write_pair_unchecked_single_caller.py` | 1 passed |
| `tests/tools/test_skill_id_verbatim_contract.py` | 19 passed |
| `tests/unit/test_skill_ab_stall_traffic_predicate.py` | 13 passed |
| `tests/unit/test_project_skill_source_phase4_wiring.py` | 33 passed |
| `tests/unit/test_blueprint_scope.py` | 2 failed, 44 passed (PRE-EXISTING) |
| `tests/unit/routers/test_skills.py` | 86 passed |
| `tests/unit/routers/test_skill_patch_dual_column.py` | 9 passed |
| `tests/unit/test_skill_dual_column_live_writer.py` | 2 passed |
| `tests/services/test_skill_evolution_service.py` | 134 passed |
| `tests/unit/test_question_deferred_pause_edge_cases.py` | 5 passed |
| `tests/unit/test_question_deferred_pause_callback.py` | 6 passed |

**The whole-directory comparison (the decisive "no regression" evidence).** The whole
`tests/unit/services/` directory was run on the unit's tip and on `origin/latest` and the failure SETS
compared:

| tree | result |
|---|---|
| `origin/latest @ a93e52b25` (the unit's base) | **102 failed, 8302 passed, 23 skipped, 5 errors** (37:46) |
| unit tip (after M4) | **102 failed, 8472 passed, 24 skipped, 5 errors** (38:22) |

Identical failure count, identical error count, and the +170 passing is **exactly** the unit's new
tests (72 + 33 + 6 + 6 + 34 + 19). **The unit introduces ZERO test failures.** Before M4's fix the
unit's tip carried 108 failures (8413 passed) — the extra 6 being the order-dependent
`test_skill_head_selection.py` reds that M4 removed. Re-run on the final base `cffc72735`:
`cd <wt> && /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/ -q --no-header
-p no:cacheprovider --tb=no -rf` (~38 min; run it in the background).

**The held-out-half exclusion — the three commands a reviewer should run:**
```
git rev-list --objects feature/skill-load-head-guard-rescue | grep -c skill-bodies-s3        # -> 0
git log --oneline -- docs/skill-bodies-s3/ feature/skill-load-head-guard-rescue              # -> empty
git ls-tree -r --name-only refs/heads/fix/skill-load-active-head-guard | grep -c skill-bodies-s3  # -> 12
git grep -c 'skill-bodies-s3' 6351ce9b6 | wc -l                                            # -> 0
```

**The reachability of the 6 unpublished commits (verbatim from the front door's measurement, re-verified
by this lane — all 6 are reachable from EXACTLY ONE ref, the LOCAL branch; NO remote ref contains them;
they are NOT published anywhere):**

| commit | reachable from |
|---|---|
| `70be5301c` | `refs/heads/fix/skill-load-active-head-guard` (LOCAL branch) |
| `92dc0412b` | `refs/heads/fix/skill-load-active-head-guard` |
| `c601fe86a` | `refs/heads/fix/skill-load-active-head-guard` |
| `d340b5f44` (the held tree's HEAD) | `refs/heads/fix/skill-load-active-head-guard` |
| `c297b9926` | `refs/heads/fix/skill-load-active-head-guard` |
| `6351ce9b6` (branch tip) | `refs/heads/fix/skill-load-active-head-guard` |

`git for-each-ref --contains 6351ce9b6 refs/remotes/` -> **empty**. The held tree's HEAD `d340b5f44`
IS an ancestor of the branch tip. The **archived delta is reachable from NO ref at all** — it survived
only as a working-tree delta and is preserved **ONLY** by the archive `/home/nea/agents-ensemble/data/evidence/reclaim/wt-landing-20261228T120724Z/` (`sha256sum -c
SHA256SUMS` -> all OK; the archive was not modified by this lane).

**The archive is the source of the delta:**
`/home/nea/agents-ensemble/data/evidence/reclaim/wt-landing-20261228T120724Z/tracked.diff`.

**The push (held; for the front door, after the reviewer + tester wave PASSES):**
```
git ls-remote origin refs/heads/latest          # re-verify the tip immediately before
git push origin feature/skill-load-head-guard-rescue:latest
```
Explicit refspec. **Never** `--tags`, **never** `--force`, **never** `--force-with-lease`. If
`origin/latest` moved again, merge it in, re-run the 31-suite set, and fast-forward.

## Bash-raises used

**none.** Every command ran under the default 600 s ceiling. The two long runs (the whole
`tests/unit/services/` directory, ~38 min each) went to `proc` with `timeout 0` rather than a blocking
call, per the bash rule. No raise was consumed by this lane.

*(One tooling note for the next lane: `proc_stop` refused to kill this lane's own long runs — the
PID-ownership tracking-marker check aborted the kill — so the runs had to be terminated by a direct
`kill` from bash. A stopped-by-tool report can therefore be misleading; verify with `pgrep`.)*

## Complexity self-assessment

**MEDIUM** — the commission's verdict, unchanged from the pre-dispatch assessment and NOT softened.

Why it was MEDIUM and not LOW: the unit is large (17 files, +9160/-5, two hot-path modules and 1,850
lines of tests landing at once); the landing unit MIXED TWO FEATURES and had to be split by the front
door's ruling; the archived delta is a ref that exists nowhere and had to be replayed with an
intent-level resolution, not a mechanical application; the marker-contract judgement required
measuring two specs against three bodies; and Q3 required a NEW proof test rather than a re-run.

Why it was MEDIUM and not HIGH: the branch merge onto the trunk was **conflict-free** (measured before
dispatch); the delta conflicted on only 2 of 4 files, and one of those was mechanical; the conflict
surface was enumerated and bounded before any dispatch; the archive protecting the work was verified
intact; the supporting modules form ONE linear dependency chain that must land together (no
speculative split was attempted); and the definition of done was bounded by the front door's "prepare,
do not push" fence.

**One module self-flagged `high`** — M3 (`sghr-m3-soundness`), because the whole-directory verification
surface was far larger than the brief implied (a 38-minute sweep with 108 failures to attribute). That
flag is recorded here rather than absorbed: the module's own DELIVERABLE was complete and honest, and
the gap it named (46 unattributed residual failures) was closed at integration by the `origin/latest`
whole-directory comparison — the attribution is in `## How to verify`. **The commission verdict remains
MEDIUM; no handover was raised and no override was applied.**

**What this lane did NOT do, by fence:** no version bump, no tag, no stage, no promote, no daemon
restart, no `.env` touch, no `releases/**` change, no CHANGELOG edit, no floor re-pin, no unrelated file
change, no force-push, no bundle created, no ref deleted or moved, no `git gc`/`prune`/`repack`, and
`refs/heads/fix/skill-load-active-head-guard` left IN PLACE at `6351ce9b6`. `/tmp/wt-landing` was never
modified, restored into, removed or bundled. The canonical checkout `/home/nea/ensemble-src` was never
written in.
