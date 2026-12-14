# Tidier Review — chat-bound instance lifecycle (craftsmanship pass)

- **Lane:** `feature/chat-bound-instance-lifecycle` @ `55bbe06c2`
- **Worktree:** `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`
- **Iteration:** 001 (first craftsmanship pass on this lane)
- **Scope:** (a) the lane's NEW committed daemon sources — `daemon/services/supersession{,_context,_reconcile,_release,_teardown}.py`, `daemon/repositories/supersession/*`, `daemon/services/turn_start_surfaces.py`, `daemon/services/metrics_query/wiring/w7.py`, `daemon/tools/supersession_census_auth.py`, the migration SQL, and the `/new`-handler additions in `daemon/sources/registry.py`; (b) the uncommitted **fix-pass delta** per `git diff 55bbe06c2` (7 files, +1141/−125).
- **Coverage:** 3 workers dispatched in parallel — `tidier-readable-code`, `tidier-static-hygiene`, `tidier-robustness` — all three reported; no gaps. No tests were run (constraint); findings are static. Load-bearing claims (stale header, duplicate constants, retry cap, unlogged swallows) re-verified against source by the dispatcher.
- **Boundary:** craftsmanship only. Architecture / correctness / security observations are collected under *Deferred to Reviewer* and not scored.
- **Reviewed status:** both prior review rounds are APPROVED; this pass judges quality, not correctness verdicts.

---

## 🔴 HIGH

### Readability — stale module header asserts the fence is not wired
**[High] Readability: "PHASE 1 = NO FENCE" header contradicts shipped, wired code** — `daemon/services/supersession.py:1`, `:62-75`
- **Problem:** The module header still says *"PHASE 1 = NO FENCE, NO BEHAVIOUR CHANGE: nothing in the daemon calls `is_superseded` or `run_supersession_act` yet."* In fact `daemon/sources/registry.py:1860` imports `run_supersession_act` and `:2024` awaits it; G1/G2/G3 gates are wired. The header asserts facts the code disproves.
- **Impact:** This is the single central module of the feature. A reader (or any tool that greps module docstrings) is told the module is inert when it is the live fence. It is the same class of defect as the `BINDING-CHECKED` docstring already caught once in this lane — the header must be trustworthy.
- **Fix:** Rewrite the phase-status paragraph to state the shipped reality (fence wired at G1/G2/G3, `/new` choreography live, reconcile live). If the phase history is worth keeping, move it into a clearly-labelled `## History` section.
- **Verified:** `grep` confirms `:62` text and `registry.py:2024` call site.

---

## 🟡 MEDIUM

### Readability — docstring contract narrower than the code
**[Medium] Readability: "a releaser NEVER swallows a failure — it raises" has documented exceptions** — `daemon/services/supersession_release.py:15` vs `:975-987`, `:181-189`
- **Problem:** The header claims every releaser raises on failure so the resolver records a failed receipt. But `_release_park_tombstone` converts `clear_question_pause_marker(...) is False` into a *returned* failed receipt (`:975-987`), and `_emit_rebound` swallows exceptions by design for metrics (`:181-189`).
- **Impact:** The stated contract is narrower than the code; a future contributor can reasonably rely on "it raises" and miss the False-result branch.
- **Fix:** Qualify the header: "raises on repository/service failure; a releaser that observes a typed `False` result records a failed receipt instead." Keep the metric-swallow carve-out explicit.

### Code Smells — duplicated constants across the family (3 instances)
**[Medium] Code Smells: shared constants redefined per module (drift risk)** — 3 locations
- `SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN` — `supersession.py:791` **and** `supersession_release.py:90` (same literal `"supersede_not_released_rebound_to_other"`).
- `SOURCE_CLASS_CHAT` / `SOURCE_CLASS_MACHINE` — `supersession.py:173-174` **and** `supersession_teardown.py:91-92`.
- `M1_METRIC_NAME` … `M5_METRIC_NAME` — `supersession.py:776-789` **and** `metrics_query/wiring/w7.py:87-91`.
- **Problem:** Each shared closed-vocabulary token has two definitions. The audited receipt / metric name is only correct if both copies stay byte-identical.
- **Impact:** A rename on one side silently splits the closed vocabulary (a receipt token that consumers no longer recognise; a metric that the wiring no longer matches). This is the duplication class the plan itself cares about — but constants, not logic, so Medium (not High) is the right tier.
- **Fix:** Give each constant ONE owner and import it on the other side. Module-level import direction is safe here — `supersession.py` imports `supersession_release`/`teardown`/`w7` only lazily inside functions, so `release`/`teardown`/`w7` may import the constants from `supersession` (or move them to a small shared `_supersession_constants` module). If a module-level import is undesirable, use the function-local import style already present in this pair.
- **Verified:** both definitions confirmed by `grep`.

### Code Smells — twin rebound-receipt helpers not unified
**[Medium] Code Smells: `_rebound_receipt` and `_not_reset_rebound_receipt` are near-identical twins** — `daemon/services/supersession_release.py:193`, `:213`
- **Problem:** Both build a `ReleaseOutcome` with the same `status=RECEIPT_REBOUND`, the same `list_fn`, and `count=0`; they differ only in the `note` verb ("not cancelled" vs "NOT reset"), `release_fn` (`cancel_schedule` vs `apply_scheduler_defer_state`), and `storage` (`instance_mappings` vs `source_configs.config`). The docstring even says "Mirrors `_rebound_receipt` so the audited shape renders the SAME token."
- **Impact:** Any change to the rebound receipt shape (new field, changed `list_fn`) must be made in two places; the two arms can drift while both still "look right".
- **Fix:** One parameterized helper — `_rebound_receipt(source_id, *, action_noun, release_fn, storage)` — with two thin call-site wrappers if named call sites help readability. Define the audited shape once.

### Code Smells — typed-except arms duplicate their translate tail
**[Medium] Code Smells: two refusal arms share a translate+return tail** — `daemon/sources/registry.py:1785` (`SupersededBindingRefusal`) and `:1801` (`SupersededTargetRefused`)
- **Problem:** Both arms record an intake failure and conditionally call `_translate_superseded_refusal`; the first always translates and returns, the second translates only when `_refusal_is_chat` is true and otherwise falls through. The translate+return bookkeeping is duplicated.
- **Impact:** The *type distinction* is real and worth keeping (do not collapse the arms), but the shared tail is a drift point if the translation contract changes.
- **Fix:** Extract a tiny `_handle_superseded_refusal(exc, *, translate: bool)` helper, or move the translate+return into `_translate_superseded_refusal` itself, while preserving the type-ordered arms and their distinct fall-through behaviour. **Positive (from robustness worker):** ordering is correct — both typed arms precede the generic `except Exception` (`:1821`); no shadowing.

### Naming/Structure — two shapes for the same receipt concept
**[Medium] Naming/Structure: `ReleaseOutcome` dataclass vs `_normalize_receipt` dict are parallel representations** — `daemon/services/supersession.py:673` vs `daemon/services/supersession_release.py:38`
- **Problem:** Act receipts are `ReleaseOutcome` instances (`list_fn`/`release_fn`/`storage`/`count`/`status`/`note`); the reconcile binding step renders dict receipts via `_normalize_receipt` (`handle`/`storage`/`list_fn`/`release_fn`/`count`/`status`/`at`/`note`). `handle`/`at` appear only in the dict form.
- **Impact:** Cross-referencing a receipt from the act against one from the reconcile requires mental translation; adding a field to "the receipt" risks a one-sided update.
- **Fix:** Prefer one canonical type — extend `ReleaseOutcome` with `handle`/`at` and have `_normalize_receipt` be the documented serialize-only boundary — or, at minimum, document explicitly which shape is the wire form and which is the in-process form.

### Naming/Structure — oversized orchestrator
**[Medium] Naming/Structure: `_supersede_chat_binding` is ~260 lines with five nested closures** — `daemon/sources/registry.py:1838-2099`
- **Problem:** One method owns S3 classify → S4 mint → S5a tombstone/ledger/stamp → S5b-pre forward → S5b teardown → S5c CAS re-point → S6 releases → S7 settle, with five inner `async` helpers (`_forward`, `_teardown`, `_repoint`, `_repoint_with_loser_reread`, `_stamp_opening_context`) capturing outer scope.
- **Impact:** The dependency graph is implicit (closures over outer locals); reading top-to-bottom loses track of what each step consumes. Hard to test in isolation.
- **Fix:** Lift the nested helpers to module level taking explicit parameters (or a dedicated choreography module), leaving `_supersede_chat_binding` as a thin sequencer.

### Error Handling — unlogged swallow: former_status snapshot
**[Medium] Error Handling: advisory `except Exception: pass` with no log** — `daemon/sources/registry.py:1999-2000`
- **Problem:** Reading the predecessor's status row during the release branch is wrapped in `except Exception: pass` (comment: "snapshot is advisory"). No log.
- **Impact:** A DB read failure is invisible; `former_status` silently defaults to `"running"`, so the successor's opening-context block can carry a wrong former status with no trace at all.
- **Fix:** Add `logger.debug("supersession: former_status read failed for %s: %s", predecessor_id, type(exc).__name__)`. Fail-open is fine; fail-silent is the defect.
- **Verified:** `registry.py:1999` confirmed.

### Error Handling — unlogged swallow: settings rows close()
**[Medium] Error Handling: `close()` swallow with no log** — `daemon/services/supersession.py:919-921`
- **Problem:** `_read_managed_overrides` calls `close()` on a returned rows object inside `try/except Exception: pass` (comment: "never break the caller").
- **Impact:** A close failure on the settings handle is invisible.
- **Fix:** `logger.debug("supersession: settings rows close() failed: %s", type(exc).__name__)` — same posture, observable.
- **Verified:** `supersession.py:919-921` confirmed.

### Test Hygiene — pin assertions carry no diagnostic; one negative control under-specified
**[Medium] Test Hygiene: named pins assert without messages (and one asserts only 2 fields)** — `tests/unit/test_supersession_release.py:503,507,508`; `tests/unit/test_supersession_refusal.py:590,595,666,668`; `tests/unit/test_supersession_fence.py:870,888,889`
- **Problem:** Several asserts inside `TestP18RebindSurvival`, `TestA4TheG1ChatArm`, and `TestPB31ClaimGateHeartbeat` have no message, so a red cannot name the fail mode (`assert "not_released_rebound_to_other" in statuses`, `assert row.status == SourceStatus.RUNNING.value`, `assert handlers.index(...) < handlers.index("Exception")`, `assert claimed.id == task.id`, etc.). The `TestPB31…` control also asserts only `id` + `task_type`, not `instance_id`.
- **Impact:** These pins are the mutation-table evidence; an undiagnostic red costs a debugging round-trip, and a partial-shape negative control can pass for the wrong reason.
- **Fix:** Add a one-line message to each (the surrounding classes already use messages); assert the full expected task shape in `TestPB31…`.

### Test Hygiene — duplicated bound-arm fixture setup
**[Medium] Test Hygiene: ~30-line bound-arm seed block copy-pasted across classes** — `tests/unit/test_supersession_release.py` and `tests/unit/test_supersession_refusal.py`
- **Problem:** `TestP18` (×2), `TestR13`, and `TestA4` (×2) each inline the same `SourceConfig` + `InstanceMapping(bound_to_caller=…)` seed. `_supersession_testkit.py` is already used by all of them (`make_engine`/`seed_instance`/`Session`), but no shared helper owns the *bound-arm* seed.
- **Impact:** Drift risk; a schema change to the bound-arm shape needs N edits.
- **Fix:** Add `seed_bound_arm(engine, predecessor, *, source_id=…, other_live=None)` (and a `seed_supersession_binding` wrapper) to `_supersession_testkit.py`; replace the inline blocks.

---

## 🟢 LOW

### Readability
- **[Low] Stale "Phase 5's work" comment** — `daemon/services/supersession.py:565-566`: the comment says the not-wired releasers "are Phase 5's work and are recorded as seams", but Phase 5 has wired them (`release_handle` dispatches real releasers). Update to past tense / drop the phase framing.
- **[Low] Registry comment mis-describes the generic arm** — `daemon/sources/registry.py:1804-1812`: the comment says the generic `except Exception` arm "records an intake failure and then SWALLOWS", but the arm re-raises on inject-stage / `TimeoutError` (`:1821-1826`); the swallow only happens on the durable path. Qualify: "swallows on the durable path; re-raises on inject-stage / timeout."
- **[Low] Consider:** verify the "wake-free" claim for the park-tombstone clear — `daemon/services/supersession_release.py:922`, `:937`. The docstring asserts `clear_question_pause_marker` is wake-free; confirm against `daemon/services/question_pause_set.py` (out of this pass's read set). Marking Low per "uncertain → Low".

### File Hygiene
- **[Low] Consider:** largest module is 1537 lines but justified — `daemon/services/supersession.py:1-76`. The top-level docstring explains the size and single responsibility (plan §11.2); per the house threshold (>1000 needs a justifying top-level comment) this *passes*. Flag only as a growth watch — split counters only if plan ownership changes.
- **[Low] Type cleanliness:** `Any` overuse in reconcile helpers — `daemon/services/supersession_reconcile.py:226,231,506-514` (`_status_value(value: Any)`, `_parse_iso_utc(value: Any)`, `_resolve_repositories(... manager: Any)`; 57 `Any` occurrences). Consistent with codebase style, but tightening to the concrete repo/manager types (as siblings already do) is a real opportunity.
- **[Low] Type cleanliness:** `released_handles: Optional[Any]` — `daemon/repositories/supersession/models.py:167`. Consider `Optional[list[dict[str, Any]]]` to match the §4.5 receipt shape.
- **[Low] Type cleanliness:** `supersession_note_block_present(messages: Any)` — `daemon/services/supersession_context.py:134`. Consider `Sequence[Any]` / `Iterable[Any]`.

### Naming/Structure
- **[Low] Two parallel source-classification helpers** — `daemon/services/supersession.py` (`source_class_for`) vs `daemon/services/supersession_teardown.py` (`classify_queue_source`). Consider consolidating or documenting which is canonical to prevent divergence.
- **[Low] 12-parameter orchestrator** — `daemon/services/supersession_reconcile.py:720-900` (`reconcile_pending_supersession`, ~180 lines, many test-seam callables). Consider grouping the seams into a small dataclass/protocol and extracting per-step helpers.
- **[Low] Helper defined at module tail** — `daemon/services/supersession_release.py:1084` (`_utc_now_iso` sits after all callers). Move near the constants/top so a top-down read isn't forced to scroll back.

### Error Handling
- **[Low] Implicit bounded retry cap** — `daemon/sources/registry.py:1687`: `for _enqueue_attempt in range(2)`; the "ONE re-route only" bound is a prose comment, not a named constant. Introduce `_MAX_ENQUEUE_ATTEMPTS = 2` (or `_MAX_RE_ROUTES + 1`) so the cap is obvious at the call site. *(The re-route logic itself is bounded correctly; this is legibility.)*

### Test Hygiene
- **[Low] Fragile AST ordering pin** — `tests/unit/test_supersession_refusal.py:579-595`: `test_the_g1_typed_arm_also_precedes_the_generic_except` flattens handlers across *every* `ast.Try` in `_handle_message` and compares first occurrences; an unrelated earlier `Try` can satisfy or break the comparison for the wrong reason. Scope the walk to the `Try` that encloses the G1 arm (or compare enclosing-`Try` identity / source line).

---

## Recommendations (priority for the Developer)

1. **Fix the stale module header** (`supersession.py:62`) — one High; it is a doc-only edit but it undermines the trustworthiness of the module contract. Fold the other stale-comment fixes (`:565`, `registry.py:1804`) into the same pass.
2. **De-duplicate the shared constants** (`SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN`, `SOURCE_CLASS_*`, `M1..M5_METRIC_NAME`) — pick one owner, import on the other side. Cheap, removes a real drift class.
3. **Unify the twin rebound receipts** and (optionally) the two receipt shapes — one helper / one canonical type.
4. **Add the missing debug logs** on the two unlogged swallows (`registry.py:1999`, `supersession.py:919`) — two-line change, restores observability.
5. **Test hygiene:** add assertion messages to the named pins, tighten the `TestPB31…` negative control, and add `seed_bound_arm` to `_supersession_testkit.py`.
6. The remaining Low items are polish — defer unless touching those files anyway.

---

## Positive Observations (carried from workers)

- All 10 new daemon modules compile; no unused imports in the delta; `__all__` declared on every module except `supersession_census_auth.py` (consistent with sibling `_auth.py`); public functions carry parameter + return hints.
- Migration SQL is additive + reversible: `IF NOT EXISTS` on every CREATE, `DROP … IF EXISTS` in DOWN, CHECK constraint mirrored byte-identically model-side, partial unique index for the concurrency guard, no FK, unique `20261213_171634` prefix among 153 files.
- Typed-refusal arms are **correctly ordered** before the generic `except Exception` in `registry.py` (no shadowing); the G1 chat arm translates rather than swallows; the in-loop re-route is bounded to one re-route with an explicit "no live target ⇒ raise" fallback.
- All broad `except Exception` arms in `supersession*.py` carry `# noqa: BLE001` with a reason; the read-error lever / act switch fail-open defaults are documented as the house posture ("absent config = neutral"). Only the two unlogged `pass` sites (M7, M8) deviate.
- `_supersession_testkit.py` is genuinely used by all four named-pin classes; PACKS.md rows are consistent with the test additions (fence 55→57, refusal 17→20, release 15→18, kill-switch 13→15, whole-lane 201→211).

---

## Deferred to Reviewer (out of craftsmanship scope — not scored)

- **`supersession.py` module-boundary claim:** header says "importing this module pulls NO lifecycle/manager module", yet there are top-level repository imports — validate the boundary claim.
- **Registry typed-except ordering + refusal-translation semantics:** ordering is correctly sequenced (verified), but whether the translation is *correct* (never swallows a refusal it should surface) is a correctness call.
- **Re-route / CAS re-point correctness** (`registry.py:1687` loop, `_repoint_with_loser_reread`): logic correctness, not hygiene.
- **R13 "BINDING-CHECKED" carrier clear + TOCTOU re-resolve:** correctness; do not re-litigate here.
- **`_release_park_tombstone`'s `SimpleNamespace` shim** around `clear_question_pause_marker`: architecture smell — Reviewer to judge.
- **Census auth trust boundary** (`daemon/tools/supersession_census_auth.py`, ari-only frozenset): no quality finding; security validation belongs to a security pass.

---

## Verdict

**VERDICT: ISSUES**

### HIGH (must fix before merge)
- Stale module header in `daemon/services/supersession.py:1,:62-75` asserts the fence is not wired (`run_supersession_act`), contradicting `daemon/sources/registry.py:1860,:2024`.

### MEDIUM (defer unless clearly impactful)
- `supersession_release.py:15` header "never swallows — it raises" contradicted by `:975-987` / `:181-189`.
- Duplicated shared constants (3 pairs): `SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN`, `SOURCE_CLASS_*`, `M1..M5_METRIC_NAME`.
- Twin rebound-receipt helpers `_rebound_receipt` / `_not_reset_rebound_receipt` unmetged (`supersession_release.py:193,:213`).
- Typed-except arms duplicate their translate tail (`registry.py:1785,:1801`).
- Parallel receipt representations — `ReleaseOutcome` vs `_normalize_receipt` dict (`supersession.py:673` / `supersession_release.py:38`).
- `_supersede_chat_binding` ~260 lines, five nested closures (`registry.py:1838-2099`).
- Unlogged swallow: `former_status` snapshot (`registry.py:1999-2000`).
- Unlogged swallow: settings rows `close()` (`supersession.py:919-921`).
- Named test pins lack assertion messages; `TestPB31…` negative control under-specified.
- Duplicated bound-arm fixture setup across test classes.

### LOW (cosmetic)
- Stale "Phase 5's work" comment (`supersession.py:565-566`).
- Registry comment mis-describes the generic arm's swallow (`registry.py:1804-1812`).
- Consider verifying the park-tombstone "wake-free" claim (`supersession_release.py:922,:937`).
- 1537-line module justified / growth watch (`supersession.py:1-76`).
- `Any` overuse in reconcile helpers (`supersession_reconcile.py:226,231,506-514`).
- `Optional[Any]` released_handles (`repositories/supersession/models.py:167`).
- `messages: Any` (`supersession_context.py:134`).
- Two parallel source-classification helpers (`supersession.py` vs `supersession_teardown.py`).
- 12-parameter orchestrator (`supersession_reconcile.py:720-900`).
- `_utc_now_iso` at module tail (`supersession_release.py:1084`).
- Implicit retry cap `range(2)` → named constant (`registry.py:1687`).
- Fragile AST ordering pin (`test_supersession_refusal.py:579-595`).
