HANDOFF_PATH = .agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md
# (repo-root-relative; ABSOLUTE inside the live stage worktree when the task worktree is closed: /home/nea/ensemble-src-wt-stage-v0.32.96/.agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md)

Commission: job ae5065de — two small hardening fixes (curator follow-ups, 2026-12-19), PLUS RE-DISPATCH #1 (the commission's ONE fix attempt: reviewer NEEDS-REVISION F1 blocking, tester PASS). STAGE ONLY — NO promote.
Base: origin/latest @ 2b7556dd3cf2a533375e216db7f728ec7d0268e5 (first cut); origin/latest @ 49ce1a7f45355679edcc17f13b0dfb80ef02e170 (re-dispatch #1 base)
Integration branch: sonic/cn-atcap-cure-cors-star-guard · integration tip: 2de3182b0cc5a22a85d3a11a0646783c8e6ca4af · release tag: v0.32.96
Module branches, first cut (merged --no-ff, merge-order slots): sonic/cn-atcap-cure @ 26a40730367befad7b24d58b460dcb7eb628d891 (slot 1, merge 1ddb073e1); sonic/cors-star-guard @ 4101bc2ddef81c94ca157c0a399866f3a2b1eb7b (slot 2, merge a40b7314b)
Module branches, RE-DISPATCH #1 (merged --no-ff, from 49ce1a7f4): sonic/release-cut-03296 @ 6926851657bf62ce77e100c55d133953fe75d272 (slot 1, merge 8e27220b7); sonic/cors-star-guard-r1 @ 26674abab3f3416d6b2aef6281af1400fd14a3d3 (slot 2, merge 2de3182b0)
Complexity verdict: LOW

### Release / re-slot record — v0.32.94 → v0.32.95 → v0.32.96 (all tags pushed BEFORE this re-dispatch)

- **v0.32.94** (annotated c59b6a1e3 → ce9cc4e6e): tagged + pushed; stage REFUSED `reason=non-tip-tree` — a concurrent lane merged feature/satellites-design to origin/latest (150db2d00, docs-only). Never staged; no stage dir. Remote tag RETAINED as immutable audit trail; stage tree /home/nea/ensemble-src-wt-stage-v0.32.94 (FE provenance sidecar only) is G3-protected, left in place.
- **v0.32.95** (annotated 5442464f7 → 49ce1a7f4 after merging 150db2d00): STAGED — **but the tagged tree carried NO version-slot cut** (the 5 version files still read 0.32.93), so the staged artifact self-reports 0.32.93 while the slot is v0.32.95. Reviewer F1 (BLOCKING): the promote version gate (`gate_version`) would fail closed. **v0.32.95 must NEVER be promoted.** Its staged dir `/home/nea/agents-ensemble/releases/v0.32.95` is NOT deleted (fence: nothing under releases/ is deleted by this lane) — explicit OPEN ITEM for the ceremony lane. Its stage tree /home/nea/ensemble-src-wt-stage-v0.32.95 is G3-protected; its claim row is marked `state=superseded`.
- **v0.32.96** (this cut, tip 2de3182b0): carries the version-slot cut (0.32.93 → 0.32.96 across `pyproject.toml`, `daemon/__init__.py`, `uv.lock`, `tests/test_api.py` + a CHANGELOG section covering BOTH hardening fixes and the slot-hygiene record), plus re-dispatch #1 F2/F4 follow-ups. Re-cut because a pushed tag is never re-cut; v0.32.94/v0.32.95 remain pushed and immutable.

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

**RE-DISPATCH #1 — Module B-r1 — cors-star-guard-r1 (sonic/cors-star-guard-r1 @ 26674abab)**
- daemon/config.py (predicate tightened: scheme/userinfo/port/path/query/fragment stripped before the hostname `*`/`.` check)
- tests/unit/test_auth_config.py (F4: `assert repr(["*"]) in text` / `assert repr([origin]) in text`; +1 helper test for the new shapes)
- tests/unit/test_auth_config_validation.py (extended parametrize/loop for the new shapes)

**RE-DISPATCH #1 — Module D — release-cut-03296 (sonic/release-cut-03296 @ 692685165)**
- pyproject.toml (version = "0.32.96")
- daemon/__init__.py (`__version__ = "0.32.96"`)
- uv.lock (`[[package]] name = "ensemble"` version = "0.32.96", one line; no `uv sync`)
- tests/test_api.py (test_health_check asserts `data["version"] == "0.32.96"`)
- CHANGELOG.md (new `## [v0.32.96] — 2026-12-19` section above v0.32.93, covering both hardening fixes + slot hygiene)

**Integration (this layer)**
- .agents/shared/planning/sonic-team/cn-atcap-cure-cors-star-guard/HANDOFF.md (this file)
- NOT touched: daemon/api.py, daemon/migrations/**, agents/**, frontend/**, config.yaml beyond the one comment line.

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
Pure module-level helper `daemon/config.py::_wildcard_any_origin_entries(origins: list[str], allow_credentials: bool) -> list[str]`: returns `[]` when `allow_credentials` is false; otherwise returns entries whose HOSTNAME — extracted by stripping the scheme (up to and including `://`), path/query/fragment, userinfo (up to and including the last `@`), and port (trailing `:digits` or `:`; the port strip fires only on an empty or all-digit suffix so IPv6 brackets are not mangled) — consists ONLY of `*` and `.` and contains at least one `*`. Covered shapes: `*`, `http://*`, `https://*`, `*.*`, `*://*`, `https://*.*`, `http*://*`, and (RE-DISPATCH #1 F2) `https://*:443`, `*:8080`, `https://*/path`, `https://*@*`. Scoped patterns (`https://*.example.com`) and explicit origins are NOT returned. `AuthConfig._validate_combinations` calls the helper with `allow_credentials=True` immediately AFTER the Row-5 empty-list refusal and inside the enabled-gated section (comment names daemon/api.py:7848-7855, which copies `auth.allowed_origins` into CORSMiddleware `allow_origins` with `allow_credentials=True` by construction; api.py is OUT OF SCOPE and untouched). On offence it raises `ValueError` naming BOTH keys: `auth.allowed_origins` (env `ENSEMBLE_AUTH_ALLOWED_ORIGINS`) and the CORS `allow_credentials=true` mount, plus the offending entries (rendered `repr(offenders)`). `allowed_origins` Field description updated (one sentence); `config.yaml` example comment updated. Auth OFF + `allowed_origins=['*']` constructs with NO raise (NFR-2; OFF state byte-identical).

**RE-DISPATCH #1 — F1 (BLOCKING): version-slot cut 0.32.93 → 0.32.96.**
Per house convention (precedent `41279abfb`, "chore(release): bump version 0.32.88 -> 0.32.89" — exactly 5 files): `pyproject.toml`, `daemon/__init__.py`, `uv.lock`, `tests/test_api.py` (test_health_check) now read `0.32.96`; `CHANGELOG.md` gains `## [v0.32.96] — 2026-12-19` above `[v0.32.93]` covering both hardening fixes plus the v0.32.94/.95 slot-hygiene record. This closes the reviewer F1 finding (the v0.32.95 tagged/staged tree self-reported 0.32.93).
**RE-DISPATCH #1 — F2 (applied):** predicate tightened (see Module B paragraph) — the four shapes the reviewer listed are now refused; all existing guard tests stay green; new shapes pinned at helper and AuthConfig level.
**RE-DISPATCH #1 — F4 (applied):** trivial `assert "*" in text` assertions replaced by offending-entry echo assertions (`repr(["*"])` / `repr([origin])`), substantive key-name + `allow_credentials=true` assertions kept.

## What is UNTESTED

- No daemon boot / no 2nd daemon / no subprocess boot harness — the AuthConfig guard is validated in-process via `AuthConfig` construction only (commission fence: no daemon boot). The CORS mount in `daemon/api.py` is unchanged and not exercised here (out of scope).
- Module A: no live daemon / real DB run — tests run on the fenced mock store and tmpdir SQLite fixtures; `docs/usage.md` and the `config.yaml` comment have no automated pin.
- No full-suite sweep: integration re-ran the 4 module test files (211 passed) + `tests/test_api.py::test_health_check` (1 passed) on the merged tree; the earlier adjacent 222-test slice was not re-run post-re-dispatch (the re-dispatch touched only config.py's helper + the version files, and the 4-file suite covers config.py end-to-end); a whole-tree run is tester territory.
- The staged v0.32.96 binary is NOT booted in this lane; the version TRIPLE is verified statically (staged manifest vs `daemon/__init__.py` at the staged tag vs `pyproject.toml`) — the live `/livez` answer is the ceremony lane's boot.
- `uv.lock` was NOT regenerated with `uv sync` (one-line version bump only, per precedent; the shared venv's editable `.pth` points at another worktree).
- Pre-existing docs drift surfaced by Module A and NOT fixed (outside FILES): `docs/hallucination-protection.md:328` still describes "cap-50 loud eviction" (stale since the cap moved to 200, and now also describes the dropped candidate list).
- The `v0.32.95` staged dir remains on disk un-deleted as an open item (see Known risks) — nothing in this lane validated that the ceremony will skip it.

## Known risks

- **AUTH-ON BLAST RADIUS (reviewer F3, MUST reach the ceremony):** any existing **auth-ON** deployment that carries a wildcard-every-origin entry in `auth.allowed_origins` (e.g. `ENSEMBLE_AUTH_ALLOWED_ORIGINS=*`, `https://*`, `*.*`, or one of the port/path/userinfo shapes) now **refuses at config load** (the exit-78 boot-refusal lane). This is the COMMISSIONED INTENT (wildcard CORS + `allow_credentials=true` is the CWE-942 XSRF recipe). Auth OFF is genuinely unaffected: the enabled-gate at `daemon/config.py:7185` precedes the guard at `:7258`, so six host environments that run auth OFF with the by-construction wildcard posture boot byte-identical. Step A (leader, read-only) found NO environment config on this host or in repo templates that pairs `allow_origins '*'` with `credentials` while auth is ON (live uses explicit `https://www.ensem.dev`); an auth-ON deployment NOT covered by that survey must set explicit origins before upgrading.
- **v0.32.95 MUST NEVER BE PROMOTED** — its staged binary self-reports 0.32.93 (no version-slot cut); the promote version gate would fail closed. `/home/nea/agents-ensemble/releases/v0.32.95` is left on disk (not deleted) as an explicit OPEN ITEM for the ceremony lane; its stage tree claim row is marked `state=superseded`; its stage worktree is G3-protected. v0.32.94 was never staged.
- Pre-existing reds (NOT net-new; reproduced identically on base 2b7556dd3): `tests/unit/test_auth_off_gating.py::TestD17InertTables::test_pg_tables_exist_and_stay_empty_while_off`; `tests/unit/test_project_manager_agent.py::TestPromptComposition::{test_soul_cites_rule_for_severity_framing, test_workflow_cites_soul_and_rule}` — 3 failed / 219 passed in the earlier adjacent slice.
- Predicate notes (Module B + F2): the predicate now strips scheme/userinfo/port/path/query/fragment; the port strip fires only on an empty or all-digit suffix (IPv6 bracket hosts are left intact and never match the `*`/`.` set). No false positives are possible — a legitimate origin never contains `*`. `ftp://*` IS refused (the scheme never narrows the check). Both current consumers (`api.py:7850` passes the list to Starlette `allow_origins` with no `allow_origin_regex`; `auth/cookie.py` normalizes via `urlsplit`) treat entries literally, so shapes beyond the bare `*` are inert today — latent risk only if a future change wires `allow_origin_regex`.
- `origin/latest` moved during the first cut (2b7556dd3 → f3a87f1f9 → 150db2d00 → 49ce1a7f4) — each advance was merged before the corresponding push; the re-dispatch base is 49ce1a7f4 and no foreign commit overlaps a module file.
- CN follow-up record 7413d71f: NOT touched (no sonic lane holds `project_cn_add`; only project-manager does) — the leader surfaces the append/close as an open item for the front door/curator.
- Release line carries the inherited stage-only gate (`rollback_safe` posture is the ceremony lane's to report; the promote is NOT this lane's).
- Version triple: v0.32.96 verified equal across the staged manifest (`version`/`binary_version`), `daemon/__init__.py` at the staged tag, and `pyproject.toml` — see How to verify.

## How to verify

On the merged tree — WT=/home/nea/ensemble-src-wt-cn-atcap-cure-cors-star-guard (closed after this handoff; the same content is checked out in the live stage worktree `/home/nea/ensemble-src-wt-stage-v0.32.96`); the worktree `.venv` is a symlink to the shared venv whose editable `.pth` points at ANOTHER worktree, so `PYTHONPATH=$PWD` is REQUIRED:

```
cd /home/nea/ensemble-src-wt-cn-atcap-cure-cors-star-guard
PYTHONPATH=$PWD .venv/bin/python -c "import daemon; print(daemon.__file__, daemon.__version__)"   # must print THIS worktree and 0.32.96
ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD ./scripts/run_tests_scrubbed.sh tests/unit/tools/test_critical_notes.py tests/unit/tools/test_critical_notes_lifecycle.py tests/unit/test_auth_config.py tests/unit/test_auth_config_validation.py -q
  -> 211 passed (observed on tip 2de3182b0)
ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD ./scripts/run_tests_scrubbed.sh tests/test_api.py::test_health_check -q -p no:randomly
  -> 1 passed (observed on tip 2de3182b0; asserts version 0.32.96)
```

- **VERSION TRIPLE (F1 regression guard):** staged manifest `/home/nea/agents-ensemble/releases/v0.32.96/manifest.json` `version` / `binary_version` == `0.32.96`; `git show v0.32.96:daemon/__init__.py` `__version__` == `0.32.96`; `git show v0.32.96:pyproject.toml` `version` == `0.32.96`; `git show v0.32.96:tests/test_api.py` asserts `0.32.96`.
- Refusal sanity: at the cap, `project_cn_add` error contains "Sanctioned cure ladder", `project_cn_supersede`, "NEVER evict or close an OPEN or UNKNOWN defect", "pins have their own cap"; contains no `id=` line and no `summary=` of any stored row; count facts (`cap of 200`, `ACTIVE of`, `total rows`) preserved; rows count never decreases.
- Guard sanity: `AuthConfig(enabled=True, client_id=..., client_secret=..., issuer="https://idp.example.com", allowed_origins=["*"])` raises naming `auth.allowed_origins`, `ENSEMBLE_AUTH_ALLOWED_ORIGINS`, and `allow_credentials=true`; the same for `https://*:443`, `*:8080`, `https://*/path`, `https://*@*`; `allowed_origins=["https://*.example.com"]` and explicit origins construct; `AuthConfig(enabled=False, allowed_origins=["*"])` constructs.
- Old text dead: `grep -c "eviction candidate" daemon/tools/critical_notes.py docs/usage.md` -> 0.
- Module B tests: `TestWildcardOriginCredentialsGuard` in `tests/unit/test_auth_config.py` (F2/F4-amended) + row-5 validation cases in `tests/unit/test_auth_config_validation.py`; new helper test `test_wildcard_helper_detects_new_port_path_userinfo_shapes`.
- Module A rewritten tests: `test_add_at_cap_is_rejected_with_cure_ladder`, `test_cap_refusal_names_no_rows_including_tombstones`, `test_cap_refusal_with_mixed_priority_store_names_no_rows`, `test_refusal_at_cap_names_no_rows`, `test_tombstone_is_never_named_by_the_cap_refusal`.

## Bash-raises used

none — every bash call ran under the default 600 s cap (longest blocking call: 63.1 s, the merged-tree 4-file test run); the FE build, PyInstaller build and stage ran via background `proc` under the same 600 s cap.

## Complexity self-assessment

**low** — first cut: two disjoint single-file changes (A: refusal rewrite + helper retirement + doc/help sync + cap-test rewrites; B: pure predicate helper + enabled-gated validator branch + tests). Re-dispatch #1: one 5-file version-slot cut (precedent 41279abfb) and a bounded predicate/assert tightening — zero schema/migration/dependency changes, zero merge conflicts, no handover raised.
