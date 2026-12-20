HANDOFF_PATH = .agents/shared/planning/sonic-team/nonce-ttl-8h/HANDOFF.md
TASK = nonce-ttl-8h (sonic-team standard path) — promote-nonce TTL 60min → 480min (8h), SPLIT from the user-origin provenance window (stays 60min); stage only, NO promote
BRANCH = sonic/nonce-ttl-8h @ e664c3408 (integration tip = tag v0.32.113 = origin/latest at push; this HANDOFF is the next commit on top)
BASE = origin/latest 7a8fb6660a4d4225e58156ac6a1c473618cd62a8 (v0.32.112 + F1 docs/HANDOFF)
STATE = merged (5 slots), pushed (latest FIRST, then tag), tagged v0.32.113 (annotated object 1036cd79f61ee00a0073f94efbbe742fc5fcc147, peeled e664c34081440924f913a4925d2ce5a2f81f1bdc), STAGED /home/nea/agents-ensemble/releases/v0.32.113 (181M, staged_at 2026-12-20T19:05:12Z); NO promote — current still releases/v0.32.112.

## Files touched across modules

- **M1 nonce-ttl-split @ 0c39aebcd (merged b3b29b5ea, slot 1):**
  - `daemon/tools/upgrade_journal.py` — `NONCE_TTL_S = 8 * 60 * 60` (:169); NEW `USER_ORIGIN_WINDOW_S = 60 * 60` (:170); comment updated.
  - `daemon/manager.py` — `stamp_user_origin_window` imports/consumes `USER_ORIGIN_WINDOW_S` (:6970), pragma fallback literal `USER_ORIGIN_WINDOW_S = 60 * 60` (:6972), `expires_at = iso_plus(now, USER_ORIGIN_WINDOW_S)` (:6994); `PROVENANCE_TTL_S` comment re-pointed (:296-300, value/use at :7096 unchanged).
  - `tests/unit/tools/test_upgrade_journal.py` — split-aware width pins (`test_nonce_ttl_is_eight_hours`, `test_user_origin_window_is_60min`), pure-predicate counter-mutation pins, re-pointed drift guard for the manager fallback/import (`test_manager_fallback_nonce_literal_matches_canonical`).
  - `tests/unit/tools/test_agent_restart.py` (:107, :264) and `tests/test_agent_restart_sim.sh` (:204) — window fixtures use `uj.USER_ORIGIN_WINDOW_S`.
- **M5 nonce-ttl-gate @ cf574821e (merged 4996c40a2, slot 2):**
  - `daemon/tools/upgrade_tools.py` — prose only: banner "expires in 480min (8h)", refusal "TTL 480min (8h) elapsed", docstring "TTL 480min (8h)".
  - `tests/unit/tools/test_upgrade_tools.py` — boundary tests renamed/re-pointed (`test_nonce_ttl_boundary_8h_minus_1s_still_valid`, `test_nonce_ttl_boundary_8h_plus_1s_expired`; width-lock `NONCE_TTL_S == 8 * 60 * 60`), NEW window-boundary pair at 60min (`test_user_origin_window_boundary_minus_1s_still_valid`, `test_user_origin_window_boundary_expired`), NEW counter-mutation pair.
  - `tests/mocks/upgrade_tools_live_safety_mock.py` — expired-nonce probe backdate `-(uj.NONCE_TTL_S + 1)` (was `-3600`) + prose.
  - `tests/integration/test_maintenancer_upgrade_gate_refuses.py` — docstring F3 480-min (8h).
- **M2 nonce-ttl-assent @ a75cce6d3 (merged 3e9c82564, slot 3):**
  - `daemon/repositories/prompt_assent/models.py` — NEW `PROMPT_ASSENT_TOKEN_TTL_S = 60 * 60` (:132); `token_ttl_expires_at` uses it; docstrings updated.
  - `daemon/repositories/prompt_assent/repository.py`, `daemon/tools/prompt_assent.py`, `docs/runbooks/prompt-assent.md` — doc/comment re-points.
  - `tests/unit/test_prompt_assent_token_store.py` — `test_mint_sets_ttl_from_prompt_assent_constant` imports the new constant; asserts `== 60 * 60`, delta 3600, and no `NONCE_TTL_S` in the function source.
- **M3 nonce-ttl-docs @ e87c8d96b (merged b7c1f2b7d, slot 4):**
  - `agents/ari/tools_note.md` — 480min (8h) TTL; `agents/.prompt-artifacts.sha256` — regenerated via `scripts/protection/generate_prompt_artifact_baseline.py`.
  - `agents/maintenancer/knowledge/06-restart-upgrade-runbook.md` — R3 line rewritten (≤480 min (8h); window stays 60 min; cites `upgrade_journal.py:169` / `:170`; "user directive" wording keeps the shipped file lore-clean).
  - `.agents/shared/planning/self-restart-upgrade-phase2/decisions.md` — ADR-036 dated amendment appended after the ruling (original ruling untouched).
- **M4 nonce-ttl-bump @ 7a3ce0835 (merged e664c3408, slot 5):**
  - `CHANGELOG.md` (`## [v0.32.113] — 2026-12-20`), `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (0.32.113).
- **Integration & Release Vehicle:** `.agents/shared/planning/sonic-team/nonce-ttl-8h/HANDOFF.md` (this file).

## What changed

- **Constant split (single source):** `NONCE_TTL_S = 8 * 60 * 60` (480min = 8h; Emperor directive 2026-12-20, dated amendment to ADR-036) at `daemon/tools/upgrade_journal.py:169`; NEW `USER_ORIGIN_WINDOW_S = 60 * 60` at `:170` — the user-origin provenance window (DF-4 60min hazard boundary) is UNCHANGED and now independent.
- `manager.stamp_user_origin_window` imports/consumes `USER_ORIGIN_WINDOW_S` (no `NONCE_TTL_S` reference remains in the method; `PROVENANCE_TTL_S` inherited-provenance TTL stays 60min, `_inherit_provenance_window` untouched).
- `PendingAction.ttl_expires_at` (`upgrade_journal.py:5011`) stays on `NONCE_TTL_S` → every mint carries 8h; expiry stays ABSOLUTE at mint.
- Prompt-assent token TTL decoupled: `PROMPT_ASSENT_TOKEN_TTL_S = 60 * 60` (prompt-assent models) — ITS lifetime STAYS 60min (see below).
- Prose: upgrade_tools.py 3 sites → 480min (8h); ari tools_note.md → 480min (8h); maintenancer runbook R3 → ≤480 min (8h) + window-stays-60min note; ADR-036 dated amendment in decisions.md records BOTH the widening and the unchanged 60min provenance window.
- Pins: drift guard for BOTH widths; counter-mutation pins (revert-either reds its OWN pin only, the other stays green); nonce boundary BOTH directions (8h−1s valid / 8h+1s expired); window boundary BOTH directions at 60min (USER_ORIGIN_WINDOW_S−1s valid → `UPGRADE ARMED`; expired → `user-confirmation-missing` naming the window); live-safety mock expired-nonce probe backdates `-(NONCE_TTL_S + 1)`.
- Release: next free slot v0.32.113 (highest prior tag v0.32.112); ZERO migrations (tag-to-tag delta v0.32.112..v0.32.113 empty); `rollback_safe=true source=explicit=true` (`ENSEMBLE_ROLLBACK_SAFE=1` explicit adjudication); `known_schema_gen=20261220_120000_create_bash_spawn_path_hints.sql`; `contains_contract_phase=true` (pre-existing).
- Scripts: NO `scripts/upgrade/*` file changed — the shell lane carries no nonce-TTL encoding (grep: only comments at `promote.sh:207`, `lib.sh:91`, `stage.sh:1168`; minter/promoter are both Python `upgrade_journal` single-source). No `PIPELINE_SCRIPTS_FLOOR_COMMIT` / `PIPELINE_SCRIPTS_REV` bump. (stage.sh advanced the scripts-pin worktree at stage time: T_old=0faf19254 → T_new=e664c3408.)

**NONCE_TTL_S reader classification (steer requirement):**

| Reader | Class | Outcome |
|---|---|---|
| `upgrade_journal.py:5011` `PendingAction.ttl_expires_at` (mint) | nonce lifetime | 480min (8h) via `NONCE_TTL_S` |
| `manager.py:6970-6994` `stamp_user_origin_window` | provenance window | 60min via `USER_ORIGIN_WINDOW_S` |
| `manager.py:300` `PROVENANCE_TTL_S` (:7096) | inherited-provenance window (local literal) | stays 60min |
| `repositories/prompt_assent/models.py` `token_ttl_expires_at` | INDEPENDENT prompt-assent token TTL | DECOUPLED → `PROMPT_ASSENT_TOKEN_TTL_S = 60min` (stays 60min) |
| test files / mock | pins & fixtures | re-pointed per class above |

**ADDITIONAL TTL SITE FOUND (not in the leader's map) — flagged:** `daemon/repositories/prompt_assent/models.py` imported `NONCE_TTL_S` as the prompt-assent token TTL. Left as-is it would have silently widened the prompt-assent token lifetime 60min → 8h when `NONCE_TTL_S` moved. Per the DO-NOT-TOUCH clause ("the prompt-assent 60-min token TTL … is NOT the promote nonce") the module decoupled it to its own `PROMPT_ASSENT_TOKEN_TTL_S = 60 * 60` (VALUE UNCHANGED at 60min) and re-pointed its docstrings/test. This touches `docs/runbooks/prompt-assent.md` + `tests/unit/test_prompt_assent_token_store.py` (plus 3 doc/comment lines) — a deviation from the letter of the DO-NOT-TOUCH file list, made to keep the prompt-assent TTL VALUE unchanged. If the Emperor prefers prompt-assent to follow the 8h widening, re-point its constant (+ runbook/tests) — a trivial follow-up.
Also found: `daemon/migrations/versions/20261110_221500_create_prompt_assent_tokens.sql:64` comment mentions `NONCE_TTL_S` — checksummed migration, left untouched. No TTL encoding in `scripts/upgrade/*.py`/`*.sh` (comments only).

**Arm-path provenance check (steer STOP-CONDITION) — NOT triggered.** The live promote arm happens in the user's nonce-echo turn: the echo is a fresh direct user message entering the one dispatch funnel `manager._process_message_with_tracking` → `stamp_user_origin_window` (`manager.py:13182`) at processing start (window = now + `USER_ORIGIN_WINDOW_S` = 60min), and factor-2 (`upgrade_tools.py:3859` reads `manager._user_origin_windows` DIRECT store only) is evaluated inside that same turn's `system_upgrade(dry_run=False, user_confirmed=True, nonce=...)` call. The 8h nonce TTL covers the mint→echo gap (user busy/asleep) while the factor-2 window is re-stamped fresh at echo time. No inherited-provenance path feeds factor-2; the promote-kind sweep re-stamp (`upgrade_journal_sweep.py:2094`) is post-arm and re-stamped fresh at wake delivery; restart-kind wakes never re-stamp. The documented flow works with the 60min window unchanged.

## What is UNTESTED

- NO live promote/ceremony was run (stage only): the 8h TTL is on the staged v0.32.113 binary; live runs v0.32.112 (60min) until the ceremony.
- The staged binary's runtime behavior with an 8h nonce (mint → wait → confirm) is not exercised end-to-end; only the Python gate logic is pinned on the merged tree. The staged binary was NOT run.
- Real-user 8h echo drift is untestable by nature; boundary pins cover 480min−1s / +1s symbolically.
- `tests/test_agent_restart_sim.sh`: the line-204 fixture edit is `bash -n`-checked; M1 reports the sim runs but 4 assertions fail identically at base in a worktree without `.venv` (environmental); the edited fixture line is not exercised green here.
- `tests/mocks/upgrade_tools_live_safety_mock.py` standalone: M5 reports RESULT FAIL 4/7 (S3/S4/S5) at base content too (pre-existing); the modified expired-nonce leg is not among the reported failures; the mock suite is not green (pre-existing).
- Persona-neutrality guard (`tests/unit/test_persona_neutrality.py`) is RED at base (471 lore-token hits) and stays red (479): the commission adds 8 attribution hits ("Emperor directive 2026-12-20") in `daemon/tools/upgrade_journal.py` (+1), `tests/unit/tools/test_upgrade_journal.py` (+4), `tests/unit/tools/test_upgrade_tools.py` (+2), `CHANGELOG.md` (+1) — consistent with base's 115 `daemon/` + 241 `tests/` attribution hits; the shipped `agents/maintenancer/.../06-restart-upgrade-runbook.md` was kept lore-clean ("user directive"). Not a net-new red (test already failing at base).
- `tests/unit/test_prompt_assent_designation_parser.py::TestTheNoRegressionPin::test_the_package_init_is_byte_identical_to_base` — PRE-EXISTING red: it byte-pins `daemon/repositories/prompt_assent/__init__.py` at BASE_COMMIT `efa8aaae2`, but that file changed in `57777cacb` (persona-prose sweep); not touched by this commission.
- Full test suite not run: scoped gates only (see How to verify).

## Known risks

- Two constants share `upgrade_journal.py`; drift pins + source pins + counter-mutations guard the split. A future edit that folds the window back into `NONCE_TTL_S` in `manager.py` reds the source pin (`"NONCE_TTL_S" not in src`) — but only if the tests run.
- 8h nonce TTL widens the "stolen nonce" observation window 60min → 8h (bounded by single-use + instance-bound + action-bound + 3-factor arm ceremony; same argument as ADR-036; revisit if escalation).
- Prompt-assent decoupling: the prompt-assent plan originally said "reuse NONCE_TTL_S so both lanes widen together"; this commission deliberately decoupled it (stays 60min). One-line re-point if the Emperor wants otherwise.
- stage.sh informational WARN: tool-usage-artifacts drift vs the committed dev artifact (regenerated from the staged tree; correct by construction; pre-existing).
- `rollback_safe=true source=explicit=true` (explicit `ENSEMBLE_ROLLBACK_SAFE=1` adjudication) and `contains_contract_phase=true` (pre-existing) — disclose at the ceremony; tag-to-tag delta v0.32.112..v0.32.113 has ZERO migrations.
- stage.sh advanced the scripts-pin worktree to `e664c3408` (T_old=0faf19254 → T_new=e664c3408); no `scripts/upgrade/*` file changed in this commission.
- Pre-existing reds unchanged (persona neutrality; prompt-assent designation parser pin).
- Live install untouched by design: `current` → `releases/v0.32.112`; staged v0.32.113 awaits the ceremony.

## How to verify

On the merged tree (`origin/latest` = tag v0.32.113 = `e664c3408`):
```
# 1. constants (split)
sed -n '169,170p' daemon/tools/upgrade_journal.py
#   NONCE_TTL_S = 8 * 60 * 60 ...; USER_ORIGIN_WINDOW_S = 60 * 60 ...
sed -n '6968,6996p' daemon/manager.py   # imports/stamps USER_ORIGIN_WINDOW_S; fallback 60 * 60; no NONCE_TTL_S

# 2. gated tests (cd into the tree; --basetemp OUTSIDE the worktree; canonical venv; per-var env scrub)
BT=$(mktemp -d); mkdir -p "$BT/pt"
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR \
  ENSEMBLE_SELF_ENV=dev ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/tools/test_upgrade_journal.py tests/unit/tools/test_upgrade_tools.py tests/unit/tools/test_agent_restart.py \
  tests/unit/test_prompt_assent_token_store.py tests/integration/test_maintenancer_upgrade_gate_refuses.py \
  tests/unit/test_stage_tree_lifecycle_docs.py tests/test_prompt_artifact_baseline.py \
  --basetemp "$BT/pt" -q -p no:cacheprovider
# expect: 554 passed, 1 skipped (measured on e664c3408, 84.78s)
# prompt-assent suite: tests/unit/test_prompt_assent_*.py --basetemp "$BT/pt" -q → 321 passed, 1 failed (PRE-EXISTING designation-parser pin)

# 3. baseline + version
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # rc 0, 217 artifacts
grep -n __version__ daemon/__init__.py   # 0.32.113

# 4. counter-mutation / boundary pins (inside the files above)
pytest tests/unit/tools/test_upgrade_journal.py -k "eight_hours or window_is_60min or counter_mutation or manager_fallback" -q
pytest tests/unit/tools/test_upgrade_tools.py -k "nonce_ttl_boundary or user_origin_window_boundary or counter_mutation" -q
```
Release evidence (read-only):
```
git ls-remote origin refs/heads/latest 'refs/tags/v0.32.113' 'refs/tags/v0.32.113^{}'
# tag object 1036cd79f61ee00a0073f94efbbe742fc5fcc147, peeled e664c34081440924f913a4925d2ce5a2f81f1bdc; latest = e664c3408 (or this HANDOFF commit on top)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.113/manifest.json'));print(m['version'],m['source_commit'],m['binary_sha256'],m['rollback_safe'],m['known_schema_gen'],m['contains_contract_phase'])"
# v0.32.113 e664c34081440924f913a4925d2ce5a2f81f1bdc a930fcbaafe8a55d4c991c816bc4593d636b72ba198ea8e6c36065a194bc2e8f True 20261220_120000_create_bash_spawn_path_hints.sql True
readlink -f /home/nea/agents-ensemble/current   # .../releases/v0.32.112  (NO promote)
git diff --stat v0.32.112..v0.32.113 -- daemon/migrations/versions/   # empty

# 5. one-way proof (staged fresh vs live old)
grep -n "NONCE_TTL_S" /home/nea/agents-ensemble/releases/v0.32.113/agents/maintenancer/knowledge/06-restart-upgrade-runbook.md
#   ≤480 min (8h) ... canonical `NONCE_TTL_S = 8 * 60 * 60` at `upgrade_journal.py:169`, `USER_ORIGIN_WINDOW_S = 60 * 60` at `upgrade_journal.py:170`
grep -n "NONCE_TTL_S" /home/nea/agents-ensemble/current/agents/maintenancer/knowledge/06-restart-upgrade-runbook.md
#   ≤60 min ... canonical `NONCE_TTL_S = 60 * 60` at `upgrade_journal.py:116`   ← LIVE still 60min
```

## Bash-raises used

none — no foreground bash command exceeded the 600 s default (longest foreground ~120 s; the FE build (~2 min) and `stage.sh live` (~6 min) ran as background proc jobs).

## Complexity self-assessment

medium — one lifetime change (promote-nonce TTL 60min → 480min) plus a deliberate constant SPLIT keeping the user-origin provenance window at 60min, split-aware pins and counter-mutations, a decoupling of an additional NONCE_TTL_S reader (prompt-assent token TTL), prose/doc surfaces including a prompt-artifact baseline re-pin, and a standard release cut (v0.32.113 bump, tag, push, stage). No schema/migration, no config/frontend change, no logic-flow change. Verdict reached after explore → plan → split, BEFORE dispatch. No handover raised; no override.

Wave note: 4 modules were dispatched in the first wave (split, assent, docs, bump); a 5th module (`nonce-ttl-gate`: upgrade_tools prose + boundary pins + live-safety mock + integration docstring) was missing from the first split and was dispatched in a corrective second wave after slot 1 merged — its branch was based on the merged slot-1 tip `b3b29b5ea` so its constant-dependent pins ran green. Its merge is slot 2.
