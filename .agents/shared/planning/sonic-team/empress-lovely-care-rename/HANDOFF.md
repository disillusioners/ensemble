HANDOFF_PATH = .agents/shared/planning/sonic-team/empress-lovely-care-rename/HANDOFF.md

# Empress_Love -> Empress_Lovely_Care — rename commission handoff

Commission: rename the Emperor's arming flag `Empress_Love` -> `Empress_Lovely_Care`.
Authority: the Emperor's word (Discord 2026-12-29), "change to Empress_Lovely_Care"; the earlier
exact-name pin `Empress_Love` is SUPERSEDED. New name EXACT: `Empress_Lovely_Care`.

Repo: /home/nea/ensemble-src (NOT worked in — dirty)
Task worktree: /home/nea/ensemble-src-wt-empress-lovely-care-rename
Branch: feature/empress-lovely-care-rename
Base: 1c43437ef595267db6518e6ebeef3eea31b93c86 (= origin/latest at every fetch during the commission)
Tip (code): 97aa283785df55fbe609c98b22e67c658ec73f6a  <- the five slot merges + the two fix re-merges
Tip (delivered branch): this handoff commit, on top of the code tip above.
Diff range: 1c43437ef595267db6518e6ebeef3eea31b93c86..97aa283785df55fbe609c98b22e67c658ec73f6a
  41 files changed, 999 insertions(+), 935 deletions(-)   (8 renames + 33 modifications)

Five disjoint modules, merged in slot order with `git merge --no-ff`, pathspec-limited commits only,
no `git add -A`, no stash, no conflicts.

| slot | module | branch | commits |
|---|---|---|---|
| 1 | flagcore | feature/empress-lovely-care-rename-flagcore | e24cf251f |
| 2 | upgrade | feature/empress-lovely-care-rename-upgrade | d6bfe59ae, 1abeb9586 (fix) |
| 3 | consumers | feature/empress-lovely-care-rename-consumers | 10c375164, f7e2a32cd (fix) |
| 4 | tests | feature/empress-lovely-care-rename-tests | 52c6d99b5 |
| 5 | docs | feature/empress-lovely-care-rename-docs | ecae90aa1 |

## Files touched across modules

Module 1 — flagcore (the flag service + its context module + their two test modules):
- daemon/services/empress_love.py -> daemon/services/empress_lovely_care.py
- daemon/services/empress_love_context.py -> daemon/services/empress_lovely_care_context.py
- tests/unit/services/test_empress_love_flag.py -> tests/unit/services/test_empress_lovely_care_flag.py
- tests/unit/services/test_empress_love_context_block.py -> tests/unit/services/test_empress_lovely_care_context_block.py

Module 2 — upgrade (the journal + the tools; the ruled asymmetry):
- daemon/tools/upgrade_journal.py
- daemon/tools/upgrade_tools.py
- tests/unit/tools/test_upgrade_empress_arm.py
- tests/unit/tools/test_upgrade_restart_empress.py

Module 3 — consumers (the daemon side):
- daemon/api.py
- daemon/manager.py
- daemon/persistence.py
- daemon/routers/schemas.py
- daemon/routers/settings.py
- daemon/services/context_block.py
- daemon/services/context_messages.py
- daemon/services/env_write_service.py
- daemon/services/futurer_sweep/sweep.py
- daemon/services/instance_messaging.py
- daemon/services/settings_service.py
- daemon/services/system_schedules/registry.py
- daemon/tools/settings_tools.py

Module 4 — tests (the test modules + the shared env scrub):
- tests/conftest.py
- tests/integration/test_lcancheck_family_separation.py
- tests/test_settings_resolution.py
- tests/unit/agents/test_front_door_resolved_surface.py
- tests/unit/metrics/test_workers_busy_published_at_boot.py
- tests/unit/routers/test_ari_managing_empyrea.py
- tests/unit/routers/test_settings_empress_auth_off.py
- tests/unit/services/futurer_sweep/test_ingest_logging_and_scan.py
- tests/unit/services/futurer_sweep/test_sweep_tick.py
- tests/unit/services/test_ari_room_rebuild_integration.py
- tests/unit/services/test_empress_love_schedule.py -> tests/unit/services/test_empress_lovely_care_schedule.py
- tests/unit/services/test_env_write_service.py
- tests/unit/services/test_system_locked_settings_unit.py
- tests/unit/test_persistence_context_kind_empress_love.py -> tests/unit/test_persistence_context_kind_empress_lovely_care.py
- tests/unit/tools/test_settings_env_set_tool.py
- tests/unit/tools/test_settings_tools.py

Module 5 — docs + pack + the LIVE pack registry:
- docs/agents.md
- docs/runbooks/empress-love.md -> docs/runbooks/empress-lovely-care.md
- test/packs/empress_love_unit_test.sh -> test/packs/empress_lovely_care_unit_test.sh
- .agents/tester/PACKS.md

Integration: the 5 slot merges + 2 fix re-merges + this handoff.

## What changed

The flag was renamed end to end. `ENV_VAR` is now exactly `Empress_Lovely_Care`; the managed key is
`empress_lovely_care.enabled`; the sweep schedule key is `empress_lovely_care_sweep_v1` (label
`empress-lovely-care-futurer-sweep`); the injected context kind is `empress_lovely_care`; the
`GET /api/settings/ari-managing-empyrea` response member is `empress_lovely_care` (it was
`empress_love`); the refusal tokens are `empress-lovely-care-*`; the error codes are
`EMPRESS_LOVELY_CARE_OPERATOR_ONLY` and `EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED`; the log tags are
`[Empress_Lovely_Care]` and `[empress-lovely-care-schedule]`.

Strict bool coercion is UNCHANGED: only `true`/`false` (case-insensitive) arm; `"1"`/`"yes"` are
skipped with a warning and the flag stays off. There is NO legacy env alias — after the rename the
OLD name arms nothing (see the regression test below).

THE RULED ASYMMETRY (the one deliberate divergence, implemented exactly as ruled):
- WRITE path: new PendingOp rows write `authorization_basis="empress_lovely_care"` and
  `confirmed_source="empress_lovely_care:<tier>:operator-set"`.
- READ path: `is_empress_arm` (daemon/tools/upgrade_journal.py) accepts BOTH the new value AND the
  historical `empress_love`, via `EMPRESS_AUTHORIZATION_BASES = ("empress_lovely_care", "empress_love")`,
  for the basis field AND for the `confirmed_source` prefix. The receipt render in
  daemon/tools/upgrade_tools.py is gated on the same tuple and interpolates the ACTUAL
  `op.authorization_basis`, so a historical op renders `basis=empress_love` truthfully.
  REASON: persisted PendingOp rows cannot be rewritten (no DB/journal writes are permitted), and
  dropping the old value would leave historical pending ops UNRECOGNISED — a receipt-truthfulness bug.
  This is a READ-SIDE HISTORICAL TOLERANCE, explicitly NOT an arming alias: the arming gate is the
  FLAG, whose env var has no alias, so a historical basis still requires the flag to resolve ARMED
  before anything executes.
- TOOL PARAM `authorize_by`: accepts ONLY `empress_lovely_care` (both `system_upgrade` and
  `system_restart`); the old spelling is REFUSED at the tool boundary with an explicit message.

Context kind moved in lockstep in three places: daemon/persistence.py's `_CONTEXT_KINDS` frozenset
entry, daemon/services/context_block.py's `if kind == ...` switch AND its stable-id format
(`empress_lovely_care:{instance_id}`), and daemon/services/context_messages.py's import of
`CONTEXT_KIND_EMPRESS_LOVELY_CARE`. They MUST move together — the frozenset mirrors the constant.

The runbook is renamed to docs/runbooks/empress-lovely-care.md; the scrubbed unit pack is renamed to
test/packs/empress_lovely_care_unit_test.sh with the pack id, the banner, the TARGETS list and the
mktemp template updated, the env scrub now removing BOTH `Empress_Lovely_Care` and `Empress_Love`,
and the import proof made portable (it compares against the script's own `$PROJECT_DIR` instead of a
hardcoded worktree path). `.agents/tester/PACKS.md` — the one LIVE file inside `.agents` — has its
LIVE identifiers updated (pack name, invocation path, the `env -u` scrub, the scope's test filenames)
with its historical receipt cell preserved VERBATIM.

No CHANGELOG entry was written for this rename — that is the CUT lane's job.

## What is UNTESTED

- No daemon boot, no live DB, no arming, no restart, no promote, no stage. Every leg is in-process
  (tmp sqlite / monkeypatch). The flag was never armed at any point during the commission.
- The env-var tier was never exercised against a real `.env`; the resolution path was exercised
  through the settings-service resolver with a scrubbed environment.
- The `Empress_Lovely_Care` env tier was never proven against a REAL resolver process reading a real
  environment — only against the in-process resolver.
- The schedule-key rename was NOT exercised against a live seeded row in any database (no DB write
  was permitted). The orphan consequence is reasoned from `find_system_row`, not observed.
- The `empress_lovely_care_block_state` instance-metadata key rename was not exercised against a live
  instance row carrying the old key (see Known risks).
- The API response-shape change (`empress_love` -> `empress_lovely_care` on
  `GET /api/settings/ari-managing-empyrea`) was exercised at the router/schema unit level only; no
  live HTTP call was made and NO frontend consumer was checked (out of this commission's scope).
- The pack was executed once per run on this tree; the tester's independent gate run was still due at this handoff; it has since PASSED - 2026-12-30, fresh tester `1c3c4ab6` (rule-12 re-verify), `TEST: PASS`: both packs green on the MERGED tree, net-new reds EMPTY, base-only reds EMPTY. The 7 known in-scope base reds (6x `test_metrics_family_adjudication` + `test_pok_grant_pins...test_ari_tail_is_preserved_after_the_grant`) REMAIN OPEN upstream - the pack's own `RESULT: FAIL` / exit 1 is BY DESIGN while they exist (the RED SET is the signal, not the exit code).
- No boot-time reconcile was exercised end to end against a real schedule row.
- The M1 module's own runs were against a SIMULATED M2/M3 landing (reverted); the authoritative
  evidence is the merged-tree pack run below, not the module-level runs.

## Known risks

- THE RULED ASYMMETRY (documented here as required). The persisted journal `authorization_basis`
  COLLIDES with the do-not-rewrite-history fence: PendingOp rows ALREADY PERSISTED carry
  `authorization_basis="empress_love"` and `confirmed_source="empress_love:<tier>:operator-set"`,
  and `is_empress_arm` READS those rows. The WRITE path therefore writes only
  `empress_lovely_care`/`empress_lovely_care:<tier>:operator-set`, while the READ path (the
  `is_empress_arm` predicate AND the receipt render at daemon/tools/upgrade_tools.py) accepts BOTH
  the new value and the historical `empress_love` value, and both `confirmed_source` prefixes.
  REASON: persisted rows cannot be rewritten (no DB writes), and dropping the old value would leave
  historical pending ops UNRECOGNISED — a receipt-truthfulness bug. It is a READ-SIDE HISTORICAL
  TOLERANCE, NOT an arming alias: the arming gate is the FLAG, whose env var has no alias, so a
  historical basis still requires the flag to resolve ARMED before anything executes.
- A SECOND persisted identity was deliberately NOT renamed: the on-disk journal document key
  `empress_love_window` (daemon/tools/upgrade_journal.py:1765, :1774, :2963, :2981, :2997, :3015).
  It is read BY NAME and holds the durable 24h promote/restart allowance; renaming it would orphan
  the persisted events and RESET the budget to zero — a safety regression, not a rename. The Python
  helpers around it WERE renamed (`empress_lovely_care_budget_count`,
  `empress_lovely_care_window_append`) but they keep reading and writing the old key string.
- THREE PERSISTED JOURNAL HISTORY EVENT NAMES WERE RENAMED: `empress_love_arm` / `empress_love_restart`
  / `empress_love_env_write` -> `empress_lovely_care_arm` / `empress_lovely_care_restart` /
  `empress_lovely_care_env_write`. Pre-rename journal rows KEEP the old names (history is never
  rewritten). MEASURED: this is AUDIT-ONLY — there is NO runtime gate reading them (no
  `event == "empress_love*"` read site anywhere), so no behaviour changes — but the operator's audit
  grep misses historical rows unless it covers BOTH spellings. Same persisted-identity class as
  `empress_love_window` (disclosed above), which IS read by name.
- The sweep key IS a DB-PERSISTED schedule identity: the row is matched by the JSON column
  `config['system_key']` on `source_configs` (daemon/services/system_schedules/seeder.py:137
  `find_system_row`), so renaming `empress_love_sweep_v1` orphans any live row keyed on the old
  string — the seeder would then MINT A SECOND row under the new key. MEASURED (read-only, no DB
  write): the `ensemble_dev` database holds NO `source_configs` row carrying an empress system_key,
  so no orphan exists there. Any environment that DID mint the old key would keep the stale row
  (and, if that row were enabled, could double-fire alongside the new one). Mitigation requires a DB
  write (re-key the row's `config.system_key`), which this commission is fenced against — it is an
  operator action, not a code change.
- The managed key `empress_love.enabled` -> `empress_lovely_care.enabled` and the sweep key are
  persisted identities: a deployment that had a DB override row on the old key keeps that row, and
  the new key resolves from the env tier instead. No DB write was performed.
- The instance-metadata marker `empress_love_block_state` -> `empress_lovely_care_block_state` is a
  persisted value on the instance row. An instance carrying the OLD marker reads as "no marker" under
  the new key, so the OFF-supersede may be delivered once more to such an instance. Benign
  (idempotent), but it is a one-time behavioural difference on pre-existing instances.
- The context block's stable id changed from `empress_love:{instance_id}` to
  `empress_lovely_care:{instance_id}`; a context block delivered under the old id is NOT superseded
  in place by the new one (a new id is a new block). Benign, but it changes the supersede-in-place
  behaviour for blocks already delivered before the rename.
- The API response member `empress_love` -> `empress_lovely_care` is a BREAKING change for any
  consumer of `GET /api/settings/ari-managing-empyrea`. No frontend was checked — out of scope.
- THE OPERATOR ARM/DISARM ROUTE IS A BREAKING CHANGE: `PUT|DELETE /api/settings/daemon/empress_love.enabled`
  -> `.../daemon/empress_lovely_care.enabled`. The route is GENERIC (`/daemon/{key}` at
  daemon/routers/settings.py:1004, :1096), so the key rename breaks any operator script or curl
  pinned to the old path. Same class as the disclosed response-member break.
- THE CLIENT-VISIBLE REFUSAL-TOKEN VOCABULARY CHANGED: `empress-love-{off,unreadable,live-only,
  budget-exhausted,restart-budget-exhausted,target-not-staged,explicit-target-refused}` ->
  `empress-lovely-care-*`; and the 403 codes `EMPRESS_LOVE_OPERATOR_ONLY` ->
  `EMPRESS_LOVELY_CARE_OPERATOR_ONLY` and `EMPRESS_LOVE_AUTH_OFF_REFUSED` ->
  `EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED`. Any client matching those strings breaks.
- AN OPERATOR `.env` STILL HOLDING `Empress_Love=true` NOW ARMS NOTHING. After the upgrade the
  flag is SILENTLY OFF until that line is renamed to `Empress_Lovely_Care=true` (and the daemon is
  restarted). The resolver reads the env tier VERBATIM, so the old name is simply an ABSENT
  variable — there is no warning, no error and no refusal at the old name.
- The PACKS.md registry row still reads "NEW 2026-12-27" for a pack whose LIVE name is now
  `empress_lovely_care_unit_test`, and still names the lane `feature/empress-love`. That is accurate
  for the ORIGINAL registration and the historical receipt cell was preserved verbatim as required,
  but a reader may mis-read it as the pack's current registration date.
- THE RESIDUAL OLD NAME IN LIVE CODE IS DELIBERATE AND MUST NOT BE "CLEANED UP": 87 live-code lines
  still carry the old name, classified disjointly as — 21 the persisted journal budget-window key;
  4 the ruled asymmetry's historical basis spelling (daemon/tools/upgrade_journal.py:3659, :5197,
  :5202, :5211); 3 the env-scrub lines (both names, on purpose); 6 the live scratch path
  `/home/nea/ensemble-scratch/pytest-empress-love/`; 1 the planning dir
  `.agents/shared/planning/empress-love/`; 6 the OLD-NAME-ARMS-NOTHING regression test's own
  subject; and 46 dated historical citations ("Empress_Love wave 3 Part 4 lane, 2026-12-26",
  "cherry-pick ac03d41e5", the old worktree path). The dated citations were TRUE THEN — renaming
  them would make history false. A blind find/replace would have flattened all of these.
  RE-DERIVED (fix round): `git grep -nP '(?i)empress[_-]love(?!ly)' -- . ':!.agents' ':!CHANGELOG.md' ':!docs'`
  = 87 CODE lines. DOCS ARE EXCLUDED ON PURPOSE: the runbook's §7 dual-spelling warning (docs/runbooks/empress-lovely-care.md:142-149) necessarily
  names the three old event names, so the DOC-INCLUSIVE count at the tip is 91 = 87 (code) + 4 (docs).
  TWO MEASUREMENT NOTES, both load-bearing: (i) the negative lookahead is REQUIRED —
  the NEW name CONTAINS the old one as a substring ("Empress_Lovely_Care" begins with "Empress_Love",
  "empress_lovely_care" with "empress_love"), so a plain substring count over-reports; (ii) the
  pattern is case-insensitive and covers `empress_love`/`empress-love` only — it does NOT match the
  one space-separated "Empress Love" occurrence, so a space-inclusive count reads 88.
- A RUNTIME BREAKAGE was introduced by the merge seam and FIXED in this commission: M3 renamed
  `EMPRESS_LOVE_SWEEP` -> `EMPRESS_LOVELY_CARE_SWEEP` in the schedule registry but left the call
  site at daemon/manager.py:5007, which would have raised AttributeError in the schedule-reconcile
  path. It was caught by the merged-tree pack run, bounced to the owning coder, fixed
  (f7e2a32cd, re-merged 97aa28378) and re-verified: 29 passed on the targeted re-run and 0 net-new
  reds on the final pack.
- THE MOVING TRUNK DID NOT ADVANCE during this commission. `git fetch origin latest` was run four
  times (before dispatch, during integration, and immediately before the push); `origin/latest` was
  still `1c43437ef595267db6518e6ebeef3eea31b93c86` every time, so there was nothing to merge and the
  expected conflict overlap never materialised. The other lane's work sits on the LOCAL branch
  `integration/skill-load-head-guard-20261229` @ `8ff46fc58`, which IS built on this base. Measured
  overlap with this branch is EXACTLY the two files the commission predicted:
  `daemon/manager.py` and `daemon/services/context_messages.py`. When that lane lands on
  `origin/latest`, the integration of this feature branch will hit those two files; resolve keeping
  BOTH intents (the head-guard's edits AND the rename).
- Two module reports were honest about not being able to execute their own tests: M1's 62 green
  legs came from a SIMULATED M2/M3 landing (reverted) and M4a's count pins were re-derived BY
  INSPECTION ONLY. Both were closed on the merged tree (the pack run below), not on report.
- One incident worth carrying: a module coder ran `grep -rl <pattern> /home/nea` — an unbounded
  recursive scan over the whole home tree — which ran 16 minutes, drove the host's ext4 journal into
  uninterruptible I/O wait and stalled every lane on the host. It was killed (read-only, no data
  risk). SCOPE EVERY SEARCH TO THE WORKTREE; prefer `git grep` (index-scoped, milliseconds).
- The pack requires a project-local `.venv` (`scripts/run_tests_scrubbed.sh` ends in
  `exec .venv/bin/pytest`). This worktree had none, so the pack failed with
  "No such file or directory" until a `.venv` symlink to the shared interpreter was created
  (`.venv/` is gitignored; nothing was installed). The pack therefore only runs from a worktree that
  has that symlink — worth stating in the registry row.

## How to verify

All commands from the task worktree (`cd /home/nea/ensemble-src-wt-empress-lovely-care-rename`),
interpreter = the shared checkout's venv used read-only, environment scrubbed of BOTH env names:

1. The gate-verifiable pack (registered in `.agents/tester/PACKS.md` as
   `empress_lovely_care_unit_test`). NOTE: this worktree needs `.venv` -> `/home/nea/ensemble-src/.venv`
   (symlink; gitignored) or the pack fails before pytest starts:
     env -u Empress_Lovely_Care -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
       PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
       ENSEMBLE_SELF_ENV=dev ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love \
       timeout 900 ./test/packs/empress_lovely_care_unit_test.sh
   MEASURED on tip 97aa28378: `7 failed, 893 passed, 1 skipped, 3 warnings in 130.83s` / `RESULT: FAIL`.
   The 7 failures are EXACTLY the 7 KNOWN BASE REDS (pre-existing, out of scope):
     6x tests/unit/metrics/test_metrics_family_adjudication.py
        (TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files,
         TestTheBudget::test_each_family_stays_inside_its_declared_band,
         TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom,
         TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space,
         TestTheF24Family::test_the_measured_total_is_646_under_the_cap,
         TestThePlanningProjectionIsNeverEnforced::test_the_f21_release_vocabulary_is_bounded)
     1x tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant
   NET-NEW REDS = 0 (set-diff of the `-rfE` FAILED ids against the known base-red set).
   Logs: /home/nea/ensemble-scratch/pytest-empress-love/elc-final-pack.log,
          /home/nea/ensemble-scratch/pytest-empress-love/elc-final-rfE.log
2. The OLD-NAME-ARMS-NOTHING regression test — the commission's hard requirement:
     .venv/bin/pytest tests/unit/services/test_empress_lovely_care_flag.py::test_the_old_env_var_names_arm_nothing -v
   It asserts that with `Empress_Love=true` AND `empress_love=true` set and the new variable ABSENT,
   the flag does NOT arm (the resolved source is not the env tier and the value is False), and — in
   the same test, as the control leg — that `Empress_Lovely_Care=true` DOES arm (source "env",
   value True), so the test cannot pass vacuously against a resolver that ignores the env tier.
   Counter-mutation proven RED by the coder: re-adding an `Empress_Love` alias to the resolver's
   env tier produced `AssertionError: FlagState(enabled=True, source='env', detail='resolved')`.
3. The ruled asymmetry, probed directly:
     .venv/bin/python -c "from daemon.tools import upgrade_journal as uj; print(uj.EMPRESS_AUTHORIZATION_BASES)"
     -> ('empress_lovely_care', 'empress_love')
   and assert that `is_empress_arm` is True for a PendingOp carrying EITHER basis (and False for
   `nonce`).
4. The rename's surface, re-measured at the tip (a NEW name contains the old one as a substring, so
   the old-name count MUST exclude the `ly` continuation). DOCS ARE EXCLUDED (`:!docs`) so these
   recipes are DRIFT-PROOF against future doc edits — the runbook's §7 dual-spelling warning (docs/runbooks/empress-lovely-care.md:142-149)
   necessarily names the old spellings, so a doc-inclusive count would move for a
   documentation-only reason:
     git grep -oP 'Empress_Love(?!ly)' -- . ':!.agents' ':!CHANGELOG.md' ':!docs' | wc -l   # 52
     git grep -oP 'empress_love(?!ly)' -- . ':!.agents' ':!CHANGELOG.md' ':!docs' | wc -l   # 29
     git grep -oP 'EMPRESS_LOVE(?!LY)' -- . ':!.agents' ':!CHANGELOG.md' ':!docs' | wc -l   # 0
     git grep -oP 'empress-love(?!ly)' -- . ':!.agents' ':!CHANGELOG.md' ':!docs' | wc -l   # 8
   RE-VERIFIED at the tip with the corrected recipes: they reproduce 52 / 29 / 0 / 8 exactly.
   Every remaining hit is classified in Known risks.
5. The three lockstep context-kind sites must agree:
     git grep -n 'empress_lovely_care' -- daemon/persistence.py daemon/services/context_block.py
   and the effective env tier (the registry, not `ENV_VAR`):
     .venv/bin/python -c "from daemon.services.settings_service import MANAGED_KEYS as m; print(m['empress_lovely_care.enabled'].env_var)"
     -> Empress_Lovely_Care
6. The prompt-artifact count pins MUST NOT MOVE — verified at the tip:
     wc -l < agents/.prompt-artifacts.sha256       # 253 (unchanged)
     git diff --name-only 1c43437ef HEAD -- agents/ | wc -l   # 0 (no prompt artifact touched)
     grep -n 'VOCABULARY_VERSION' daemon/checkpoint_metrics.py   # 14 (unchanged)
7. The managed-key census: 47 ManagedKeySpec entries, 15 system-locked — unchanged (one key renamed,
   none added or removed). RE-DERIVED (fix round): `SYSTEM_LOCKED_KEYS` is PREFIX-DERIVED from
   `MANAGED_KEYS` (daemon/services/system_locked_settings.py:74-76, keys starting
   `limits.disk_watchdog_`); the registry carries exactly 15 such keys at BOTH base (1c43437ef) and
   tip, and the test's LOCKED literal (tests/unit/services/test_system_locked_settings_unit.py:49-65)
   holds the same 15 entries. So the pin is 15 -> 15 and NEVER MOVED — only the prose number was
   wrong. The stale "fourteen" is in TWO places, and BOTH PRE-EXIST AT BASE (the base file already
   said "fourteen" over a 15-entry `LOCKED` literal): the module docstring at
   tests/unit/services/test_system_locked_settings_unit.py:5 AND the function name
   `test_locked_set_is_exactly_the_fourteen_disk_watchdog_keys` at :73. The commission neither
   introduced nor moved them, and the guarded assertion is byte-unchanged. NOT renamed here — that
   is a code change this text-only round is not authorised to make.
   Re-derive: `.venv/bin/python -c "import re;print(len(re.findall(r'ManagedKeySpec\(\s*key=\"', open('daemon/services/settings_service.py').read())))"`.
8. THE INDEPENDENT RE-VERIFY (sonic-tester, fresh instance) — the test evidence of record:
   - BASE `1c43437ef` pack `test/packs/empress_love_unit_test.sh`: 8 failed / 891 passed / 1 skipped (154.42s), exit 1, `RESULT: FAIL`.
   - TIP `5a9b59cd` pack `test/packs/empress_lovely_care_unit_test.sh`: 7 failed / 893 passed / 1 skipped (129.04s), exit 1, `RESULT: FAIL`.
   - NET-NEW REDS = tip − base = EMPTY.
   - The registered "KNOWN BASE REDS = 7" UNDER-COUNTS AT THIS BASE (8). The extra is `tests/unit/tools/test_upgrade_journal.py::TestExecutorSpawn::test_real_spawn_env_and_process_group_independence` — a BASE-ONLY red that is GONE at the tip, so it is never a net-new red. The PACKS.md registry row update is a CURATOR ACTION and was deliberately NOT done in this commission — disclose that, do not edit the registry.
   - MUTATION SENSITIVITY (proven): planting the documented counter-mutation — an `Empress_Love` alias in the resolver's env tier (`daemon/services/settings_service.py:1774`) — turned the arms-nothing test RED: `AssertionError: FlagState(enabled=True, source='env', detail='resolved')` / `assert 'env' != 'env'`. The mutated file was restored byte-identical (cmp-verified).
   - POSITIVE CONTROL (proven): the same node passes at the unmutated tip (1 passed, rc=0); with the OLD names only the resolver returns `FlagState(enabled=False, source='default')`, and with `Empress_Lovely_Care=true` it returns `FlagState(enabled=True, source='env')`.
   - BASE-PACK OPERATIONAL TRAP (for whoever re-runs the base comparison): the BASE commit's pack greps for `/home/nea/ensemble-src-wt-empress-love`, a worktree that NO LONGER EXISTS on this host, so any fresh scratch checkout fails its import proof BEFORE a single test runs; the tester re-pinned that ONE path and left every other byte identical. The TIP pack has NO such path.
   The tester's evidence file is committed on this branch at
   `.agents/tester/RESULTS/sonic-empress-lovely-care-rename-reverify-results.md`.

## Bash-raises used

none — every command stayed under the 600 s default. The three long test runs (the pack, and the two
`-rfE` sweeps) were run in the BACKGROUND via `proc_run` with explicit timeouts (900 s pack / 900 s
sweep), never as a blocking foreground call.

## Complexity self-assessment

`medium` — assessed at plan time after the ONE explore + the module split, and NOT softened at
report time. The breadth was large (58 live files, ~1400 identifier occurrences, 8 file renames) but
the depth per file was a token substitution, and the split was clean: five disjoint file partitions
that merged with ZERO conflicts in slot order. What pushed the verdict above `low` was the coupling
and the persistence work, not the volume:
 (a) the ruled write/read asymmetry in the upgrade journal (a WRITE path that takes only the new
     value while a READ path must accept two, plus a tool-param vocabulary that takes only the new
     value);
 (b) THREE persisted identities that a rename would silently break — the journal budget-window key
     `empress_love_window` (renaming it RESETS the durable allowance), the schedule key's
     DB-persisted `config['system_key']`, and the instance-metadata block-state marker — each of
     which had to be measured and explicitly kept or reported rather than renamed;
 (c) the "one name everywhere" instruction colliding with the history fence, which required a
     per-occurrence judgement (LIVE identifier vs dated historical citation) across ~87 residual
     sites instead of a mechanical replacement;
 (d) the cross-module seams that only a merged-tree run can close (the context kind moving in three
     places; the env tier living in the registry rather than in `ENV_VAR`; the `authorize_by` enum
     asserted from a test in a different module).
No handover was raised and no override was applied. The verdict would have been `high` had the
persisted-identity analysis not been tractable, or had the module split not been separable into
disjoint partitions; it stayed `medium` because every module fitted one sonic-coder turn and the
merge order was sufficient to serialise the couplings.
