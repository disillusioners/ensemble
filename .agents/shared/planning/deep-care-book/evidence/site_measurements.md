# Deep Care Book — Chapter Evidence: Site Measurements

**Pinned commit (every citation below is measured at this commit):** `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb`
**Measurement date (UTC):** 2027-01-02T13:34:03Z
**Branch / worktree:** `feature/dcb-ch-measure` @ `/home/nea/ensemble-src-wt-dcb-measure`
**Source of truth for every git read:** `git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:<path>` (local checkout HEAD is a stale maint branch — never measured from it).

---

## A. The book's absence (the chapter table must land in the book's FIRST migration, never retrofitted)

### 1. No deep_care* table in the tree at the pinned sha

Command:
```bash
git -C /home/nea/ensemble-src ls-tree -r --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb | grep -i 'deep_care' || echo "NO MATCHES"
```
Output:
```
NO MATCHES
```
Conclusion: no `deep_care*` path exists anywhere in the tree at the pinned tip.

### 2. No deep_care* table in the live DB (read-only SELECT over pg_class/pg_namespace, public schema)

Command:
```bash
export PGPASSWORD=$(grep '^POSTGRES_PASSWORD=' /home/nea/agents-ensemble/.env | cut -d= -f2); psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -c "SELECT n.nspname, c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname ILIKE 'deep_care%' ORDER BY 1,2;"
```
Output:
```
 nspname | relname | relkind
---------+---------+---------
(0 rows)
```
Conclusion: zero `deep_care*` relations in the `public` schema of `ensemble_prod`.

### 3. No daemon/models/deep_care.py, daemon/services/deep_care.py, daemon/tools/deep_care_tools.py at the pinned sha

Command:
```bash
for f in daemon/models/deep_care.py daemon/services/deep_care.py daemon/tools/deep_care_tools.py; do git -C /home/nea/ensemble-src cat-file -e 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:$f 2>&1 && echo "$f EXISTS" || echo "$f ABSENT"; done
```
Output:
```
fatal: path 'daemon/models/deep_care.py' does not exist in '19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb'
daemon/models/deep_care.py ABSENT
fatal: path 'daemon/services/deep_care.py' does not exist in '19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb'
daemon/services/deep_care.py ABSENT
fatal: path 'daemon/tools/deep_care_tools.py' does not exist in '19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb'
daemon/tools/deep_care_tools.py ABSENT
```
Conclusion: all three deep-care module files are absent at the pinned tip.

### 4. No "deep_care" entry in the tool category registry at the pinned sha

Command:
```bash
git -C /home/nea/ensemble-src grep -n "deep_care" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- 'daemon/tools/_tool_registry.py' 'daemon/tools/*.py'; echo "exit=$?"
```
Output:
```
exit=1
```
Conclusion: zero `deep_care` references in `daemon/tools/` at the pinned tip (no registry entry).

---

## B. The auth fence (the load-bearing half of the design)

### 5. Scope taxonomy and operator grant: daemon/auth/scopes.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/auth/scopes.py | grep -n "SCOPE_TAXONOMY: frozenset\|SCOPE_WILDCARD: str\|SESSION_OPERATOR_SCOPES: frozenset\|BOOTSTRAP_DEFAULT_SCOPES: tuple\|def normalize_scope_list"
```
Output:
```
66:SCOPE_TAXONOMY: frozenset[str] = frozenset(
120:SCOPE_WILDCARD: str = "*"
127:SESSION_OPERATOR_SCOPES: frozenset[str] = SCOPE_TAXONOMY
132:BOOTSTRAP_DEFAULT_SCOPES: tuple[str, ...] = ("auth:admin",)
135:def normalize_scope_list(raw: str | None) -> tuple[str, ...]:
```
Conclusion: `SCOPE_TAXONOMY` @ line 66 (22 scope names — counted via quoted-string extraction of the frozenset body); `SCOPE_WILDCARD` @ line 120 (`"*"`); `SESSION_OPERATOR_SCOPES` @ line 127 (`= SCOPE_TAXONOMY`); `BOOTSTRAP_DEFAULT_SCOPES` @ line 132 (`("auth:admin",)`); `normalize_scope_list` @ line 135 (unknown-name rejection: returns `()` when any scope is not in the taxonomy, line 155-156). Taxonomy is CLOSED in v1 — docstring line 142: "the taxonomy is closed in v1; a typo'd scope must never silently mint an under- or over-privileged token."

Scope-count verification command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/auth/scopes.py | python3 -c "import re,sys;src=sys.stdin.read();m=src[src.index('SCOPE_TAXONOMY: frozenset'):src.index('SCOPE_WILDCARD')];print(len(re.findall(chr(34)+r'[a-z]+:[a-z]+'+chr(34),m)))"
```
Output:
```
22
```

### 6. No deep_care scope at the pinned sha

Command:
```bash
git -C /home/nea/ensemble-src grep -n "deep_care" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/auth/ ; echo "exit=$?"
```
Output:
```
exit=1
```
Conclusion: no `deep_care` scope exists in `daemon/auth/` at the pinned tip.

### 7. AuthContext dataclass: daemon/auth/context.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/auth/context.py | grep -n "AUTH_METHOD_SESSION\|AUTH_METHOD_BEARER\|class AuthContext\|subject: str\|scopes: set\[str\]\|auth_method: str\|OIDC\|owner label"
```
Output:
```
28:#: Auth-method discriminator values (v1). ``session`` = cookie lane,
31:AUTH_METHOD_SESSION = "session"
32:AUTH_METHOD_BEARER = "bearer"
35:@dataclass
36:class AuthContext:
40:        subject: Principal identity — OIDC ``sub`` claim for the session
41:            lane, the owner label (e.g. ``operator-cli``) for bearer rows.
46:        auth_method: ``"session"`` | ``"bearer"`` — which lane produced
56:    subject: str
57:    scopes: set[str]
58:    auth_method: str
```
Conclusion: `AuthContext` @ line 36; `subject` @ line 56 (OIDC `sub` claim for session lane, owner label for bearer rows, per docstring lines 40-41); `scopes` @ line 57 (`set[str]`, granted scope set); `auth_method` @ line 58 (`"session"`/`"bearer"`, lines 31-32 / 47-48).

### 8. require_scope / scope_required: daemon/auth/decorators.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/auth/decorators.py | grep -n "def require_scope\|def scope_required"
```
Output:
```
117:def require_scope(*required: str) -> Callable[[Any], Any]:
160:def scope_required(*required: str) -> Depends:
```
Conclusion: `require_scope` (decorator form) @ line 117; `scope_required` (Depends form) @ line 160.

### 9. Operator-route precedent: daemon/routers/settings.py (flag route)

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/routers/settings.py | grep -n '@router.put(\|dependencies=\[scope_required("settings:write")\]\|EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED\|status_code=403,' | sed -n '1,12p'
```
Output:
```
1003:@router.put(
1006:    dependencies=[scope_required("settings:write")],
1052:            status_code=403,
1054:                    "code": "EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED",
```
Conclusion: the flag's operator route is `PUT /daemon/{key}` @ line 1003 (decorator), scope_required dependency @ line 1006, auth-off refusal (HTTP 403) @ line 1052, refusal code `EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED` @ line 1054. **The ratified plan's cited lines 998/1003/1050/1095 are STALE at this tip — current numbers are 1003/1006/1052/1054.**

### 10. Route-classification default: daemon/auth/route_meta.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/auth/route_meta.py | sed -n '19,21p'
```
Output:
```
* untagged           → oauth2-protected (DEFAULT-DENY). Any route a
  future feature adds without a tag is protected — the safe default
  (AC-23 anti-smuggle).
```
Conclusion: default-deny posture for an untagged route stated at lines 19-21 of `daemon/auth/route_meta.py`.

### 11. scope_required call sites across daemon/routers/ (per-file counts)

Command:
```bash
git -C /home/nea/ensemble-src grep -c "scope_required" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- 'daemon/routers/*.py' | sort; echo "---TOTAL---"; git -C /home/nea/ensemble-src grep -c "scope_required" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- 'daemon/routers/*.py' | awk -F: '{s+=$3} END {print s}'
```
Output:
```
daemon/routers/database.py:2
daemon/routers/engine.py:5
daemon/routers/instances.py:24
daemon/routers/jobs_crud.py:4
daemon/routers/jobs_management.py:10
daemon/routers/jobs_streaming.py:2
daemon/routers/maintenance.py:3
daemon/routers/maintenance_reports.py:3
daemon/routers/mappings.py:4
daemon/routers/mcp_servers.py:10
daemon/routers/messages.py:5
daemon/routers/metrics.py:8
daemon/routers/nest_reports.py:5
daemon/routers/recovery.py:2
daemon/routers/rooms.py:5
daemon/routers/settings.py:8
daemon/routers/sources.py:9
daemon/routers/tool_usage.py:3
daemon/routers/wedge_capture.py:5
daemon/routers/workspace.py:5
---TOTAL---
122
```
Conclusion: 122 `scope_required` call sites across 20 router files at the pinned tip.

### 11a. The per-router scope cage (the house's pinned family manifest)

Pinned manifest location:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | grep -n "PINNED_SCOPE_MANIFEST: dict"
```
Output:
```
63:PINNED_SCOPE_MANIFEST: dict[str, frozenset[str] | str] = {
```
Conclusion: `PINNED_SCOPE_MANIFEST` constant @ line 63.

`_family_of` helper (top-2 path segments):
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | grep -n "def _family_of"
```
Output:
```
252:def _family_of(path: str) -> str:
```
Conclusion: `_family_of` @ line 252; splits the path and takes the top two segments (`/api/instances/{id}/todos` → `/api/instances`).

Header (verbatim):
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | sed -n '56p'
```
Output:
```
#: posture). Families NOT listed here fail the cage.
```
Conclusion: header states verbatim "Families NOT listed here fail the cage." @ line 56.

Rogue-router leg (failure-mode proof):
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | grep -n "def test_rogue_router_fails_loudly"
```
Output:
```
567:    def test_rogue_router_fails_loudly(self):
```
Assertion quote (lines 578-581):
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | sed -n '578,581p'
```
Output:
```
        violations = cage_violations([rogue], dict(PINNED_SCOPE_MANIFEST))
        assert any("UNDECLARED FAMILY" in v and "/api/rogue" in v for v in violations), (
            "the cage must fail loudly on an undeclared mount"
        )
```
Conclusion: `test_rogue_router_fails_loudly` @ line 567; a mount under a family absent from the manifest yields a violation naming `UNDECLARED FAMILY` and `/api/rogue`.

Pipe-form examples:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | grep -n '"/api/maintenance":\|"/api/settings":'
```
Output:
```
71:    "/api/maintenance": "maintenance:read|*",
79:    "/api/settings": "snapshot:write|settings:read|settings:write|*",
```
Conclusion: `/api/maintenance` @ line 71 = pipe-form `maintenance:read|*` (frozenset of scope names); `/api/settings` @ line 79 = pipe-form `snapshot:write|settings:read|settings:write|*`. A family entry is either a frozenset of scope names (every route must declare one) or the literal wildcard `"*"` (D9 v1 explicitly-undeclared posture).

Counts:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/unit/test_router_scope_manifest.py | python3 -c "
import re,sys
src=sys.stdin.read()
start=src.index('PINNED_SCOPE_MANIFEST: dict')
end=src.index('def _family_of')
block=src[start:end]
entries={}
for line in block.splitlines():
    m=re.match(r'\s*(\"/api/[a-zA-Z0-9_-]+\"):\s*(.+),', line)
    if m:
        entries[m.group(1)]=m.group(2).strip()
print('total families:',len(entries))
print('decorated families:',sum(1 for v in entries.values() if v!='\"*\"'))
print('wildcard families:',sum(1 for v in entries.values() if v=='\"*\"'))
print('deep-care families:',[k for k in entries if 'deep' in k])
"
```
Output:
```
total families: 39
decorated families: 21
wildcard families: 18
deep-care families: []
```
Conclusion: 39 families total; 21 decorated (frozenset of scopes), 18 wildcard (`"*"`); **no family whose name begins `/api/deep-care`** (expected none). A new chapter route mounted under `/api/deep-care` would FAIL the cage unless the implementation lane adds a manifest entry in the same commit, and the entry must be the explicit scope rather than the wildcard.

### 12. LIVE: row count of auth_bearer_tokens in ensemble_prod (read-only)

Command:
```bash
export PGPASSWORD=$(grep '^POSTGRES_PASSWORD=' /home/nea/agents-ensemble/.env | cut -d= -f2); psql -h 10.44.0.2 -p 5432 -U ensemble -d ensemble_prod -tAc "SELECT count(*) FROM auth_bearer_tokens;"
```
Output:
```
0
```
Conclusion: `auth_bearer_tokens` has 0 rows in `ensemble_prod` at measurement time.

### 13. LIVE: whether ENSEMBLE_AUTH_ENABLED is set, and to what value, in /home/nea/agents-ensemble/.env

Command:
```bash
grep -n 'ENSEMBLE_AUTH_ENABLED' /home/nea/agents-ensemble/.env
```
Output:
```
126:ENSEMBLE_AUTH_ENABLED=true
```
Conclusion: `ENSEMBLE_AUTH_ENABLED=true` at line 126 of `/home/nea/agents-ensemble/.env` (credential never printed).

---

## C. The house conventions the chapter DDL must honour

### 14. Migration runner comment-strip and semicolon-split rule (daemon/migrations/runner.py)

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/runner.py | sed -n '660,674p'; echo "---DOWN---"; git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/runner.py | sed -n '789,795p'; echo "---UP/DOWN regex---"; git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/runner.py | sed -n '117,120p'; echo "---naive split prose---"; git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/runner.py | sed -n '828,834p'
```
Output:
```
                # Strip full-line ``--`` comments before splitting on
                # ``;`` so semicolons embedded in SQL comments do not
                # break statement boundaries (defensive: see
                # ``20260627_000003_task_is_deferred.sql`` for an
                # in-comment semicolon that previously corrupted the
                # split). Inline (trailing) comments are left alone —
                # they share a line with SQL and so cannot mis-direct
                # the splitter unless they themselves contain ``;``.
                _raw_lines = migration.up_sql.splitlines()
                _code_lines = [ln for ln in _raw_lines if not ln.lstrip().startswith("--")]
                _clean_sql = "\n".join(_code_lines)
                statements = [s.strip() for s in _clean_sql.split(";") if s.strip()]
---DOWN---
                _raw_lines = migration.down_sql.splitlines()
                _code_lines = [ln for ln in _raw_lines if not ln.lstrip().startswith("--")]
                _clean_sql = "\n".join(_code_lines)
                statements = [s.strip() for s in _clean_sql.split(";") if s.strip()]
---UP/DOWN regex---
        up_match = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL)
        down_match = re.search(r"--\s*DOWN\s*\n(.*?)$", content, re.DOTALL)
UP: lines 662-673; DOWN: lines 791-794; regex: lines 118-119. House prose: "The runner's naive split(";") parser does not respect SQL comments, and the .sql files themselves use Postgres-incompatible constructs..." (line 832).

### 15. House DDL template: daemon/migrations/versions/20261020_060000_create_board_tables.sql

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/versions/20261020_060000_create_board_tables.sql | sed -n '1,65p'
```
Output: header prose blocks (lines 1-65) — "Migration: create board tables", "GLOBAL NAMESPACE (D1)", "DUAL-DRIVER NOTES", "WHY EVERY CREATE CARRIES IF NOT EXISTS (MANDATORY)", "RUNTIME-SPLITTER NOTE (defensive)". Column types: `id TEXT NOT NULL PRIMARY KEY` (line 69), timestamps `created_at TEXT NOT NULL` / `updated_at TEXT NOT NULL` (lines 78-79); every string column is TEXT (never VARCHAR), per header line 43-44.

Column-type confirmation:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/versions/20261020_060000_create_board_tables.sql | sed -n '66,82p'
```
Output:
```
-- UP

CREATE TABLE IF NOT EXISTS board_items (
    id TEXT NOT NULL PRIMARY KEY,
    title TEXT NOT NULL,
    body_md TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    project_id TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
    due_at TEXT,
    priority INTEGER,
    linked_job_ids JSON NOT NULL DEFAULT '[]',
    created_by_instance TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
```

### 16. Migration count at the pinned sha, and lexicographically LAST migration filename

Command:
```bash
git -C /home/nea/ensemble-src ls-tree -r --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/migrations/versions/ | grep -E '\.sql$' | wc -l; echo "---LAST---"; git -C /home/nea/ensemble-src ls-tree -r --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/migrations/versions/ | grep -E '\.sql$' | sort | tail -1
```
Output:
```
167
```
```
daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql
```
Conclusion: 167 migration `.sql` files at the pinned tip; lexicographically last filename is `20270102_120000_add_board_quick_ref_columns.sql` — the implementation lane must come after this prefix.

### 17. Board template index-name convention (idx_<table>_<col>) and 3-site lockstep rule + parity test file:line

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/migrations/versions/20261020_060000_create_board_tables.sql | grep -n "CREATE INDEX" ; echo "---parity test---"; git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:tests/migration/test_board_index_parity.py | sed -n '3,11p'
```
Output:
```
82:CREATE INDEX IF NOT EXISTS idx_board_items_status_updated
85:CREATE INDEX IF NOT EXISTS idx_board_items_updated_at
88:CREATE INDEX IF NOT EXISTS idx_board_items_project_id
91:CREATE INDEX IF NOT EXISTS idx_board_items_due_at
102:CREATE INDEX IF NOT EXISTS idx_board_notes_item_id_ts
111:CREATE INDEX IF NOT EXISTS idx_board_item_tags_tag_item
```
```
The board's schema has THREE index sites that must stay in lockstep
(phase1-plan §4.1, D7 — the resource_monitor precedent):

  (a) the SQLModel ``__table_args__`` of the three board models — the
      canonical source for the PG ``create_all`` path;
  (b) the ``CREATE INDEX`` statements in
      ``daemon/migrations/versions/20261020_060000_create_board_tables.sql``
      — the SQLite persistent record;
  (c) the expected set asserted in THIS file.
```
Conclusion: index-name convention `idx_<table>_<col>` (lines 82-111 of the migration); 3-site lockstep rule (migration + model `__table_args__` + parity test) documented in `tests/migration/test_board_index_parity.py` lines 3-11.

### 18. House comment on the index-name divergence trap (Field(index=True) generating ix_ while hand-written SQL uses idx_)

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:.agents/shared/planning/pok-write-gate/evidence-rederiv-2026-11-24/fig1-rag-inventory.tsv | grep -n "index-naming-trap"
```
Output:
```
7172:sqlmodel-dual-driver-index-naming-trap.md	2026-10-11T10:52:25.203689+00:00	1053	ddf98122f3aa830f9f9f1ec297e6d37e0a6c3372804d5ab02013f44a95182a66	# Dual-driver index-naming trap for new SQLModel tables  Source: e8a61da3 stored_watches craftsmanship review (project: agents-ensemble).  SQLModel `Field(index=True)` auto-generates SQLAlchemy defaul
```
Conclusion: trap recorded at `fig1-rag-inventory.tsv:7172` — `Field(index=True)` auto-generates an `ix_*` index name while hand-written SQL uses `idx_*`, causing a dual-driver index-name divergence. (Also corroborated in `.agents/shared/planning/ari-tools/decisions.md` line 96 / 504, RD-2.)

---

## D. The version stamp (the chapter's begin/end version)

### 19. daemon/__init__.py — running version constant

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/__init__.py | grep -n "__version__"
```
Output:
```
3:__version__ = "0.33.20"
```
Conclusion: `__version__ = "0.33.20"` at `daemon/__init__.py:3`.

### 20. CHANGELOG.md — per-version section heading shape, and the two version-key defect entries

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:CHANGELOG.md | sed -n '9p;59p;73p'
```
Output:
```
## [v0.33.20] — 2027-01-02 — the disk-watchdog rule-3 in-flight census's OWNER leg is re-aligned with the house's APPROVED rule 3: the house's ENGAGED owner set {running, waiting_children, idle, paused} and the house's 6 h idle grace, so a wedged or abandoned owner can NO LONGER hold the census (stage-only, NO promote)
## [v0.33.16] — 2027-01-01 — the v-branch FAILS CLOSED: `str.isdigit()` is true for 128 code points `int()` REJECTS, so a v-prefixed tag carrying one RAISED `ValueError` where the base returned a rank-0 key — and the `## [v0.33.15]` entry's "Public behaviour for every existing input is unchanged" is CORRECTED as OVER-BROAD (stage-only, NO promote)
## [v0.33.15] — 2027-01-01 — the "v" prefix no longer defeats the semantic version key: every house release tag starts with "v", so ALL of them fell to the LEXICAL rank and "v0.33.9" beat "v0.33.13" — the newest-staged rule could name a release OLDER than live, and AUTHORISE A DOWNGRADE (stage-only, NO promote)
```
Conclusion: section-heading shape is `## [vX.Y.Z] — YYYY-MM-DD — <title>`. The "v" prefix defeating the semantic version key is recorded at line 73 (`## [v0.33.15]`); the non-digit version string raising `ValueError` is recorded at lines 59/63/64 (`## [v0.33.16]`, including the correction that `str.isdigit()` is true for 128 code points `int()` rejects).

### 21. Git release tags on this host, and the shape of a change list between two recent release tags

Command:
```bash
git -C /home/nea/ensemble-src tag -l 'v0.33.*' | sort -V | tail -10; echo "---count---"; git -C /home/nea/ensemble-src tag | wc -l; echo "---between v0.33.19 and v0.33.20---"; git -C /home/nea/ensemble-src rev-list --count v0.33.19..v0.33.20; git -C /home/nea/ensemble-src diff --stat v0.33.19 v0.33.20 | tail -5
```
Output:
```
v0.33.8
v0.33.9
v0.33.11
v0.33.13
v0.33.15
v0.33.16
v0.33.17
v0.33.18
v0.33.19
v0.33.20
```
```
462
```
```
8
8
10 files changed, 698 insertions(+), 46 deletions(-)
```
Conclusion: 462 tags on this host; 10 recent `v0.33.*` tags shown. Between `v0.33.19` and `v0.33.20`: 8 commits, diff --stat = 10 files changed, 698 insertions(+), 46 deletions(-).

### 22. LIVE HOST: the release journal, two copies (PATH A vs PATH B)

**PATH A — the LIVE install:** `/home/nea/agents-ensemble/releases/state.json`

Command:
```bash
python3 -c "
import json
d=json.load(open('/home/nea/agents-ensemble/releases/state.json'))
print('current:', d.get('current'))
print('previous:', d.get('previous'))
print('in_flight:', d.get('in_flight'))
print('history entries:', len(d.get('history',[])))
h=d.get('history',[])
if h:
    last=h[-1]
    print('last history ts:', last.get('ts'))
    print('last history event:', last.get('event'))
    print('last history detail (trunc):', str(last.get('detail',''))[:160])
"
echo "--- releases dir (PATH A) ---"; ls /home/nea/agents-ensemble/releases/ | head -5; echo "..."; ls /home/nea/agents-ensemble/releases/ | grep -E 'current|journal-history|state.json' ; ls /home/nea/agents-ensemble/releases/journal-history | wc -l
```
Output:
```
current: v0.33.17
previous: v0.33.16
in_flight: None
history entries: 175
last history ts: 2027-01-02T13:02:27Z
last history event: history_rotated
last history detail (trunc): dropped=2; range=2027-01-01T08:32:39Z..2027-01-01T08:32:39Z; archive=releases/journal-history/2027-01-02T13:02:27Z.000000.json; reason=byte-ceiling(65536)
```
```
current -> v0.33.17
journal-history
state.json
state.json.bak-stabletarget-20270102T073637Z
... (plus v0.32.x/v0.33.x release dirs, backups)
```
Conclusion (PATH A): `current=v0.33.17`, `previous=v0.33.16`, `in_flight=null`, 175 history entries, last history entry `2027-01-02T13:02:27Z` event `history_rotated` (rotation reason `byte-ceiling(65536)`, archive `releases/journal-history/2027-01-02T13:02:27Z.000000.json`). Releases dir carries `current` symlink + `journal-history/` + `state.json` + backups.

**PATH B — the SOURCE CHECKOUT:** `/home/nea/ensemble-src/releases/state.json`

Command:
```bash
python3 -c "
import json
d=json.load(open('/home/nea/ensemble-src/releases/state.json'))
print('current:', d.get('current'))
print('previous:', d.get('previous'))
print('in_flight:', d.get('in_flight'))
print('history entries:', len(d.get('history',[])))
h=d.get('history',[])
if h:
    last=h[-1]
    print('last history ts:', last.get('ts'))
    print('last history event:', last.get('event'))
    print('last history detail (trunc):', str(last.get('detail',''))[:160])
"
echo "--- releases dir (PATH B) ---"; ls /home/nea/ensemble-src/releases/
```
Output:
```
current: None
previous: None
in_flight: None
history entries: 3
last history ts: 2026-12-23T18:56:54Z
last history event: staged
last history detail (trunc): release v0.32.140 staged at /home/nea/ensemble-src/releases/v0.32.140 (rollback_safe=true source=explicit=true) — awaiting ceremony (promote.sh owns current)
```
```
state.json
v0.32.140
```
Conclusion (PATH B): `current=null`, `previous=null`, `in_flight=null`, 3 history entries, last history entry `2026-12-23T18:56:54Z` event `staged`.

**THE COMPARISON IS THE FINDING:** PATH A and PATH B DISAGREE. PATH A carries live pointers (`current=v0.33.17`, `previous=v0.33.16`) and a long history (175 entries); PATH B carries null pointers and a short old history (3 entries, last `2026-12-23`). PATH A is the LIVE journal; PATH B is a STALE WORKING-CHECKOUT ARTIFACT.

**THE REASON PATH A LAGS THE TREE IS BY DESIGN, NOT STALENESS:** the tree's version constant at the pinned tip is `0.33.20` (item 19) while PATH A's `current` pointer is `v0.33.17`, because the `v0.33.20` cut is STAGED but NOT PROMOTED and the journal records PROMOTES. The journal is therefore the AUTHORITY ON WHAT IS PROMOTED, and NOT a stale copy — and the PATH SELECTION is the hazard a reader must get right.

---

## E. The book's own surfaces and seat precedents

### 23. empress_lovely_care service: flag accessor lines

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/services/empress_lovely_care.py | grep -n "ENV_VAR =\|MANAGED_KEY =\|async def is_empress_lovely_care_enabled\|def cached_flag_state\|def invalidate_cache\|async def reverify_at_boot\|def reset_for_tests"
```
Output:
```
75:ENV_VAR = "Empress_Lovely_Care"
78:MANAGED_KEY = "empress_lovely_care.enabled"
355:async def is_empress_lovely_care_enabled() -> FlagState:
396:def cached_flag_state() -> FlagState:
408:def invalidate_cache() -> None:
515:async def reverify_at_boot() -> FlagState:
580:def reset_for_tests() -> None:
```
Conclusion: async canonical accessor `is_empress_lovely_care_enabled` @ line 355; sync cache-only accessor `cached_flag_state` @ line 396; `invalidate_cache` @ line 408; `reverify_at_boot` @ line 515; `reset_for_tests` @ line 580; `MANAGED_KEY = "empress_lovely_care.enabled"` @ line 78; `ENV_VAR = "Empress_Lovely_Care"` @ line 75.

### 24. board seat-gate precedent: daemon/tools/board_tools.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/tools/board_tools.py | grep -n "BOARD_AUTHORIZED_AGENTS: frozenset\|BOARD_READ_AUTHORIZED_AGENTS: frozenset\|def _is_board_authorized\|def _is_board_read_authorized"
```
Output:
```
141:BOARD_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari"})
150:BOARD_READ_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari", "futurer"})
168:def _is_board_authorized(agent_id: str) -> bool:
190:def _is_board_read_authorized(agent_id: str, agent_tag: str | None = None) -> bool:
```
Conclusion: `BOARD_AUTHORIZED_AGENTS` (write) @ line 141 = `{"ari"}`; `BOARD_READ_AUTHORIZED_AGENTS` @ line 150 = `{"ari", "futurer"}`; helpers `_is_board_authorized` @ line 168 and `_is_board_read_authorized` @ line 190.

### 25. views_auth precedent: daemon/tools/views_auth.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/tools/views_auth.py | grep -n "VIEW_WRITE_AGENTS:\|BOARD_LINK_AGENTS:\|VIEW_QA_AGENTS:\|def _is_views_authorized"
```
Output:
```
67:VIEW_WRITE_AGENTS: frozenset[str] = frozenset({"ari"})
77:BOARD_LINK_AGENTS: frozenset[str] = frozenset({"ari"})
85:VIEW_QA_AGENTS: frozenset[str] = frozenset({"ari"})
88:def _is_views_authorized(agent_id: str, allowed_agents: frozenset[str]) -> bool:
```
Conclusion: authorized-agent sets `VIEW_WRITE_AGENTS` @ line 67, `BOARD_LINK_AGENTS` @ line 77, `VIEW_QA_AGENTS` @ line 85 (all `{"ari"}`); helper `_is_views_authorized` @ line 88.

### 26. Tool-registry registration sites: daemon/tools/_tool_registry.py

Command:
```bash
git -C /home/nea/ensemble-src grep -n "^DYNAMIC_TOOL_NAMES: frozenset\|^PRIVILEGED_TOOL_CATEGORIES: frozenset\|^CATEGORY_MODULES: dict\|\"board\": \"daemon.tools.board_tools\"" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/tools/_tool_registry.py
```
Output:
```
26:DYNAMIC_TOOL_NAMES: frozenset[str] = frozenset({
671:    "board",
562:PRIVILEGED_TOOL_CATEGORIES: frozenset[str] = frozenset({
1454:CATEGORY_MODULES: dict[str, str | list[str]] = {
1514:    "board": "daemon.tools.board_tools",
```
Conclusion: `DYNAMIC_TOOL_NAMES` @ line 26 (includes `"board"` @ line 671); `PRIVILEGED_TOOL_CATEGORIES` @ line 562; `CATEGORY_MODULES` @ line 1454 (includes `"board": "daemon.tools.board_tools"` @ line 1514).

### 27. Model-registration site: daemon/manager.py late-import block (board) + create_all

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/manager.py | sed -n '1144,1156p'; echo "---create_all---"; git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/manager.py | grep -n "SQLModel.metadata.create_all(self._engine)" | head -1
```
Output:
```
        # ari-tools Phase 1 (the Workbook): register the 3 board tables
        # BEFORE create_all so the PG boot path lands them on existing PG
        # databases (SQLModel.metadata.create_all is the PG
        # source-of-truth per the app_settings / resource_monitor
        # precedent). Brand-new tables need no
        # ``_ensure_postgres_columns`` mirror. The SQLite path is the
        # migration runner below
        # (20261020_060000_create_board_tables.sql).
        from .models.board import (  # noqa: F401  # ari-tools P1: register before create_all
            BoardItem,
            BoardNote,
            BoardItemTag,
        )
```
```
1357:        SQLModel.metadata.create_all(self._engine)
```
Conclusion: late-import block registering `BoardItem`/`BoardNote`/`BoardItemTag` @ lines 1152-1156; `SQLModel.metadata.create_all(self._engine)` @ line 1357. House note: brand-new tables need no `_ensure_postgres_columns` mirror (lines 1148-1149).

### 28. Guideline home: daemon/tools/guidelines.py

Command:
```bash
git -C /home/nea/ensemble-src show 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb:daemon/tools/guidelines.py | sed -n '44,48p'; echo "---guideline files---"; git -C /home/nea/ensemble-src ls-tree -r --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- docs/guidelines/ | sort
```
Output:
```
    2. elif sys.frozen:  Path(sys.executable).parent / "guidelines"
       → releases/<v>/guidelines/
    3. else (dev):       Path(__file__).resolve().parents[2] / "docs"
       / "guidelines" → <repo>/docs/guidelines/
```
```
docs/guidelines/README.md
docs/guidelines/TEMPLATE.md
docs/guidelines/guideline-absent-config-neutral.md
docs/guidelines/guideline-air-gapped-audit-lane.md
docs/guidelines/guideline-ari-room.md
docs/guidelines/guideline-disk-watchdog-trigger-matrix.md
docs/guidelines/guideline-ephemeral-split.md
docs/guidelines/guideline-fail-closed-census-gate.md
docs/guidelines/guideline-live-views-passcode.md
docs/guidelines/guideline-live-views-standalone.md
docs/guidelines/guideline-memoir-reflection-lane.md
docs/guidelines/guideline-notify-user-bounds.md
docs/guidelines/guideline-pok-durable-vs-rolling-state.md
docs/guidelines/guideline-prompt-reload-compact-note.md
docs/guidelines/guideline-ram-guard-contained-retirement.md
docs/guidelines/guideline-three-team-routing.md
docs/guidelines/guideline-tmp-unattended-sweep.md
docs/guidelines/guideline-turn-step-budget-guard.md
docs/guidelines/guideline-wedge-notice-kill-switch.md
```
Conclusion: guidelines payload resolves from `<repo>/docs/guidelines/` in dev mode (line 46-48); 19 guideline files present at the pinned tip (README.md + TEMPLATE.md + 17 `guideline-*.md`).

---

*End of receipt. Every citation above is measured at pinned commit `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb`.*
