# HANDOFF — Stage-tree retire follow-up: owner-liveness claim vocabulary (fail-closed)

HANDOFF_PATH = .agents/shared/planning/sonic-team/stage-tree-retire-owner-liveness/HANDOFF.md

- Commission: sonic-leader, 2026-12-20 (stage-tree retire follow-up r2). Route STANDARD. STAGE ONLY — no promote, no daemon restart, no systemctl on ensemble-* units.
- Task worktree `/home/nea/ensemble-src-wt-claimliveness` · integration branch `feature/claim-owner-liveness`.
- **Base:** `origin/latest` `f47b0bfa0` (re-synced at FINALIZE to `0cbf93bef`; see §Release).
- **Integration tip (pre-HANDOFF):** `2cc7023e2` (module merges + origin/latest sync). **Complexity verdict:** medium.
- **fabf7066 workaround:** the canonical checkout `/home/nea/ensemble-src` is DETACHED at `bf4bfde6e` and LACKS `scripts/maintenance/` and `docs/runbooks/stage-tree-lifecycle.md`. NOT fixed (per fence); every worktree here was built from `origin/latest`, and every test/script ran from those worktrees.

## Files touched across modules

### Module core-exec — `feature/claim-liveness-core-exec @ e79aba545`, merged `9f3742b7b` (slot 1)
- `scripts/maintenance/disk_reclaim_eligibility.py`: `LIVE_INSTANCE_STATUSES` {running, waiting, paused, waiting_children, idle, queued}; `TERMINAL_INSTANCE_STATUSES` {completed, terminated, error, failed} (mirrors `daemon/repositories/instance/models.py` InstanceStatus; core stays pure — no daemon import); `OWNER_INSTANCE_FIELDS` (owner_instance, instance_id, developer_instance, coder_instance, instance — FIXED precedence); `InstanceLiveness` (statuses/read_at/source; `from_mapping` accepts a flat map or an envelope, returns None on an EMPTY map); `ClaimOwner` + `claim_owner_from_row` (explicit field → `_context_key` unless `_context_key_ambiguous` → unresolved); `LaneOwnership` + `OwnershipDecision` gain `owner_instance`, `owner_status`, `liveness_source`, `liveness_read_at` (decision copies them from the deciding ownership); `lane_ownerships_from_kv_rows(rows, *, instance_liveness=None)` decision table; `__all__` extended.
- `scripts/maintenance/retire_stage_trees.sh`: `--instance-status FILE` (env default `ENSEMBLE_WT_INSTANCE_STATUS`) + `read_instance_status` (flat map or envelope; sha256 + read_at recorded); `read_census` reads optional top-level `context_keys`/`ambiguous_keys`/`read_at` and attaches `_context_key` / `_context_key_ambiguous` per row; Ctx wiring; apply-mode HARD-REFUSE rc=78 `instance-status-unreadable-in-apply-mode` when an instance-status was supplied (CLI or env) and failed to load; TEXT `owner=<id8|->:<status|->:<src>[@read_at]` token before `reasons=`; refusal token `ownership=<VERDICT>(<reason>;src=<src>)`; `--json` top-level `instance_status{source,sha256,read_at,count,error}`, `ownership_census.{sha256,read_at,context_keys,ambiguous_keys}`, per-tree 4 fields; header census recipe rewritten to the read-only two-artifact recipe (census with context_keys/ambiguous_keys/read_at from the `context_key` COLUMN + the whole-`instances` envelope).
- `tests/unit/test_disk_reclaim_eligibility.py` (+135): class `TestOwnerLiveness` — 13 tests (live-owner parametrized over the LIVE set; terminal-owner parametrized; terminal-owner + state staged; unknown-liveness 4 sub-cases; regression no-map; unresolved-owner staged named reason; explicit precedence; `_context_key_ambiguous`; empty map → None; normalization; field order; `__all__`; five-verdict vocabulary).
- `tests/unit/test_retire_stage_trees.py` (+172/−6): `write_census` optional `context_keys`/`ambiguous_keys` kwargs + `write_instance_status`; E1–E7 end-to-end tests (terminal-owner RETIREs; live-owner REFUSES; ctx-absent REFUSES named; no-input = today; unreadable dry-run vs apply rc=78; legacy census unchanged; dry-run→apply removes only the terminal-owner tree); JSON key-set pin 14→15 (`instance_status` added).

### Module docs — `feature/claim-liveness-docs @ eaa272655`, merged `0f6f6e5ee` (slot 2)
- `docs/runbooks/disk-stage-tree-retire.md` (+121): OWNER-LIVENESS LEG (decision table, sets, reason tokens, hard rules), `--instance-status`, two-artifact read-only recipe, `owner=` token + `src=`, --json evidence fields, apply-mode hard-refuse. Purely additive (0 deleted lines).
- `docs/runbooks/stage-tree-lifecycle.md` (+45): subsection THE RETIRE GATE'S OWNER-LIVENESS LEG + S2-O2 unchanged note.
- `tests/unit/test_stage_tree_lifecycle_docs.py` (+43): 7 new pins, all existing pins green.

## What changed

The ownership gate no longer classifies a claim row by its free-form `state` alone. Root cause (verified at `disk_reclaim_eligibility.py:1775-1809` pre-fix): `state in {active,claimed,running,open}` → ALIVE; `{closed,released,done,retired,merged}` → DEAD; everything else (staged/staging/superseded*/abandoned*/missing) → UNKNOWN → REFUSE. Real stage claim rows say `staged` and name an AGENT, not an instance; the only per-row owner-instance signal is the KV partition `context_key` (= the writing lineage's tree-root instance id).

Decision table (in order): (a) state ∈ DEAD vocab → DEAD, `state_vocabulary:dead` (unchanged); (b) owner resolved + in map + status ∈ LIVE → ALIVE, `owner_live:<status>`; (c) owner resolved + in map + status ∈ TERMINAL → DEAD, `owner_terminal:<status>`; (d) owner resolved + in map + status outside both sets → UNKNOWN, `owner_status_unknown:<status>`; (e) owner id resolved but NOT in map → unresolved → fallback; (f) fallback (owner unresolved or no input): state ∈ LIVE vocab → ALIVE, `state_vocabulary:live`; else UNKNOWN, `state_nonlive_owner_unresolved:<state|missing>` (owner unresolved: no id / ambiguous / not in map) or `state_nonlive_owner_unverified:<state|missing>` (owner id exists, no map supplied). HARD RULES: no state alone clears a claim except the pre-existing DEAD vocabulary; an unresolved/unreadable owner NEVER yields DEAD; `instance_liveness=None` reproduces the previous classification exactly; an EMPTY instances read is NO input; `census_read_is_complete` unchanged (OWNED_BY_DEAD_LANE still needs a COMPLETE census).

Executor: owner-liveness arrives as a file input produced by a READ-ONLY whole-`instances` SELECT; the census file carries `context_keys` (only keys under exactly ONE context_key) and `ambiguous_keys` (collapsed duplicate keys — their rows stay owner-unresolved → BLOCKED, never cleared); a legacy census (no context_keys) behaves exactly as before. Dry-run with an unreadable/empty input proceeds WITHOUT the leg (loud `instance-status=unavailable(<err>)`); `--apply` with any supplied-but-unreadable input hard-refuses rc=78, nothing removed.

## What is UNTESTED

- **The SQL recipes were NOT executed against the live DB by this module's tests** (unit tests use JSON fixtures). They are executed read-only in the ops leg; results (row counts, context_keys/ambiguous counts, sha256) are recorded in the evidence dir and the Release refresh section below.
- **`--apply` on the real host** is covered only by the synthetic E7 fixture; no real removal happens in tests. The real re-run is the ops leg (dry-run inspected before `--apply`).
- The real-inventory canary (`test_real_inventory_partition_canary`) is excluded from the full-suite run (it timed out at 540 s under full-suite load; **passes solo in 27.7 s** — verified at the merged tip).
- The docs module could not execute the code it documents (parallel module); name agreement was verified by reading both diffs (`--instance-status`, `context_keys`, `ambiguous_keys`, `context_keys_count`, reason tokens, `owner=` token, --json fields).
- The docs' claim that `context_key` is the KV partition key relies on `daemon/repositories/shared_meta_kv/models.py:49-72` (UniqueConstraint (context_key, meta_key)); not re-measured against the DB here.
- The seam-probe failures N2/N6 are **pre-existing at base f47b0bfa0** (measured independently: identical 7 passed / 2 failed on the untouched base tree) — not caused by this change; not fixed here.
- Mutation-proof (executed by the coder, not re-run by me): TERMINAL→ALIVE caught by terminal-owner tests; LIVE→DEAD by live-owner + explicit-precedence; unresolved→DEAD by test_unknown_liveness; drop explicit precedence by test_explicit_precedence; empty map as input by test_empty_map_from_mapping_none; DEAD-vocab-dependent-on-map by test_regression_no_map.

## Known risks

- `json_object_agg(meta_key, meta_value)` collapses duplicate meta_keys across partitions (PRE-EXISTING); the new `ambiguous_keys` list names those keys and their rows are treated owner-unresolved (BLOCKED, named reason) — never silently cleared.
- An explicit owner field naming an AGENT id (e.g. `sonic-developer`) is recorded verbatim → not in the instances map → unresolved → BLOCKED (named). Operator-visible, fail-closed.
- The instances map is a point-in-time read; the script's per-removal occupancy gate, D4, unpushed, dirty, S1–S6 remain the live guards and are untouched.
- `read_census` internal signature changed to a 3-tuple (single internal caller in the script's embedded python).
- TEXT stdout gained the `owner=` token and the `instance-status=` token (stable tokens; the volatility rules — occupancy reason on stderr — unchanged).
- Parallel lanes staging releases (user-bus c107bcdc, Q&A one-button) are LIVE owners → their claims read ALIVE → REFUSE (expected; their trees are not ours).
- `--staged` must be passed for EVERY staged-not-promoted release at ops time; a missed `--staged` would make that release's stage tree a normal candidate (the successor rule still gates it, but the staged role must be declared).

## How to verify

On the merged tree (`/home/nea/ensemble-src-wt-claimliveness` @ the tip):
```sh
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_disk_reclaim_eligibility.py tests/unit/test_stage_tree_lifecycle_docs.py \
  tests/unit/test_disk_executor_family_declaration.py tests/unit/test_disk_class_ephemeral.py \
  -q -p no:cacheprovider                      # expect: 278 + 44 passed
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py -q -p no:cacheprovider \
  --deselect tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary   # expect: 85 passed
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary -q -p no:cacheprovider   # expect: 1 passed (~28 s solo)
PYTHONDONTWRITEBYTECODE=1 bash test/packs/disk_auto_mgmt_seam_probes.sh   # expect: 7 passed, 2 failed (N2 N6 = base baseline)
```
Real-host dry-run (after staging; fixed copy): `bash <staged>/scripts/maintenance/retire_stage_trees.sh --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble --current <cur> --rollback <prev> --staged <staged-tag>... --census <fresh census> --instance-status <fresh instances map>`.

## Bash-raises used

none — no foreground command exceeded the 600 s default. The retire suite ran as a background `proc` job; the canary and unit suites ran under 540 s in the foreground.

## Complexity self-assessment

**medium** — one vertical seam (pure core extension + additive executor input) with a backward-compatible default (`instance_liveness=None` == today), tests in already-registered files, docs; no schema, no daemon code, no promote; the ops leg is the existing gated script behind a dry-run inspection. Verdict reached after explore → plan → split, before dispatch; no handover raised, no override.

---

## Release (post-release refresh — filled in the second commit)
