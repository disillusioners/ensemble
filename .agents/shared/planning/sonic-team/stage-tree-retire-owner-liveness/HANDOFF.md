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

### Module fix round + bump — merged `de6d4be98` (core-exec `7835fea94`), `979c44aeb` (docs `47e0893f2`), `f73bdf7f2` (bump `6df1e7153`) — slot 3
- `scripts/maintenance/retire_stage_trees.sh` header census recipe: `count(DISTINCT context_key) OVER (PARTITION BY meta_key)` -> `GROUP BY meta_key` + `min(context_key)` + `count(DISTINCT context_key) AS d` (PostgreSQL: `ERROR: DISTINCT is not implemented for window functions`; recipe validated read-only against the live DB: 239 rows / 238 context_keys / 1 ambiguous key at that moment).
- `docs/runbooks/disk-stage-tree-retire.md` same recipe fix + a pin asserting the GROUP BY form and the absence of `OVER (PARTITION BY meta_key)` (docs test 22 -> 23).
- `CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock` — `! New version 0.32.107` (5-file house bump; tests/test_api.py has 11 pre-existing failures at base f9a96c5ab, the version assertion passes).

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

## Release

- **Slot resolution (never re-cut a pushed tag):** at push time `git ls-remote --tags origin` showed v0.32.104 taken (Q&A) and v0.32.105 free -> tagged **v0.32.105** at e3e27d92a and pushed (peeled e3e27d92a). `stage.sh live` then REFUSED `non-tip-tree` (origin/latest had moved to a1a1baa32 — the Q&A HANDOFF re-stage note, docs-only). Remedy #1: merge origin/latest, re-tag at the tip -> **v0.32.106** at f9a96c5ab; then discovered the 5-file version bump had been MISSED (daemon/__init__.py `__version__` stayed 0.32.104 while manifest.binary_version=0.32.106 -> promote would fail closed version-verify). Running the header census SQL read-only also exposed `ERROR: DISTINCT is not implemented for window functions`. Fix round (three modules, one wave) merged -> **final tag v0.32.107** at f73bdf7f2 (object 0ca7be5eb7edb440e4727d88a5796a2b46530a2e; peeled f73bdf7f2bbdb03d0c7cd8eeff8abafb7f653622; `git ls-remote --tags origin refs/tags/v0.32.107 'refs/tags/v0.32.107^{}'` shows both refs).
- **Staged: v0.32.107** at /home/nea/agents-ensemble/releases/v0.32.107 (181M), journal `staged` event 2026-12-20T06:30:04Z `rollback_safe=true source=explicit=true known_schema_gen=20261219_120000_create_satellite_audit_events.sql contains_contract_phase=true`. `known_schema_gen`/`contains_contract_phase` name the PRE-EXISTING satellites migration (not this commission); the v0.32.104->v0.32.107 migration delta is EMPTY -> `ENSEMBLE_ROLLBACK_SAFE=1` is the rule-letter choice (`=1` is reserved for an EMPTY delta vs the previous tag). Disclosure: the v0.32.103->v0.32.107 span contains the satellites migration already in v0.32.104.
- **Provenance sidecars (both `git_head=f73bdf7f2...`, `git_dirty=false`; sidecars live in the STAGE WORKTREE, not the payload):** BE `dist/ensemble-prod.build-provenance.json`: build_at=2026-12-20T06:27:04Z, build_tool=pyinstaller:ensemble.spec, artifact_sha256=ed45d3a695facfd30494240f9af928f7c3807f4a0ef46c1bf1b480288cd5f478 (= manifest.binary_sha256); FE `frontend/dist/frontend/browser/index.html.build-provenance.json`: build_at=2026-12-20T06:22:00Z, build_tool=npm run build:frontend, artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071; FE manifest sha 446a8b94e5be449e7958192fb9af1e99f6919bbef7ee72f9d0d8273548b62c77. Version alignment: manifest.binary_version=0.32.107 == daemon/__init__.py `__version__` == pyproject 0.32.107.
- **VOID/abandoned:** v0.32.105 tag pushed (e3e27d92a) NEVER staged (non-tip-tree refusal). v0.32.106 tag pushed (f9a96c5ab) and staged but NEVER promote (version drift). Claim rows marked honestly: `abandoned-stage-attempt` (v0.32.105), `staged-void-version-drift` (v0.32.106).
- **Push order:** `git push origin feature/claim-owner-liveness:latest` then `git push origin refs/tags/v0.32.107`; never --tags, never force. `current` untouched -> releases/v0.32.103. NO promote, NO daemon restart, NO systemctl.
- **Stage worktree:** /home/nea/ensemble-src-wt-stage-v0.32.107 — left for the ceremony lane (G3-protected). Claim row `wt.claim.stage-v0.32.107` written BEFORE stage.sh: release_version=v0.32.107, stage_tag=v0.32.107, head_sha=f73bdf7f2..., state=staged, path, slug, branch=none.

## Operations — the sanctioned retire re-run (r2)

- **Copy that ran (basis quoted):** the STAGED copy /home/nea/agents-ensemble/releases/v0.32.107/scripts/maintenance/retire_stage_trees.sh (sha256 261975504a15564497fd89fb519f530bb4a83f8c5cdeab3dc435c84ad1754ecf) + disk_reclaim_eligibility.py (sha256 76d166888f92d6912c57663fadc7b05827c88d9677237d429f7bb4a8cd18a22a). Basis: docs/runbooks/disk-stage-tree-retire.md:223-243 names the executor as a repo-path script with --repo/--install-root args and NO live-install-only clause; docs/runbooks/stage-tree-lifecycle.md:513 (M6 addendum) records a dry-run from a feature-branch worktree rather than the live install ("dry-run from /tmp, real repo, no --apply, branch feature/close-gate-occupancy-unknown-refuse-m6-addendum"); commission: "a run from the STAGED copy (or the integration worktree at the pushed tip) is sanctioned".
- **Fresh read-only inputs (never reused):** dry-run census sha256 29b3244de120265f360872ec3547a0501ad05dbe75ea951a911cf7eaf081e4ea (241 rows, context_keys 240, ambiguous_keys ['wt.claim.portability-seam-map'], read_at 06:32:32Z), instances sha256 2911bba577b314ce3b6efa9bd0bf8c1c04461e05e8082565dd65a5145874f97c (8185); apply census sha256 c4e771bbd96109d2d3fd00c4b02afb21c050bcf2c42f0b457bf224458ee98078 (243 rows, context_keys 242, ambiguous 1, read_at 06:38:17Z), instances sha256 aee59dd437d2fc69d17813905dbb3bcadebd44487ad58c356eee5c5c2b7d713a (8185). Both produced with `SET default_transaction_read_only=on`, umask 077, DSN via env only, no value echoed.
- **Commands:** `... --repo /home/nea/ensemble-src --install-root /home/nea/agents-ensemble --current v0.32.103 --rollback v0.32.93 --staged v0.32.104 --staged v0.32.106 --staged v0.32.107 --census <fresh> --instance-status <fresh>` (text dry-run + --json dry-run; then the same with --apply).
- **Dry-run (staged v0.32.107 copy, 06:32Z):** `candidates=33 keep=3 refuse=11 retire=19`; `ownership-census=complete(rows=241,skipped=0,scope=whole-table)`; `instance-status=complete(count=8185)`; proc-census=partial (documented steady state on this host).
- **Apply (same copy, fresh 06:38Z inputs):** `applied: removed=19 keep=3 refuse=11`; occupancy-gate refusals 0.
- **RETIRED — 19 trees, du -sb sum 25,424,458,179 B (23.68 GiB)** — all `OWNED_BY_DEAD_LANE`, `owner_status=completed`, `liveness_source=owner_terminal:completed`, successors proven by the v0.32.103 promote event: stage-passcode (v0.32.91), stage-passcode-92 (v0.32.92), stage-v0.32.100, .101, .102, .81, .82, .83, .84, .85, .86, .88, .90, .95, .96, .97, .98, .99, stage-v03287 (.87). Per-tree rows (du, owner id8:status, retire-proof): evidence 13-dispositions.md.
- **STAYED BLOCKED — 11 (CORRECT fail-closed outcomes):** iqa-stage, iqa2-stage (OWNERSHIP_UNKNOWN `state_nonlive_owner_unresolved:stage`; ctx cacdfe9c has no instance row); stage-v0.32.66 (`staged`), .73 (`abandoned-gate-refused-executor-family`), .74 (`staged`), .76 (`staged`), v03247 (`staged`), v0332 (`staging`, also dirty) -> OWNERSHIP_UNKNOWN `state_nonlive_owner_unresolved:<state>`; stage-g8, stage-v0.32.39 (`state active`, ctx no instance row -> `state_vocabulary:live` OWNED_BY_LIVE_LANE; also dirty=1); stage-v0.32.77 (`state active`, ctx bb68d888 no instance row -> OWNED_BY_LIVE_LANE). No instance row is NOT proof of terminal; nothing forced.
- **KEEP — 3:** stage-v0.32.104-qa (staged v0.32.104, another lane), stage-v0.32.106 (staged, VOID), stage-v0.32.107 (staged).
- **df / registry:** before 06:38:17Z used=217,458,036,736 avail=29,443,248,128 (89%), registry=155, /home/nea/*wt-stage*=36 -> after 06:44:21Z used=190,895,599,616 avail=56,005,685,248 (78%), registry=138, /home/nea/*wt-stage*=18. df delta -26,562,437,120 B (~24.74 GiB; includes concurrent lanes); registry 155->138 = -19 removed + 2 concurrent adds by other lanes (stage-v0.32.108 + 1).
- **Fenced, untouched (proposals in 13-dispositions.md):** 3 dirty trees (stage-g8, stage-v0.32.39, stage-v0332; runbook §9(iv)/DP-3); stage-v0.32.16 (D4 HELD on branch release/v0.32.16 -> DP-2, not a class member); prior-run non-class 3 (stage-v3271 on a branch; stage-v0.32.94 no BE sidecar DP-1; stage-bgqpg unregistered clone DP-3); v0.32.104-qa and v0.32.108 (other lanes).
- **Evidence dir:** /home/nea/agents-ensemble/data/evidence/stage-tree-retire-20261220-r2/ — 00-authorities-and-canonical-state.txt, 00b-pre-ops-baseline.txt, 00c-gates.txt, 00d-staged-v0.32.106.txt, 00e-staged-v0.32.107.txt, 01-census.sql, 01-instance-status.sql (the FIXED recipes), gen-readonly-inputs.sh, run-retire.sh, 02-dryrun* (preview on v0.32.106), 04-preview-* (preview dry-run from v0.32.106 staged copy), 10-dryrun-* (authoritative inputs/hashes/text stdout+stderr/--json), 10-per-row-normalization.tsv (241 rows: key, state, owner_source, owner_instance, instance_status, liveness_source, owner_state, read_at, tree_path, tree_verdict, tree_ownership), 11-apply-* (cmd/stdout/stderr), 12-before-apply.txt, 13-post-apply.txt, 13-dispositions.md.

## What is UNTESTED (refresh)

- The promote/ceremony path (v0.32.107 promote + version-verify on the real daemon) — ceremony lane's leg, not exercised here.
- The `ambiguous_keys` rule (`wt.claim.portability-seam-map`: written from 2 partitions) was applied (owner-unresolved) but that key is not tied to a class tree in this run — unit-tested only.
- The `--apply` exercised the per-removal occupancy gate on the real host (0 refusals); proc-census stayed partial (loud, not refusing — documented behaviour).
- New doc pins are static text matches.

## Known risks (refresh)

- **v0.32.105 and v0.32.106 tags exist on origin but are NOT promotable (v0.32.106 is staged-but-VOID: version drift; v0.32.105 never staged).** The release to promote is **v0.32.107**. The v0.32.106 tree/dir is superseded after the v0.32.107 promote; its claim row is `staged-void-version-drift` (written fields v0.32.106).
- My abandoned stage-v0.32.105 tree was closed by this lane's Close Gate (own tree, FE sidecar only, not a class member); its claim row was deleted.
- The 11 blocked trees clear only when a later run finds an instance row for their context_key or a recorded DEAD-vocabulary state; nothing was forced.
- `PYTHONDONTWRITEBYTECODE=1` was used for every run so no `__pycache__` was written into the staged payload.
- `ENSEMBLE_ROLLBACK_SAFE=1` disclosure stands as written in §Release.

## Complexity self-assessment (refresh)

**medium** (unchanged) — the fix round (SQL recipe, docs pins, 5-file bump) was mechanical; the ops leg was the existing gated script behind a dry-run inspection. The ops leg caught three real defects (non-tip re-tag, missed version bump, PG window-DISTINCT); no handover raised, no override.
