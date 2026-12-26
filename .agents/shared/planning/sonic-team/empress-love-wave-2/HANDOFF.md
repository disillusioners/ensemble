# HANDOFF — Empress_Love wave 2 (Part 3b env-write + Part 3 promote arm + Part 3c restart + the wave-1 carry-forwards)

Branch `feature/empress-love` · base `0956591ba` ·
feature commits `124a0d35d` (Part 3b) · `006d252e8` (Part 3) · `7af202c4b` (Part 3c) ·
`a82de884e` (the carry-forwards) · NO push, NO tag, NO promote, NO env write, NO restart ·
plan of record `.agents/shared/planning/empress-love/plan.md` (Rev-3) ·
integrator: adaptive-developer · complexity verdict: **medium**.

## Files touched across modules

**Module A — `empress-love-env-write` (commit `124a0d35d`)**
- NEW `daemon/services/env_write_service.py`
- EDIT `daemon/tools/settings_tools.py` (the new tool + the docstring + the category doc)
- EDIT `daemon/tools/_tool_registry.py` (both name sets + the wave-0 carry-forward)
- NEW `tests/unit/services/test_env_write_service.py`
- NEW `tests/unit/tools/test_settings_env_set_tool.py`
- EDIT `tests/unit/tools/test_settings_tools.py` (the name set + the exact factory list)
- EDIT `tests/unit/tools/test_pok_gate_tool_unit.py` (the `KNOWN_TOOL_NAMES` count pin 283 → 285)

**Module B — `empress-love-promote-arm` (commit `006d252e8`)**
- EDIT `daemon/tools/upgrade_journal.py` (`PendingOp.authorization_basis` + `is_empress_arm` +
  `_attested_arm_extras` + the `empress_love_window` key + the count/append helpers)
- EDIT `daemon/tools/upgrade_tools.py` (`system_upgrade`: the basis param, the Empress gate,
  the truthful receipts, the sibling extras branch, the render branch, the arm-time events)
- EDIT `daemon/manager.py` (the executor's SIBLING `elif _uj.is_empress_arm(op)` branch)
- NEW `tests/unit/tools/test_upgrade_empress_arm.py`

**Module C — `empress-love-restart-arm` (commit `7af202c4b`)**
- EDIT `daemon/tools/upgrade_tools.py` (`system_restart`: the basis param, the Empress branch,
  the sub-cap, the truthful receipt, the audit fields, the arm-time events, the marker)
- NEW `tests/unit/tools/test_upgrade_restart_empress.py`

**Module D — `empress-love-carry-forwards` (commit `a82de884e`)**
- EDIT `tests/unit/services/test_empress_love_context_block.py` (the authorized-bullet pin, live)
- EDIT `tests/test_settings_resolution.py` (the managed-key census pin 45 → 47)

## What changed

- **Part 3b — the env-write path.** A new service
  (`daemon/services/env_write_service.py`) is the ONE place an agent-facing tool may
  change an operational env key. The fence is IN the write path: a closed allow-list
  (`empress_love.ENV_ALLOWLIST` — `Empress_Love` is OUT, council C2), a defense-in-depth
  secret-shaped NAME filter, an install-root refusal, and a containment check in which
  BOTH the env path and the root are resolved BEFORE the comparison (a symlinked `.env`
  or a symlinked root cannot defeat it). The write is atomic and mode-safe: the tmp is
  created `O_EXCL` at 0600, explicitly chmod-ed (umask-independent), renamed, and the
  target's mode re-asserted at 0600 — NOT `_write_bytes_durably`, which opens its tmp
  with the umask and would loosen a 0600 `.env` to 0644. The whole file is rewritten
  (every other line byte-for-byte; a duplicated key collapses to one line). A failure
  before the rename leaves the target byte-identical and unlinks the tmp. The audit is
  one `[EnvWrite]` WARN line + a durable `empress_love_env_write` journal event.
  The new tool `settings_env_set(key, value, reason, target_env)` rides the EXISTING
  privileged `settings` category (the privileged count stays 25) and its gate order IS
  the fence: `target_env` (the same enum/self-match gate the restart tool uses) → the
  flag → the reason → the write. It does NOT restart (Part 3c owns that verb).
- **Part 3 — the promote arm.** A live promote may now be armed by the operator-set
  flag instead of the 3-factor human ceremony: `system_upgrade(..., authorize_by=
  "empress_love")`. The carrier is the script's EXISTING honest lane — `--operator-attested`
  plus the SEPARATE `ENSEMBLE_UPGRADE_LIVE=1` — never `--f2-verified-closed` (that flag
  stamps `f2_verified_closed:true`, a fabrication). The receipt is TRUTHFUL at BOTH
  `PendingOp` sites (`confirmed_by_human=False`, `nonce_consumed=False`, `nonce=None`,
  `authorization_basis="empress_love"`), the target is the newest staged-not-current
  release ONLY, and the bounds are journal-durable (≤1/6h ∧ ≤2/24h, Empress-basis arms
  only). The frozen verified-arm helpers stay byte-identical; the Empress basis rides
  its own predicate and its own extras helper.
- **Part 3c — the restart under the flag.** `system_restart(..., authorize_by=
  "empress_love")`: inside the live env scope the flag verdict REPLACES the provenance
  verdict (never supplements it); the live rails and the global ≤3/24h budget are
  unchanged and remain the outer brake; the Empress sub-cap adds ≤1/6h ∧ ≤2/24h. The
  restart receipt carries the basis, the audit row gains two additive fields, the
  PendingWake is retained, and the execution marker carries the gate-passed signal (see
  the risks).
- **The carry-forwards.** The placeholder strict-xfail is replaced by the real
  data-driven-text pin (no AUTHORIZED bullet may name a verb whose gate refuses under
  the flag), and the pre-existing-red managed-key census pin is re-pinned (45 → 47).

## What is UNTESTED

- **No live daemon, no live promote, no live restart, no real env write.** Every proof is
  a unit/fixture proof against a `/tmp` install. The flag stays OFF and §9.1 (the
  Emperor's ratification of the `--operator-attested` deviation) is still outstanding —
  nothing in this wave may be armed before it is given.
- **The shell lane is NOT executed.** The `--operator-attested` argv is asserted at the
  drain seam (the argv the executor would pass) and against `promote.sh`'s `case`
  (Check 3 reads the script; it is never edited or run). The real `promote.sh` ceremony
  is the release lane's proof.
- **The db-preflight arm check is stubbed** on the Empress promote arm (the default-pass
  verdict — the fixture carries no backup-artifact registry row). The real registry read
  is unchanged code but is not exercised on this path.
- **The `ENSEMBLE_RESTART_LIVE` mint on the Empress basis is proven by composition**:
  the marker carries `provenance_ok` (asserted in the Module C test) and the drain's mint
  is covered by the pre-existing drain test — there is no single test that drives the
  Empress restart all the way through the drain.
- **No real conversation drives ari to the tool** — reachability is asserted from
  `agents/ari/meta.json` + the built tool surface (the real-seam closure), not from a live
  agent turn.
- **The live journal's `empress_love_window` key has never been read by the shell lane**
  (by design: new top-level keys are invisible to lib.sh's field-targeted splice).
- **The flag's DB tier and the write path are exercised only against a local SQLite
  service**; the production Postgres binding path is untouched by this wave.

## Known risks

- **The execution marker is the drain's only "gate passed" carrier.** The Empress
  restart basis stamps `provenance_ok: True` (+ `authorization_basis`) in the marker —
  WITHOUT it the drain would not mint `ENSEMBLE_UPGRADE_LIVE=1` and `restart.sh` would
  exit 78 at the live guard AFTER the arm succeeded and consumed the budget. The
  marker's meaning is now "the LIVE authorization gate PASSED" (not "a human turn
  happened"); the basis itself is recorded in the PendingOp and the audit row.
- **The promote path's `--operator-attested` deviation is UNRATIFIED** (plan §9.1): the
  script's own comment at `promote.sh:171-173` says the daemon's tool lane NEVER passes
  `--operator-attested`. The code may land; the FLAG MUST STAY OFF until the Emperor
  ratifies it. This is the single highest-stakes open item.
- **The new `authorize_by` basis widens the live authorization surface**: a live promote
  or restart can now be armed by a server-side flag with no user-origin window. The
  bounds are the only brake besides the ceremony gates; a bug in the window counter
  would widen the arm rate. The counter is journal-durable and re-read under the lock.
- **The env-write path writes a file that carries live keys.** The containment fence is
  the protection (R4 — the 2026-10-12 live-install deletion class); it was tested with a
  symlinked `.env` escape and a symlinked root, but only as unit proofs. Any future
  widening of the allow-list must keep the secret-name filter.
- **The upgrade lane's promote-shell pin is RED at this tip** — NOT from this wave (the
  shell diff at the wave-2 base is byte-identical; the off-list lines come from the
  upstream commit `23420e9fa` inside the pin's committed range). Re-pinning that
  allow-list is the release lane's call.
- **Two more pre-existing reds** were measured and NOT caused by this wave:
  `test_post_restart_arm_notify_journal.py::…::test_returns_none_on_garbage_history`
  (the journal candidate validator refuses any write whose `history` is not an array —
  proven by re-running with the base file) and
  `test_frontend_lane_agents_fence.py::…::test_lane_diff_touches_no_agents_path` (this
  wave touched 0 `agents/` paths; the lane's `LANE_BASE` predates the lane's own wave-0
  writes — a lane-owner call).
- **The wave-0 registry drift was closed here** (the cherry-picked `futurer_history_read`
  was in the source but not in the frozen `KNOWN_TOOL_NAMES` fallback ⇒ the bidirectional
  drift pin was red and a frozen build would have lost the name). The count pin moved
  283 → 285 (two adds: the wave-0 name + `settings_env_set`).
- **The schema is the first gate for the basis enum**: an unknown `authorize_by` is
  refused by the `Literal` schema BEFORE the tool body, so the in-body
  `invalid-authorize-by` refusal is defense in depth (reachable only by a caller that
  bypasses the schema).
- **The upgrade tool also refuses the flag basis off-live** (`empress-love-live-only`) —
  the commission stated that rule for the restart tool only; applying it to the promote
  tool too avoids a silent basis downgrade (a non-live arm is otherwise free).

## How to verify

```
cd /home/nea/ensemble-src-wt-empress-love
git log --oneline 0956591ba..HEAD
git status --porcelain
env -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love \
  /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:cacheprovider -q -rfE \
  tests/unit/services/test_env_write_service.py tests/unit/tools/test_settings_env_set_tool.py \
  tests/unit/tools/test_upgrade_empress_arm.py tests/unit/tools/test_upgrade_restart_empress.py \
  tests/unit/services/test_empress_love_context_block.py tests/test_settings_resolution.py \
  tests/unit/tools/test_settings_tools.py tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/unit/tools/test_upgrade_journal.py tests/unit/tools/test_instance_tools.py \
  tests/unit/tools/test_frozen_tool_name_discovery.py tests/unit/agents/test_futurer_agent.py \
  tests/unit/agents/test_ba_agent.py
```
Expected: the four new modules GREEN; the 15 recorded base reds still red; the sweep
bullet XPASS-free (strict xfail). Then remove the `scripts/upgrade/__pycache__` the
journal test recreates (`rm -f scripts/upgrade/__pycache__/* && rmdir
scripts/upgrade/__pycache__`) and confirm `git status --porcelain --ignored | grep -c
'\.pytest-scratch'` = 0.

Spot checks:
`grep -n "operator-attested" daemon/tools/upgrade_journal.py` ·
`grep -n "f2-verified-closed" daemon/tools/upgrade_tools.py` (must print NOTHING) ·
`grep -n "authorization_basis" daemon/tools/upgrade_journal.py` ·
`grep -n "settings_env_set" daemon/tools/_tool_registry.py` (BOTH name sets).

## Bash-raises used

none — every command stayed inside the default ≤600 s budget; the longest was the
31-file verification run at ~129 s (backgrounded via `proc`).

## Complexity self-assessment

**medium** (the verdict as issued at plan-open; not softened). Rationale: 4 serial
modules, 14 files, ~3.2k added lines — but every edit is additive and precedented
(the journal's additive-key family, the `PendingOp` additive field, the sibling helper,
the schema-additive param, the existing `settings` category), the default paths are
provably unchanged, and the load-bearing hazards (the truthful receipts at both
`PendingOp` sites, the mode preservation, the containment fence, the marker's role in
the drain) were measured before the edits and are now pinned by tests.
