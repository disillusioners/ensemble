# HANDOFF — disk-watchdog rule-3 in-flight census: liveness extension + kind durability

- Commission: disk-watchdog in-flight census liveness + kind durability fix (CODE-ONLY, no release).
- Base (pinned by the commission): `origin/latest` = `e42b189fed60d2a3ef465ab06fad11683168726a`.
- **Integration branch: `fix/watchdog-census-liveness`** — the merged code tip is `139d5961e3d710b78526c1237ac7113c55d36137`; the HANDOFF commit sits directly on top of it (it adds only this file). The merged result is landed HERE (not as three floating module branches). Pushed as `git push origin fix/watchdog-census-liveness` ONLY — no `origin/latest`, no tag.
- Module branches (merge order, each `merge --no-ff`, disjoint files, zero conflicts):
  1. `fix/watchdog-census-liveness-m1` @ `92fa6a82c` → merge `e703ee7d9`
  2. `fix/watchdog-census-liveness-m2` @ `07183cffd` → merge `940f7532c`
  3. `fix/watchdog-census-liveness-m3` @ `5eb67201a` → merge `139d5961e`
- Evidence-only branch (NEVER merged, kept only as the mutation-proof record): `verify/census-mutation-proof` @ `139d5961e`.
- Fence honoured: NO merge to `origin/latest`, NO tag, NO release cut, NO promote, NO stage, NO daemon restart, NO env/DB change, NO migration, NO tree deleted or moved.
- **Base movement (stated plainly):** `origin/latest` advanced 8 commits during the lane (`e42b189f` → `1e24a5f87`). It touched NONE of the three files in this fix; the pinned base is an ancestor of `origin/latest`, so a forward merge is conflict-free. The branch was deliberately NOT merged forward: the commission pinned `e42b189fe` and the leader owns the v0.33.17 coordination.

## Files touched across modules

### m1 — census-storage-liveness (slot 1) — `daemon/services/disk_watchdog/storage.py`
- `CensusCarrier` gains ONE new optional field, appended LAST: `kind_hint: str | None = None` (defaulted — every existing construction and fixture stays valid, positional or keyword).
- `_live_instance_statuses()` (NEW) — the raw `instances.status` spellings that mean "the mission is live", DERIVED from `daemon.services.work_status._STATUS_CANONICAL_MAP` (the map keys whose canonical value is `"processing"`). Measured result: `('idle','queued','running','waiting','waiting_children')`. Never hand-written — a new alias in the map flows in automatically. `paused` → `"paused"`, so it is NOT live (residual below).
- `_lane_id_from_child_source()` (NEW) — resolves the lane instance id a consumed child dispatch belongs to (`internal_agent:<lane uuid>`, with an exact-string fallback for a non-uuid lane id).
- `census_live_kind_rows(engine, limit=500)` — signature and return type UNCHANGED. Now reads THREE bounded populations plus a conditional probe:
  1. receipt-alive (UNCHANGED): `job_queue_items` where `admission_state IN ('queued','active')` and not soft-deleted;
  2. **liveness-extended (NEW)**: `job_queue_items` where `admission_state IN ('done','dead')`, not soft-deleted, `instance_id IS NOT NULL`, INNER JOIN `instances`, `Instance.status IN <derived live set>` — the filter is IN THE SAME QUERY and the bound (`.limit(limit)`) is applied AFTER it, so the bounded set is live lanes, never "the N most recent terminal rows";
  3. live `message_queue` (UNCHANGED): `status IN MQ_LIVE_STATUSES`;
  4. the **conditional consumed-child probe**: `message_queue` rows whose `source = 'internal_agent:<lane id>'`, status NOT IN `MQ_LIVE_STATUSES`, content LIKE `'%kind=%'` (a DB-side NARROWING pre-filter), ordered `enqueued_at ASC` (the EARLIEST kinded child supplies the kind), bounded by `limit`. Runs ONLY when a lane has neither an own token nor a live kinded child. The resolved kind is attached to the LANE's carrier as `kind_hint`; **the consumed children are NEVER returned as carriers**.

### m2 — census-classifier-kind-hint (slot 2) — `daemon/services/disk_watchdog/fences.py`
- `_carried_kind_hint()` (NEW) — reads the hint with `getattr(carrier, "kind_hint", None)` (a carrier built before the field existed classifies EXACTLY as before and cannot raise). Accepts a hint ONLY if it IS a bare kind token per the frozen grammar: `_KIND_TOKEN_RE.fullmatch("kind=" + hint)` must match; the hint is used UNMODIFIED (no strip, no `kind=` prefix reduction, no verbatim fallback). Anything else → `None` and the lane stays UNNAMED.
- `classify_census_carriers()` — the LANE kind precedence is now, in order: (1) the lane's OWN token, (2) a LIVE kinded child's token (existing rule 2; `inherited_from` still points at that child), (3) the carried-forward `kind_hint` (LOWEST). The counting loops, mirrored-dispatch de-duplication, child attribution, `extract_kind_token`, `_KIND_TOKEN_RE`, `_TRAILING_META_RE` and the `CensusClassification` shape are UNCHANGED.

### m3 — census-liveness-kind-tests (slot 3) — `tests/unit/services/disk_watchdog/test_census_carriers.py`
- 10 new test functions / 13 parametrised cases, appended only (no existing test altered):
  `test_terminal_receipt_live_instance_counted_as_inflight` (a) ·
  `test_terminal_receipt_dead_instance_not_counted[completed|terminated]` (b) ·
  `test_kind_filtering_preserved_two_lanes` (c) ·
  `test_classification_raises_still_degraded` (d) ·
  `test_measured_case_consumed_child_carries_kind` (e1) ·
  `test_measured_case_terminal_live_carryforward` (e2) ·
  `test_measured_case_terminal_dead_not_counted` (e3) ·
  `test_backstop_shape_a_consumed_receipt_lane_is_still_named` ·
  `test_backstop_shape_a_same_lane_with_dead_instance_is_not_counted` ·
  `test_consumed_child_nonfinal_token_does_not_name_lane[mid-text|backticked|amendment-final]`

### Integration
- `.agents/shared/planning/sonic-team/watchdog-census-liveness/HANDOFF.md` (this file) — the ONLY file this lane authored outside the three module diffs.
- Integration diff vs base: 3 files, 829 insertions, 7 deletions.

## What changed

**The defect (measured on the live DB 2027-01-02, read-only).** The disk watchdog's rule-3 in-flight census read `counts == {}` — "no lane" — repeatedly while a LIVE reclaim lane ran. The commission's framing was that the lane's job row terminalised; the MEASURED truth is that the row was still `admission_state='active'` and the **KIND died, not the receipt**: the only kind-bearing carrier was a CHILD `message_queue` row whose final non-empty line was exactly `kind=disk-cleanup`, and that row went CONSUMED at ~08:01:49Z — the exact moment the census turned `{}`. The lane's own commission carried NO `kind=` token at all (the lane's own final report confirms: "the reclaimed tree list." — no token).

**Half 1 — LIVENESS.** A `job_queue_items` row whose `admission_state` is already TERMINAL (`done`/`dead`) but whose linked `instances` row is still LIVE is now read as a live carrier. The liveness test is the daemon's own canonical mission vocabulary ("instance liveness IS mission liveness"), derived from `_STATUS_CANONICAL_MAP` — no parallel status list exists. The filter rides in the SAME SQL query (INNER JOIN `instances`) and the bound is applied AFTER it, so a busy queue cannot push a live lane out of the window. The receipt-alive population is UNCHANGED.

**Half 2 — KIND DURABILITY (the half that fixes the measured incident).** A lane whose own message carries no `kind=` token, and whose kind-bearing child dispatch was already CONSUMED, is now still NAMEABLE: the storage read resolves the lane's kind from its consumed children — applying the SAME frozen grammar (`extract_kind_token`) to the CHILD CARRIER'S OWN FINAL NON-EMPTY LINE, taking the EARLIEST kinded child — and attaches it to the LANE's carrier as `kind_hint`. The classifier consumes it at LOWEST precedence (own token → live kinded child → hint). The consumed child is a NAME SOURCE ONLY and is never a countable carrier (otherwise a consumed `worktree-reclaim` child would look like a LIVE `worktree-reclaim` lane). The carried kind NAMES the lane and nothing more: no new lane, no extra count, `inherited_from` untouched.

**FRAMING — this is THE MISSING FENCE, not "load-bearing hardening".** Rule 3 AND rule 6 are BOTH blind to a dispatched reclaim lane whose commission carried no token: `latest_reclaim_lane_anchor` requires `admission_state IN ('done','dead')` AND `message LIKE '%kind=%'`, and the watchdog's own anchor table's newest row is 2026-12-25 because an ari-dispatched lane writes no anchor. Rule 6 was NOT touched (the commission forbids altering any gate) — so its blindness is reported, not fixed (see Known risks).

**RELEASE NOTE (what this changes and what it needs).** This change makes the disk watchdog's rule-3 in-flight census able to SEE a lane whose dispatch receipt has closed while its mission keeps working, and to NAME a lane whose `kind=` token rode a child dispatch that was later consumed. Before it, the census could read "no lane" while a reclaim lane was running, and could not count a lane whose receipt was gone. It needs: (a) the merged branch `fix/watchdog-census-liveness` (`139d5961e`) landing on `latest`, (b) no migration, no schema change, no new dependency and no config/env change — the read is query-only over the daemon's existing engine, and (c) nothing else: no gate, no mode, no anchor window, no streak cap, no evaluator, no executor path was altered. The release owner writes the CHANGELOG entry.

## What is UNTESTED

- **NOT exercised against the live PostgreSQL database or the running daemon.** Every leg ran on the in-memory SQLite fixture (the daemon's own repositories + models, the same engine shape production uses). The `instances` INNER JOIN, the `content LIKE '%kind=%'` narrowing pre-filter and the `NOT IN` consumed-status predicate have NOT been run on PostgreSQL — no query plan, no row-count, no latency measurement.
- **The double-carrier shape (one instance holding BOTH a live receipt and a terminal receipt) has NO committed test.** No fixture in the suite exercises it.
- **The `paused` case has NO test and no support** (see Known risks).
- **The precedence conflict is pinned only at the classifier layer.** The own-token-beats-hint and live-child-beats-hint legs were closed by an AD-HOC check (3/3 PASS, no file, not a committed test); in real reads the conflict is prevented by a storage-side precondition (a hint is attached only when the own token and live kinded child are both absent) rather than by a committed test.
- **A lane whose kind is nameable NOWHERE** (no own token, no live kinded child, no consumed kinded child) stays unnamed and therefore uncounted — pre-existing behaviour, no dedicated test.
- **Rule 6 blindness is NOT tested and NOT fixed** — by design (gate changes forbidden).
- **Pre-existing failures not investigated**: 3 failures in `tests/unit/services/disk_watchdog/` (operator-override / work-due mint sample-stamp pins) and 40 in the three host-facts/sweep suites. Both sets are byte-identical on the pristine base `e42b189f` and were re-measured identical on the merged tree — they are baseline, not caused by this change, and out of scope.

## Known risks

- **SETTLED MESSAGE-MIRROR ROWS now enter the liveness-extended population (UNMEASURED — the top risk).** `job_type='message'` rows settle to `admission_state='done'` while their instance is still live (the Fix-B shape). Such a row is a transport receipt, not a lane, but it now satisfies the liveness-extended predicate. Two consequences: (i) one instance holding both a live job row and a terminal mirror row yields TWO carriers, so `census.counts` can show 2 for one mission; (ii) the `limit=500` newest-first bound on the liveness-extended population can be crowded by mirror rows, which could in principle push a live lane out of the window. The direction of (i) is fail-closed (more suppression, never less); (ii) is the only fail-open corner this change touches. A `job_type` carve-out was NOT added: the commission specifies "a job row", the leader's addendum states the design does not change, the base census already counts per job row rather than per instance, and the measured lane's own `job_type` is unknown — excluding `'message'` could break half 1 for the incident being fixed. **Not measured** (this lane did not open a prod connection). Reviewer SQL, read-only, re-runnable:
  `SELECT job_type, count(*) FROM job_queue_items j JOIN instances i ON i.instance_id = j.instance_id WHERE j.admission_state IN ('done','dead') AND j.deleted_at IS NULL AND i.status IN ('idle','queued','running','waiting','waiting_children') GROUP BY job_type;`
- **Rule 6 is still blind** to a tokenless-commission lane (reported, NOT fixed — gates are out of scope). `latest_reclaim_lane_anchor` requires a token on the lane's own row, and the anchor table's newest row is 2026-12-25. Until a dispatch site stamps `kind=` on the commission itself, rule 6 can be sidestepped by any ari-dispatched lane. The commission explicitly forbade touching `actuation.py` or any gate.
- **The void-streak lift residual (a SEPARATE defect, not this lane's):** the streak does not lift even after a productive lane reclaimed 4.33 GB, because a lane dispatched OUTSIDE the actuation path cannot settle into `lane_state`. Left alone, as instructed.
- **The consecutive-void cap is NOT at risk and is NOT touched.** It is daemon-side (`fences.py:1050`, refusal string `:~1105`, gate order `:~1125-1130`), confirmed twice — by source and by the running daemon's own 09:00Z refusal ("consecutive-void cap: 3 consecutive unknown lanes for host:/ — dispatch STOPPED"). It covers auto / auto-critical / timer; only `manual` skips it. `origin/latest` additionally surfaces `void_streak_cap` / `void_streak_cap_engaged` in the status view.
- **The `paused` residual:** `paused` canonicalises to `"paused"`, not `"processing"`, so a paused instance's terminal receipt is NOT counted as a live lane — the census reads "no lane" for a paused mission. Documented, unchanged by this fix.
- **The LIKE pre-filter:** `content LIKE '%kind=%'` narrows the consumed-child probe rows at the DB. It can never EXCLUDE a grammar-valid carrier (a valid carrier's final line IS `kind=<token>`, so the text contains `kind=`), and it can never ADMIT a wrong kind (every admitted row is still resolved by `extract_kind_token`). But it IS a text scan in the query — it bounds the probe in ROWS, and it is not the resolver.
- **A grammar-invalid hint is now SILENT non-suppression** (by design): if a future storage change ever handed over a non-bare kind, the lane would be unnamed rather than failing loudly. Unreachable in practice — the only producer is `extract_kind_token`'s captured group.
- **Query count:** the census read issues 3 SQL statements normally and 4 when the conditional consumed-child probe fires (the probe reads 0 extra rows when it does not run). The commission's "at most three" holds only in the common case.
- **Base movement:** see the header — the branch sits on the pinned base, 8 commits behind `origin/latest`, conflict-free for this fix's files.
- **Pre-existing red:** the 3 + 40 baseline failures above (unchanged, not investigated).

## How to verify

On the merged tree (`fix/watchdog-census-liveness` @ `139d5961e`), from the worktree root with
`PY=/home/nea/ensemble-src/.venv/bin/python` and `PYTHONDONTWRITEBYTECODE=1`:

```
# the census behaviour pins — 47 passed (34 pre-existing + 13 new cases)
$PY -m pytest tests/unit/services/disk_watchdog/test_census_carriers.py -q -p no:cacheprovider

# the whole package — 806 passed, 3 failed (the 3 are PRE-EXISTING on base e42b189f)
$PY -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider

# the K4(a) static + behavioural pins and the fence/census-anchor suite
$PY -m pytest tests/unit/services/disk_watchdog/test_k4a_static_pins.py \
    tests/unit/services/disk_watchdog/test_k4a_behavioral_pins.py \
    tests/unit/services/disk_watchdog/test_fences.py \
    tests/unit/services/disk_watchdog/test_census_anchor.py -q -p no:cacheprovider

# the adjacent census-adjacent suites — 40 failed / 139 passed, IDENTICAL on base
$PY -m pytest tests/unit/test_disk_sweep_fence.py \
    tests/unit/test_disk_watchdog_fences_host_facts.py \
    tests/unit/test_disk_sweep_host_facts_parity.py -q -p no:cacheprovider
```

**Mutation proof (evidence, run at `139d5961e` on `verify/census-mutation-proof`):**
- baseline: `test_census_carriers.py` → 47 passed;
- **mutant A** (carry-forward reads a MID-TEXT token — `extract_kind_token(row.content)` replaced by `re.search(r"kind=([a-z][a-z-]*)", row.content)`) → `test_consumed_child_nonfinal_token_does_not_name_lane` RED on ALL THREE parameters, `assert {'disk-cleanup': 1} == {}`;
- **mutant B** (liveness precondition dropped — `Instance.status.in_(_live_instance_statuses())` removed, INNER JOIN kept) → RED on all four dead-instance tests: `test_terminal_receipt_dead_instance_not_counted[completed|terminated]`, `test_measured_case_terminal_dead_not_counted`, `test_backstop_shape_a_same_lane_with_dead_instance_is_not_counted`, all `assert {'disk-cleanup': 1} == {}`;
- both reverted, `git status --porcelain` empty, HEAD unchanged, 47 passed again;
- **precedence seam (ad-hoc, no committed test):** own-token-beats-hint PASS · live-child-beats-hint PASS (`inherited_from` points at the child) · hint-names-lane PASS.

**Census read shape (measured with a SQLAlchemy `before_cursor_execute` listener):** 3 statements normally, 4 when the conditional consumed-child probe fires.

## Bash-raises used

none — every command ran under the 600 s default (longest: the whole-package suite at 87 s, the adjacent suites at 101 s). No raise was needed for the merges or the verification runs.

## Complexity self-assessment

**medium** (the verdict raised at plan-open, before any dispatch; no handover override). Two coupled halves across two source files with one frozen cross-module contract (`CensusCarrier.kind_hint`), plus a test module carrying 13 cases with a required mutation proof. Bounded: query-only, no migration, no schema change, no new dependency, no external service, no gate/mode/cap/evaluator/executor change. Three modules, disjoint files, merged in slot order (m1 → m2 → m3) with ZERO conflicts; a fourth, evidence-only pass (mutation proof) on a throwaway branch that is never merged.
