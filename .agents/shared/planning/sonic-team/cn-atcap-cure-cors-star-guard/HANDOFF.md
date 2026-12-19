HANDOFF_PATH = .agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md
# (repo-root-relative; ABSOLUTE: /home/nea/ensemble-src-wt-cn-atcap-cure-cors-star-guard/.agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md)

Commission: job ae5065de — two small hardening fixes (curator follow-ups, 2026-12-19). STAGE ONLY — NO promote.
Base: origin/latest @ 2b7556dd3cf2a533375e216db7f728ec7d0268e5
origin/latest MOVED mid-lane to f3a87f1f935f78575378f4835f5dc364f055896d (doc-only: merge fix/runbook-stage-tree-lifecycle-disputed-line, commit e55f35ec3, one file docs/runbooks/stage-tree-lifecycle.md) — merged into the integration branch (eae7d8030, clean, disjoint from every module file).
Integration branch: sonic/cn-atcap-cure-cors-star-guard · integration tip: 6032025d0bd600f918068a3396d29f83be378c7e (handoff refreshed on the re-slotted tip) · release tag: v0.32.95
Module branches (merged --no-ff, merge-order slots): sonic/cn-atcap-cure @ 26a40730367befad7b24d58b460dcb7eb628d891 (slot 1, merge 1ddb073e1); sonic/cors-star-guard @ 4101bc2ddef81c94ca157c0a399866f3a2b1eb7b (slot 2, merge a40b7314b)
Complexity verdict: LOW

### Supersede / re-slot (2026-12-19)

v0.32.94 was tagged and pushed at ce9cc4e6e...; the stage was then refused by the L1 tip-identity guard because a concurrent lane merged feature/satellites-design to origin/latest (150db2d00 — docs-only: .agents/approver/active.md, .agents/approver/satellites-tracking.md, .agents/shared/planning/satellites/{plan,decisions,deferred-design}.md). Per FINALIZE + never-re-cut-a-pushed-tag: origin/latest was merged into the integration branch (merge --no-ff -> 6032025d0, clean, disjoint from module files), the 4-file gate re-run (206 passed), and the release re-cut as **v0.32.95**. The pushed remote tag v0.32.94 is RETAINED as immutable audit trail (no stage dir was produced for it; never staged). The /home/nea/ensemble-src-wt-stage-v0.32.94 tree (detached at v0.32.94, FE provenance sidecar only, never staged) is a G3-protected release-stage tree — left in place, reported wt-refuse guard=G3. No disposal of any staged release was needed.

## Files touched across modules

**Module A — cn-atcap-cure (sonic/cn-atcap-cure @ 26a407303)**
- daemon/tools/critical_notes.py
- docs/usage.md (one line only: the `**Cap**:` line)
- tests/unit/tools/test_critical_notes.py
- tests/unit/tools/test_critical_notes_lifecycle.py

**Module B — cors-star-guard (sonic/cors-star-guard @ 4101bc2dd)**
- daemon/config.py
- tests/unit/test_auth_config.py
- tests/unit/test_auth_config_validation.py
- config.yaml (one-line comment note in the auth example block)

**Integration (this layer)**
- .agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md (this file)
- NOT touched: daemon/api.py, CHANGELOG.md, pyproject.toml, daemon/__init__.py, uv.lock, daemon/migrations/**, agents/**.

## What changed

**A — critical-notes at-cap refusal names the CURE, not eviction candidates.**
`project_cn_add` at `_MAX_ENTRIES` (200) now refuses with the count facts preserved and the sanctioned cure ladder:

```
Project '{project_id}' is at the cap of 200 (currently {active_count} ACTIVE of {len(entries)} total rows) critical notes. Sanctioned cure ladder:
  (a) supersede a FIXED row (fixing sha + test/measurement) or a SUPERSEDED row (carrier id) via project_cn_supersede — append-only, frees a slot;
  (b) NEVER evict or close an OPEN or UNKNOWN defect to make room;
  (c) otherwise request a curator pass;
  (d) pins have their own cap.
```

The eviction-candidate list is DROPPED entirely — the refusal names NO stored row (no `id=`, no `summary=`, no row content). `_eviction_candidates()` removed (its sole call site was the cap check). `_MAX_EVICTION_CANDIDATES_NAMED` unchanged in value and at its TWO remaining consumers (`project_cn_remove` supersede-pointer lines; `project_cn_pin` demotion candidates — untouched behavior). Module docstring, `project_cn_add` docstring + `_full_doc_` (the tool_help surface), and `docs/usage.md` **Cap** line synced. Rationale recorded in code: the store has NO status field (`CriticalNotes` in daemon/repositories/project/models.py carries only `superseded_by_id` / `pinned`), so a FIXED/SUPERSEDED-restricted candidate list is not constructible, and a superseded row occupies no cap slot anyway.

**B — AuthConfig refuses wildcard-every-origin `allowed_origins` under credentials CORS (CWE-942 follow-up).**
New pure module-level helper `daemon/config.py::_wildcard_any_origin_entries(origins: list[str], allow_credentials: bool) -> list[str]`: returns `[]` when `allow_credentials` is false; otherwise returns entries whose HOST component (after `://` when present, else the whole entry; case/whitespace-normalized) consists ONLY of `*` and `.` and contains at least one `*` — at minimum `*`, `http://*`, `https://*`, `*.*`, plus obvious variants (`*://*`, `https://*.*`, `http*://*`). Scoped patterns (`https://*.example.com`) and explicit origins are NOT returned. `AuthConfig._validate_combinations` calls the helper with `allow_credentials=True` immediately AFTER the Row-5 empty-list refusal and inside the enabled-gated section (comment names daemon/api.py:7848-7855, which copies `auth.allowed_origins` into CORSMiddleware `allow_origins` with `allow_credentials=True` by construction; api.py is OUT OF SCOPE and untouched). On offence it raises `ValueError` naming BOTH keys: `auth.allowed_origins` (env `ENSEMBLE_AUTH_ALLOWED_ORIGINS`) and the CORS `allow_credentials=true` mount, plus the offending entries. `allowed_origins` Field description updated (one sentence); `config.yaml` example comment updated. Auth OFF + `allowed_origins=['*']` constructs with NO raise (NFR-2; OFF state byte-identical).

## What is UNTESTED

- No daemon boot / no 2nd daemon / no subprocess boot harness — Module B validates in-process via `AuthConfig` construction only (commission fence: no daemon boot). The CORS mount in `daemon/api.py` is unchanged and not exercised here (out of scope).
- Module A: no live daemon / real DB run — tests run on the fenced mock store and tmpdir SQLite fixtures; `docs/usage.md` and the `config.yaml` comment have no automated pin.
- No full-suite sweep: integration re-ran the two modules' 4 test files (206 passed) plus a 222-test adjacent slice; a whole-tree run is tester territory.
- The staged release artifact is NOT booted (and the stage binary/provenance facts belong to the leader report, recorded after the stage).
- Integration seam: the two modules touch disjoint files and share only pytest collection — verified by the 206-passed combined run on the merged tree; no cross-module behavioral seam exists beyond that. The mid-lane origin/latest advance (docs-only) was merged clean and exercised only by the same run.
- Pre-existing docs drift surfaced by Module A and NOT fixed (outside FILES): `docs/hallucination-protection.md:328` still describes "cap-50 loud eviction" (stale since the cap moved to 200, and now also describes the dropped candidate list).

## Known risks

- Pre-existing reds (NOT net-new; reproduced identically on base 2b7556dd3): `tests/unit/test_auth_off_gating.py::TestD17InertTables::test_pg_tables_exist_and_stay_empty_while_off`; `tests/unit/test_project_manager_agent.py::TestPromptComposition::{test_soul_cites_rule_for_severity_framing, test_workflow_cites_soul_and_rule}` — 3 failed / 219 passed in the adjacent slice.
- Predicate boundary (Module B): odd shapes such as `https://*:443` or `https://*/path` are NOT matched by the host-`*`/`.` predicate (residual of the same class, not covered). `ftp://*` IS refused (scheme never narrows the check).
- Auth OFF stays wildcard-by-construction on this host (six environments run auth OFF) — deliberate; the guard is enabled-gated so an OFF deployment boots byte-identical.
- `origin/latest` moved during the lane (2b7556dd3 -> f3a87f1f9, docs-only runbook commit e55f35ec3); merged before push, no overlap with module files.
- CN follow-up record 7413d71f: NOT touched (no sonic lane holds `project_cn_add`; only project-manager does) — the leader surfaces the append/close as an open item for the front door/curator.
- Version slot: next free slot at cut time = v0.32.94 (v0.32.93 pushed: annotated 840b5924c -> peeled 1ffdb75c2; no v0.32.94 tag local or remote at check). A concurrent cut would force the next slot (never re-cut a pushed tag).
- Release line carries the inherited stage-only gate (`rollback_safe` posture of the current release line is the ceremony lane's to report; the promote is NOT this lane's).

## How to verify

On the merged tree — WT=/home/nea/ensemble-src-wt-cn-atcap-cure-cors-star-guard; the worktree `.venv` is a symlink to the shared venv whose editable `.pth` points at ANOTHER worktree, so `PYTHONPATH=$PWD` is REQUIRED:

```
cd /home/nea/ensemble-src-wt-cn-atcap-cure-cors-star-guard
PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__)"   # must print THIS worktree
ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD ./scripts/run_tests_scrubbed.sh tests/unit/tools/test_critical_notes.py tests/unit/tools/test_critical_notes_lifecycle.py tests/unit/test_auth_config.py tests/unit/test_auth_config_validation.py -q
  -> 206 passed (observed on tip eae7d8030)
```

- Refusal sanity: at the cap, `project_cn_add` error contains "Sanctioned cure ladder", `project_cn_supersede`, "NEVER evict or close an OPEN or UNKNOWN defect", "pins have their own cap"; contains no `id=` line and no `summary=` of any stored row; count facts (`cap of 200`, `ACTIVE of`, `total rows`) preserved; rows count never decreases.
- Guard sanity: `AuthConfig(enabled=True, client_id=..., client_secret=..., issuer="https://idp.example.com", allowed_origins=["*"])` raises naming `auth.allowed_origins`, `ENSEMBLE_AUTH_ALLOWED_ORIGINS`, and `allow_credentials=true`; `AuthConfig(enabled=False, allowed_origins=["*"])` constructs.
- Old text dead: `grep -c "eviction candidate" daemon/tools/critical_notes.py docs/usage.md` -> 0.
- Adjacent slice (observed on merged tree): `tests/unit/test_auth_off_gating.py tests/unit/test_auth_secret_hygiene.py tests/integration/test_auth_csrf_origin_policy.py tests/unit/routers/test_live_views_session_bypass.py tests/unit/test_project_manager_agent.py tests/unit/test_plane_domain_access.py tests/unit/tools/test_frozen_tool_name_discovery.py` -> 219 passed, 3 failed (pre-existing base reds listed above, reproduced on base 2b7556dd3).
- Module B added tests: `TestWildcardOriginCredentialsGuard` in `tests/unit/test_auth_config.py` (5 tests incl. helper-level `allow_credentials=False`, pattern forms, NFR-2 OFF pin) plus row-5 validation cases in `tests/unit/test_auth_config_validation.py`.
- Module A rewritten tests: `test_add_at_cap_is_rejected_with_cure_ladder`, `test_cap_refusal_names_no_rows_including_tombstones`, `test_cap_refusal_with_mixed_priority_store_names_no_rows`, `test_refusal_at_cap_names_no_rows`, `test_tombstone_is_never_named_by_the_cap_refusal`.

## Bash-raises used

none — every bash call ran under the default 600 s cap (longest blocking call: 56.6 s, the merged-tree 4-file test run).

## Complexity self-assessment

**low** — two disjoint single-file changes (A: refusal-string rewrite + helper retirement + doc/help sync + cap-test rewrites; B: one pure predicate helper + one enabled-gated validator branch + field-description/config comment + tests), zero schema/migration/version/dependency changes, zero merge conflicts across module A, module B, and the mid-lane origin/latest docs commit. No handover raised.
