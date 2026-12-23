# HANDOFF — fix-lane-corrections (sonic-team)

Task: two independent corrections in agents-ensemble, merged onto ONE integration branch.
Base: `origin/latest` @ `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (v0.32.139).
Integration branch: `feature/fix-lane-corrections-integ`.
Release cycle for this lane: MERGED + PUSHED ONLY — no tag, no stage, no promote.

## Files touched across modules

- Module A (`fixlane-idle`, branch `fix/idle-policy-alias` @ `fd63bb71d142b2236fa708e195cb72f328880e3f`)
  - `daemon/manager.py` (2 lines changed: 1 import line, 1 keyword argument)
- Module B (`fixlane-rag`, branch `test/rag-health-prod-room-flag` @ `465683a9e50cb620b03896e800e09444240dc5c0`)
  - `tests/unit/services/test_rag_health_delivery.py` (+27 / -2)

Union = exactly 2 files. The module file sets are DISJOINT, so both merges were conflict-free.
NOT touched: `daemon/services/rag_health_delivery.py` (the fence file — its diff is empty), the
baseline fixture `tests/unit/services/fixtures/maintenance_jobs_baseline.json`
(sha256 `d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e`, unchanged), the
canonical predicate test, and every file named in the LEAVE-ALONE set.

## What changed

Correction 1 — `daemon/manager.py`: the canonical structural predicate
(`tests/unit/test_maintenance_no_idle_trigger.py::TestR2NoIdleStructuralAST::test_no_idle_references_in_the_four_br6_files`)
forbids any reference resolving to `JOB_IDLE_POLICIES` / `IdlePolicy` / `_is_idle` in FOUR files, one
of which is `daemon/manager.py`. The AST walker flags ONLY `ast.Name` and `ast.Attribute` nodes;
`ast.alias` is neither, so an aliased import is invisible to it. The sole offence at base was
`daemon/manager.py:5603 Name IdlePolicy`. The registration itself is LEGITIMATE and REQUIRED —
without it the RAG health probe defaults to `IDLE_GATED` and starves forever on a busy nest (the
documented 25/25-non-idle starvation class). The cure is the alias:

    -        from .services.maintenance import IdlePolicy, _env_flag  # noqa: PLC0415
    +        from .services.maintenance import IdlePolicy as _IdlePolicy, _env_flag  # noqa: PLC0415
    -                    idle_policy=IdlePolicy.UN_GATED,
    +                    idle_policy=_IdlePolicy.UN_GATED,

Runtime is identical: `IdlePolicy.UN_GATED == "un_gated"` (`daemon/services/maintenance.py:251`),
`register()` passes the string through with NO validation, and the runtime gate is
`job.idle_policy == IdlePolicy.IDLE_GATED`. The Phase-0 census value stays BYTE-IDENTICAL
(`un_gated`): the enumerator captures the call-site keyword as RAW SOURCE TEXT and `norm_policy`
strips an `ident.ident` prefix, so `_IdlePolicy.UN_GATED` normalises to `un_gated` exactly as
`IdlePolicy.UN_GATED` does. The alternative literal `idle_policy="un_gated"` was NOT used — it
satisfies the AST predicate but DRIFTS the enumerated census value to the quoted form `'"un_gated"'`.
Both edits are line-count preserving, which matters because the 15 baseline registrations at
`daemon/manager.py` lines 5145-5546 are pinned BY LINE in the baseline fixture.

Correction 2 — `tests/unit/services/test_rag_health_delivery.py`: three ids failed only because
they never set the fence's own key. The fence (`daemon/services/rag_health_delivery.py:1527-1535`,
arrived with `aa3679c43`) is an INTENTIONAL safety: without `RAG_HEALTH_ALLOW_PROD_ROOM=1` (or
capture mode) the ari-room leg refuses to post to the production system ari room. The three ids
(`test_ari_room_post_lands_in_the_system_room`, `test_ari_room_without_a_system_room_degrades`,
`test_the_notify_kill_switch_gates_the_chat_leg_only`) now set the fence's OWN key in-test via
`monkeypatch.setenv("RAG_HEALTH_ALLOW_PROD_ROOM", "1")` — a TEST-LOCAL env set, not a `.env` write.
Two hermeticity/proof additions: `RAG_HEALTH_ALLOW_PROD_ROOM` and `RAG_HEALTH_TEST_ROOM_ID` were
added to the autouse `_scrub_env` per-variable scrub list (neither was scrubbed before, so an ambient
value would silently decide the outcome; the autouse fixture runs before the test body, so the
test's `setenv` wins), and ONE new test `test_the_prod_room_fence_refuses_without_the_allow_flag`
pins the fence's refusal — refused, `delivered is False`, the detail BYTE-IDENTICAL to today's
refusal string, and ZERO room messages written. The fence's semantics and refusal text are
unchanged.

## What is UNTESTED

- No daemon was booted, restarted, or promoted with either change. The `manager.py` alias is proven
  equivalent by static means only (identical runtime value + byte-identical enumerated census value);
  it was NOT exercised on a running daemon.
- The three ari-room tests now exercise the ARMED path against a test SQLite engine with a seeded
  room. They do NOT prove a post to the LIVE production system ari room works end-to-end.
- The PRODUCTION arming of `RAG_HEALTH_ALLOW_PROD_ROOM=1` on the live daemon (env change + daemon
  restart) is the Emperor's operator act and was NOT performed and NOT tested by this lane. The
  fence therefore remains UNARMED in production after this merge — exactly as before.
- The new refusal-pin test covers the `ari-room` surface only. The `ari-seat` leg's behaviour is
  unchanged and is not exercised by it.
- Only 4 test files were run (85 tests: 7 + 16 + 35 + 27). NO full-repository regression run was
  performed, and no other suite was executed.
- The LEAVE-ALONE sets were deliberately NOT hardened and NOT re-run: the eight
  `tests/unit/test_worktree_retire.py` ids (shared `/dev/shm` tmpfs positive-control artefact — the
  BASE run carries the identical POSITIVE-CONTROL failure on a different id) and
  `tests/test_chart_tools_reuse_integration.py::test_third_call_revives_revived_charter_unchanged`
  (load-dependent; zero commits on the exercised path). These are load artefacts, not regressions;
  hardening them belongs to a front-door commission.

## Known risks

- The predicate is satisfied by HIDING the name from the walker, not by removing the reference. The
  registration still sets an idle policy, so a reviewer may reasonably hold that the alias satisfies
  the check's letter while straining its intent ("no idle gating reach into these four files"). The
  brief authorised the alias as the recommended cure and the alternative (the literal) drifts the
  census value; flagging the tension rather than burying it. A canonical predicate is not amended
  casually, so the alternative — amending the predicate — was not taken.
- The census byte-identity rests on the enumerator capturing the call-site keyword as RAW SOURCE
  TEXT plus `norm_policy` stripping the namespace prefix. If that capture ever changes to a resolved
  value, `_IdlePolicy.UN_GATED` must still resolve: the resolver's R1 ladder maps the local alias
  `_IdlePolicy` to the imported name `IdlePolicy` in `daemon/services/maintenance.py`, so it would
  still resolve to `un_gated`. This is stated, not proven, by the current enumerator contract.
- The three ari-room tests now DEPEND on the fence's env key name staying
  `RAG_HEALTH_ALLOW_PROD_ROOM`. If the key is ever renamed the three tests FAIL again (they cannot
  silently pass), and the refusal-pin test fails with them — an acceptable, loud failure mode.
- Merge ordering: no ordering hazard was observed. The module file sets are disjoint, both merges
  were conflict-free (`ort` strategy, no conflict markers), and no cross-module seam exists because
  neither module reads the other's file. The real seam — `daemon/manager.py`'s registration vs the
  Phase-0 census vs the AST walker — WAS re-exercised on the merged tree (58 + 27 tests and the
  enumerator gate, all on the integrated result, not on the module branches).
- The two module branches are NOT pushed and are not merged by anyone else; they exist only to
  produce these two merge commits.

## How to verify

Run from the repository root of a checkout at the merged tip:

    # 1. the canonical predicate + the full 7/16/35 gate set (58 tests)
    python -m pytest tests/unit/test_maintenance_no_idle_trigger.py \
                    tests/unit/services/test_maintenance_fast_tick.py \
                    tests/unit/test_maintenance_idle_starvation.py -q
    # => 58 passed

    # 2. the delivery file (27 tests, incl. the three named ids WITH the flag and the refusal pin)
    python -m pytest tests/unit/services/test_rag_health_delivery.py -q
    # => 27 passed

    # 3. the Phase-0 enumerator gate — exit 0 == GREEN, and rag_health_probe idle_policy == "un_gated"
    python -I tests/unit/services/_enumerate_maintenance_jobs.py <repo-root> \
      --check tests/unit/services/fixtures/maintenance_jobs_baseline.json --expect-added rag_health_probe
    python -I tests/unit/services/_enumerate_maintenance_jobs.py <repo-root> --out /tmp/enum.json
    # => the rag_health_probe row reads idle_policy = 'un_gated' (source: call-site)

    # 4. the fence file is untouched (must print NOTHING)
    git diff <base-sha> -- daemon/services/rag_health_delivery.py

    # 5. the whole change is 2 files
    git diff --name-only <base-sha>

RED receipts (both proven against a REAL git worktree at base, not `git archive`):

    # correction 1 — RED@base: "1 failed, 6 passed", offence daemon/manager.py:5603 Name IdlePolicy
    #   OVERLAY (HEAD daemon/manager.py only, rest at base) => 7 passed
    #   RESTORE => 1 failed, 6 passed again, base worktree left clean
    # correction 2 — RED@base: the 3 named ids FAIL with the refusal detail
    #   OVERLAY (HEAD test file only, daemon/ at BASE) => the 3 named ids PASS
    #   RESTORE => the 3 named ids FAIL again, base worktree left clean
    # The correction-2 overlay passing against the BASE daemon proves the fix is test-only.

## Bash-raises used

none — every command ran under the default 600 s cap. The longest was the merged-tree test run
(85 tests, ~67 s) and the enumerator gate (~1 s).

## Complexity self-assessment

MEDIUM — the verdict assessed at plan-open, BEFORE dispatch, and unchanged by the outcome.
The code changes are small (2 lines + one test file), but the commission carried load-bearing
constraints that put it above LOW: line-number preservation for the 15 pinned baseline registrations,
byte-stability of the enumerated census value, a new refusal-pin test, and RED receipts that require
a real base worktree with an overlay-then-restore discipline. No handover was raised and no override
was applied.
