# ram-gate-reservation — DEFERRED followups (operator-mandated, NOT this release)

Scope: items reviewed and ACCEPTED-AS-DEFERRED at the convergence pass on
`fix/ram-gate-reservation` @ `777f42d1e` (+ convergence commit). Each row: what /
where (file:line at the convergence tip, re-verified where marked ✓) / one-line
fix. **Do NOT fix in this release.** 12 Medium + 18 Low + 2 tester residuals (32 rows; 4 added 2026-12-11 — RECONSTRUCTION from fc1a077fc; L6 closed by sonic/mod-ram-guard-truth).

Anchors re-verified against the convergence tip on 2026-12-11; drift corrections
are marked **(drift-corrected)** with the HEAD value.

## Medium (12)

- **M3 — duplicated release helper.** `daemon/tools/bash.py:1025-1041`
  (`_release_grant_best_effort`) vs the inline copy at `bash.py:1250-1258`, and
  `daemon/tools/proc_tools.py:351-369` vs `proc_tools.py:554-561` ✓ — four
  near-identical best-effort release blocks across the two lanes.
  Fix: hoist one shared `release_grant_best_effort(surface, reservation_id)`
  helper (e.g. into `ram_guard/support.py`) and call it from all four sites.
- **M4 — `BudgetLedger.admit` ~240 lines.** `daemon/services/ram_guard/budget.py:488-729` ✓.
  Fix: extract the refusal-construction arms into a `_build_refusal(...)` helper
  (the snapshot + `AdmissionResult(admitted=False, ...)` shapes repeat ~5×).
- **M5 — three overlapping release methods need docstring distinction.**
  `BudgetLedger.release_grant` (`budget.py:730`), `RamGuard.release_reservation`
  (`guard.py:1264`), `RamGuard.release_grant` (`guard.py:1302`) +
  `RamGuard._release_reservation_once` (`guard.py:1204`) ✓ — the four
  release-shaped entries differ only in docstring nuance.
  Fix: one cross-reference block ("who calls whom, which id, at-most-once") in
  each docstring instead of four independent narrations.
- **M6 — `REASON_BUDGET_INCONSISTENT` provenance mismatch.** Declared in
  `daemon/services/ram_guard/reasons.py:214` (`__all__`) but DEFINED in
  `daemon/services/ram_guard/budget.py:102` ✓ — `from .reasons import
  REASON_BUDGET_INCONSISTENT` is a latent AttributeError; also missing from
  `PRE_SPAWN_REFUSAL_REASONS` (`daemon/services/ram_guard/errors.py:336-341`) ✓
  even though the convergence H2 fix now emits it as an admit-leg refusal reason.
  Fix: define it in `reasons.py` (budget re-exports) and add
  `"budget-inconsistent"` to `PRE_SPAWN_REFUSAL_REASONS`.
- **M7 — duplicated in-flight TTL sweep.** The admit-time sweep at
  `daemon/services/ram_guard/budget.py:574-585` (inside `admit`) duplicates
  `_expire_inflight` (`budget.py:808`) as driven by `reconcile`
  (`budget.py:759`) ✓ — two expiry engines over one in-flight map.
  Fix: make the admit path call `reconcile(view, now=stamp)` (or factor
  `_expire_inflight` out of both) so the TTL rules live in ONE place.
- **M8 — `_budget_int`/`_budget_str` unguarded conversion.**
  `daemon/services/ram_guard/errors.py:179-197` ✓ — `int(value)` / `str(value)`
  raise on a malformed budget block (e.g. a dict-shaped value), defeating the
  "None/missing ⇒ default" contract.
  Fix: wrap the conversion (`except (TypeError, ValueError)` ⇒ default) or use
  a try/int coercion helper.
- **M9 — runbook counter census stale.** `docs/runbooks/ram-guard-and-unit-bounds.md:414`
  (C.3 heading "**20 keys**") vs the actual 21-key `COUNTER_KEYS`
  (`daemon/services/ram_guard/guard.py:156-183`, `ram_budget_inflight_reclaimed`
  appended at `guard.py:182` ✓); the C.3 code block (`:421-427`) omits the key.
  Fix: bump C.3 to 21 keys and append `ram_budget_inflight_reclaimed` to the
  block (the pin `test_counter_set_is_the_exact_ordered_set` already pins 21).
- **M10 — `registry_view` parameters untyped.** (drift-corrected — dispatch
  cited budget.py:445/494/756/844/875; at the convergence tip the params are)
  `budget.py:448` (`reservation_papers`), `:497` (`admit` default), `:759`
  (`reconcile`), `:847` (`fleet_measured_unmeasured_bytes`), `:878`
  (`_rederive_lanes`) ✓. Fix: a shared `Iterable[ExecutionView]`-shaped protocol
  alias on all five signatures.
- **M11 — `errors.__all__` gaps.** `CEILING_SOURCE_FLEET_BUDGET`
  (`errors.py:147`), `CONTAINMENT_NONE` (`errors.py:152`), the
  `BUDGET_KIND_*` triple + `BUDGET_KINDS` (`errors.py:158-167`) ✓ are defined
  but absent from `errors.__all__` (`errors.py:602-624`) ✓ — `import *`
  consumers silently miss them.
  Fix: append the six names to `__all__` (order-preserving).
- **M12 — cross-test-module import.**
  `tests/unit/services/test_ram_guard_reservation_leaks.py:266-268` imports
  `_ViewRecord` from `test_ram_guard_reservation_ledger` ✓ (a private helper of
  another module — fragile to that file's refactors).
  Fix: move `_ViewRecord` into `tests/unit/services/ram_guard_fixtures.py` (or a
  shared `ram_guard_lane_doubles.py` home) and import from there.
- **M13 — `test_ram_guard_reservation_leaks.py` size.** 1,060 lines / 43 nodes
  at the convergence tip ✓ (11 classes) — approaching the monolith-gate zone.
  Fix: split by concern (register shapes / TTL / reconciliation / chokepoint /
  OFF short-circuits / proc lane) into sibling modules when the next feature
  touches the file (not a drive-by split).

- **B1-fc1 — the reconcile-fence WARNING is neither LATCHED nor COUNTED.**
  `daemon/services/ram_guard/guard.py:1046-1053` (`_reconcile_budget`'s except
  block) ✓, tick call site `guard.py:1434` ✓, and the absent counter key in
  `COUNTER_KEYS` (`guard.py:155-183`) ✓. What: the fence logs
  `logger.warning("ram-guard: budget reconciliation failed ...")` on EVERY call
  and the tick calls it every tick ⇒ a persistent fault logs one line per
  second, unbounded (no warn-once / rate-limit latch); and no `COUNTER_KEYS`
  entry exists ⇒ `health()`'s heartbeat (HEARTBEAT_KEYS + COUNTER_KEYS) cannot
  show that the ledger's read-side is degraded — the only signal is a log
  line. Fix: append a counter key, latch the warning, bump the counter at the
  fence. **(RECONSTRUCTION — the leader's verbatim report was not relayed to
  this lane; reconstructed from fc1a077fcfca937db9f96cf3cba80337c3953254 +
  the leader's hints)** Status: NOT deferred — being fixed in v0.32.50 by the
  parallel module on branch `sonic/mod-ram-guard-truth` (commit subject unknown
  to this lane); do not fix here.

## Low (18)

- **L1 — function-level time/uuid imports.** `budget.py:519`, `budget.py:773`,
  `errors.py:384` (`import time` / `import time as _time`) ✓ — hoist to module
  imports (they run on hot paths; the deferral was a cold-start micro-opt).
- **L2 — `PreparedSpawn` duplicate paper fields.** `spawn.py:758`
  (`reserved_bytes`) + `spawn.py:767` (`reservation_bytes`) ✓ — two names for
  one number (the outcome's provisional paper; both set from
  `outcome.reserved_bytes` at `spawn.py:1021`).
  Fix: deprecate `reserved_bytes` → keep `reservation_bytes` only.
- **L3 — `reserved_bytes` vs `reservation_bytes` naming split.**
  `LaneView.reserved_bytes` (`snapshot.py:105-110`) vs
  `ExecutionView.reservation_bytes` (`snapshot.py:76`) ✓ — one lane-scope, one
  execution-scope, indistinguishable by name.
  Fix: rename the lane-scope field to `lane_reserved_bytes` (or document the
  scope split at both definitions).
- **L4 — `release_reservation` unused params.** `guard.py:1264-1271` ✓ —
  `lane_key` / `reserved_bytes` are accepted for call-site compatibility and
  never read (the release is by `reservation_id` only).
  Fix: keep as `**_compat` kwargs or drop after the last legacy caller migrates.
- **L5 — empty-id release is a silent no-op.** `budget.py:735-739`
  (`release_grant`: `if not rid: return False`) ✓ — a caller passing `""` gets
  `False` with no signal that the id was NEVER valid vs already-released.
  Fix: log a WARNING (or a dedicated return code) for the empty-id arm.
- **L6 — refusal `budget_kind` can fall outside the closed triple.**
  `budget.py:718` (admitted snapshot carries `""`) vs the closed
  `BUDGET_KINDS` triple `errors.py:158-167` ✓ — a refusal envelope builder
  (`errors.py:289` hardcodes `BUDGET_KIND_MEASURED`) can emit a kind the
  record's own budget block does not carry.
  Fix: read the kind from the record's budget block (`_budget_str`) and clamp
  to `BUDGET_KINDS`.
  Status (2026-12-11): partially closed by sonic/mod-ram-guard-truth @ f360e371c —
  the budget.py:718 admitted-snapshot half now carries BUDGET_KIND_PROJECTION; the
  errors.py:289 hardcode half stays open.
- **L7 — layered falsy fallbacks can relabel an unknown refusal.**
  `spawn.py:948` (`reason=outcome.reason or REASON_BUDGET_EXHAUSTED`),
  `bash.py:1690` (`prepared.reason or "refused"`), `proc_tools.py:1866`
  (`prepared.reason or "refused"`) ✓ — a `None`/`""` reason is silently
  relabeled to a DIFFERENT typed refusal.
  Fix: fail loud (assert / log-and-propagate `""`) instead of substituting a
  neighboring reason.
- **L8 — release-RAISES path unpinned.** The new chokepoint suite
  (`TestTheReconcileChokepointFence`, `test_ram_guard_reservation_leaks.py`)
  pins reconcile-raises on the admit/tick/release_grant legs but NOT a
  `BudgetLedger.release_grant` raising inside the guard's release paths.
  Fix: one mutation-proven pin (stub `_budget.release_grant` to raise ⇒ the
  lane's finally still completes).
- **L9 — pre-existing unused imports in touched files.** Ruff F401-clean at the
  convergence tip on the three files this lane touched (`budget.py`,
  `guard.py`, `test_ram_guard_reservation_leaks.py`); the residual unused
  imports the review flagged live in files NOT touched here.
  Fix: one `ruff check --select F401 --fix` sweep in a hygiene lane.
- **L10 — import grouping in `test_ram_guard_reservation_leaks.py`.**
  `:27-40` ✓ — `import time` / `import pytest` / `import importlib` then the
  `bash_mod` import_module shim then daemon imports: three groupings
  interleaved.
  Fix: stdlib / third-party / first-party blocks (the `bash_mod` shim carries a
  comment — keep it adjacent to the daemon imports).
- **L11 — string-quoted annotation.** `budget.py:847`
  (`-> "tuple[int, int]"`) ✓ — quoted where `from __future__ import
  annotations` (file head) already makes it bare-safe.
  Fix: drop the quotes.
- **L12 — repeated guard-construction blocks in tests.** 9 inline
  `make_guard(tmp_path, platform="linux", daemon_footprint=_FixedFootprint(256 * MIB))`
  constructions in `test_ram_guard_reservation_leaks.py` ✓ (dispatch said
  seven — drift-corrected to 9).
  Fix: a module-level fixture (e.g. `default_guard`) when M13's split lands.
- **L13 — three `reserve*` knobs, three meanings.** `daemon/config.py:1482-1502`
  + `:1568-1572` + `:1586-1589` ✓ — `fleet_reserve_bytes` (R, the fleet safety
  reserve), `reserve_margin_bytes` (M, the per-sample growth margin),
  `reserve_cap_bytes` (RC, the per-execution ledger cap) share a name prefix.
  Fix: rename to `fleet_reserve_bytes` / `growth_margin_bytes` /
  `execution_paper_cap_bytes` (env aliases preserved one release).
- **L14 — admission-gate OFF value case-insensitivity under-documented.**
  `daemon/config.py:1594-1600` (`_empty_admission_gate_is_on`) +
  `:1826-1836` (field description "OFF values 0/false/no/off") ✓ — pydantic v2
  also accepts `OFF`/`False`/`FALSE`/`No` (case-insensitive coercion) and the
  docs say nothing about it.
  Fix: one doc sentence ("coercion is case-insensitive; empty string binds ON").
- **L15 — PACKS row over-claims the PG_TEST_* scrub.**
  `.agents/tester/PACKS.md:6547` claims a per-variable unset of
  `POSTGRES_* + DATABASE_URL* + PG_TEST_*`, but
  `test/packs/ram_guard_reservation_unit_test.sh:65-66` unsets only
  `PG_TEST_USER`/`PG_TEST_PASSWORD` (not the whole PG_TEST_* family) ✓.
  Fix: either narrow the PACKS wording to the two variables or widen the
  script's unset to the full PG_TEST_* set.

- **B2-fc1 — the lane-view docstring does not say the view can OVER-REPORT.**
  `daemon/services/ram_guard/budget.py:204-215` (`_LaneState` docstring) ✓.
  What: after the H1 reword, the docstring states that `reconcile()` is
  authoritative and that `release_grant` applies "a best-effort read-side
  decrement ... so the lane view stays roughly accurate" — it never states
  that between ticks the lane view can REPORT MORE PAPER THAN THE LANE HOLDS,
  so an operator can read the lane view and conclude the fleet is over budget
  when it is not (or under-report when it is not). Mechanics measured:
  `BudgetLedger.release_grant` (`budget.py:730-757`) subtracts the in-flight
  provisional paper `min(F, ceiling)` from the lane, skipped when the lane is
  missing or `lane.unknown` (⇒ OVER-report: the entry is gone but its paper
  stays counted until the next tick re-derives); a record's derived paper grows
  with measured usage + margin (`budget.py:224-250` `_paper_of`) between ticks
  while the view is only re-derived at reconcile (⇒ the view LAGS BELOW the
  next tick's derivation ⇒ under-report). An over-applied decrement would
  under-report, but the pop-before-decrement guard (`release_grant` returns
  False once the entry is absent) makes that cause unreachable in the current
  mechanics. Fix: one sentence in the `_LaneState` docstring naming the
  direction and the causes. **(RECONSTRUCTION — the leader's verbatim report
  was not relayed to this lane; reconstructed from
  fc1a077fcfca937db9f96cf3cba80337c3953254 + the leader's hints)**

- **B1-delta — the unified fence WARNING lost its leg-specific disposition.**
  `daemon/services/ram_guard/guard.py:1046-1053` (chokepoint warning) ✓ vs the
  pre-H2 tick string removed by fc1a077fc (`"...; the heartbeat stamp and the
  measurement tick are unaffected"`) ✓; three callers with three dispositions:
  ADMIT leg `guard.py:886-907` (typed fail-closed refusal `budget-inconsistent`),
  TICK leg `guard.py:1434` (degrades only the observer), RELEASE leg
  `guard.py:1289-1302` (`release_grant`, the None return is discarded). What:
  one generic string now covers three dispositions; on the admit leg "the
  ledger's read-side is degraded" understates a fail-closed refusal. Fix: log
  the leg's own disposition at the CALL SITE (or pass the leg to the
  chokepoint), keeping the chokepoint's message leg-neutral. (DEFERRED — not
  fixed in this release.) **(RECONSTRUCTION — the leader's verbatim report was
  not relayed to this lane; reconstructed from
  fc1a077fcfca937db9f96cf3cba80337c3953254 + the leader's hints)**

- **N1 — the chokepoint's docstring does not document its new `None` return.**
  `daemon/services/ram_guard/guard.py:1015-1034` (`_reconcile_budget` docstring)
  ✓ (re-measured; method body runs to :1045). What: the docstring describes
  ONLY the success return ("The RETURN is the reclaims surfaced ONCE...") and
  never says the method now returns `Optional[int]` where `None` means "the
  reconcile FAILED" — the very signal the admit leg branches on
  (`guard.py:886`). A caller reading the docstring cannot tell `None`
  (failure) from `0` (no reclaims). Fix: document the `Optional[int]` return
  and the `None` = failure meaning. (DEFERRED — not fixed in this release.)
  **(RECONSTRUCTION — the leader's verbatim report was not relayed to this
  lane; reconstructed from fc1a077fcfca937db9f96cf3cba80337c3953254 + the
  leader's hints)**

## Tester residuals (2, carried from the tester's verification record)

- **F3 残余 — stale audit pins (BASE_SHA / LANE_BASE re-anchor).** The metrics
  adjudication pins stay red on PRE-EXISTING stale-anchor bulk:
  `tests/unit/metrics/test_metrics_family_adjudication.py:74` (`LANE_BASE =
  "0b5624dc9…"`) and `:691` ("MEASURED at HEAD 0b02931b7") ✓ — the constants
  predate the lane's history-clone re-anchoring (F3's allowlist rows were
  closed in Phase 3; the SHA constants were not re-anchored).
  Fix: re-anchor `LANE_BASE` (and the measured-at-HEAD constants) to the
  lane's current true base in a pins-hygiene lane, then re-run the
  adjudication suite and re-record the red-set delta.
- **O1 — darwin volatile-path fail-open in the publisher.**
  `daemon/services/ram_guard/publisher.py:140-158` (`volatile_path_reason`) ✓ —
  when the tmpfs probe is unavailable (darwin), only the `/tmp` +
  `gettempdir()` root rules apply and a probe failure WARNs without failing
  the path (pre-existing, untouched by Phase 3; the tester's record carries it
  as O1).
  Fix: add the darwin per-user volatile roots (`$TMPDIR`, `/var/folders/…`) to
  `tmp_roots` — or fail-closed when the probe is unavailable on darwin.

---
Convergence pass context: H1 (docstring/code alignment, zero behavior change)
and H2 (reconcile fence moved to the single `_reconcile_budget` chokepoint;
admit leg ⇒ typed `budget-inconsistent` refusal; tick leg ⇒ completes without a
missed sample; release legs ⇒ swallow + WARNING) were FIXED in the convergence
commit; everything on this page is explicitly OUT of that release.
