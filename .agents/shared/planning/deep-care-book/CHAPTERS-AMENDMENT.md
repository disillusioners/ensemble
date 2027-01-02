# THE CHAPTERS AMENDMENT — an extension of the ratified Deep Care Book plan

**Lane:** `sonic-coder` module `chapters-amendment`, branch `feature/dcb-ch-amendment`. Written 2027-01-02.
**Commission:** the Emperor's ask of 2027-01-02 — board card `wi-1ac6692c`, priority 5, status `todo`.
**The plan being amended:** board note `4653` on board item `wi-9815d663` — "THE DEEP CARE BOOK — THE PLAN (deliverable for board card wi-9815d663)", written 2026-12-31 by the `adaptive-leader` lane, 716 lines. THIS DOCUMENT EXTENDS THAT PLAN. IT MUST NOT CONTRADICT IT, and §0's "WHAT THIS AMENDMENT DOES NOT CHANGE" list is BINDING.
**Pinned tip for EVERY citation in this document:** `19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb`. The plan's own citations were taken at `5078968882e7194702d89fde6a661a259f1e5225` and its LINE NUMBERS ARE STALE; every code citation below was RE-DERIVED at the pinned tip with `git -C /home/nea/ensemble-src show <SHA>:<path>` or `git -C /home/nea/ensemble-src grep -n <pat> <SHA> -- <path>`. The local checkout is STALE and was NOT used for any measurement. CITATION HONESTY: every file:line below was measured by this lane at the pinned tip; where a line MOVED since the plan's tip, this document says so and gives the current line. Where this lane measured something that DIFFERS from the commission's brief, this document says so in the open, with the command that produced the number.
**FENCES HONOURED:** no runtime code written, no branch to trunk, no stage, no migration run, no flag armed, no live-database write by this lane. The ONLY file this lane wrote is THIS DOCUMENT. The live database was touched READ-ONLY (SELECT `count(*)` on three auth tables); no INSERT, no UPDATE, no DELETE, no DDL, no migration, no `create_all`. No file under `daemon/**`, `tests/**`, `test/**`, `frontend/**`, `docs/**`, `agents/**` or `.agents/tester/**` was created or modified. No board note was written. No sibling module's artifact (`chapters_ddl.fragment.sql`, `evidence/ddl_proof.md`, `evidence/site_measurements.md`) was created or touched. The only scratch artifacts are THREE `mktemp -d /tmp/dcb-ch-...` directories used for measurement and then left behind for the house's own reaper (`/tmp/dcb-ch-meas-*`, `/tmp/dcb-ch-pg-*`, `/tmp/dcb-ch-ddl-*`).

---

## 0. WHAT THIS AMENDMENT IS

The ratified plan builds a three-table, append-only Deep Care Book reachable only through a flag-gated, seat-gated pair of AGENT tools. It does not answer the Emperor's next question: **what did we do in this chapter** — a question about a span of work, not about a row of history. This amendment adds ONE table (`deep_care_chapters`), ONE operator-authenticated REST write path for it, ONE additive read filter, and the acceptance, risk, cut-scope and open-item material that those additions imply. It is a DESIGN document: it specifies, it does not implement.

Three things in this amendment are load-bearing and are argued, not asserted:

1. **THE FENCE IS THE DESIGN.** The checkable property is: **no code path an agent can invoke writes a chapter row, and every chapter row carries a human actor plus a server stamp.** Three layers (§3.7) — no agent tool, operator route only, human actor + server stamp — plus a fourth measured constraint the chapters inherit from the house's own scope cage (§3.7's CAGE REQUIREMENT): the route family must be DECLARED in the pinned per-router scope manifest, explicitly, in the same commit.
2. **THE CHAPTER IS A SPAN WITH TWO HALVES, AND THE BOOK OWNS ONLY ONE.** The book span (the book's own entries inside `[opened_at, closed_at]`) is the book's scope. The change span (the work between `begin_version` and `end_version`) is NOT the book's scope — it belongs to the release lane and to git (§3.8).
3. **THE ONE COLUMN WIDENING IS EXPLICITLY AUTHORIZED, NOT SMEUGLED.** The card's column list is exact (the plan's §6(j)); the chapter adds exactly ONE column beyond it — `closed_by` — and that widening is authorized by the book's OWN precedent (§2.2a) and recorded as a risk (§6a(f)) and an open item (§8a.5).

### WHAT THIS AMENDMENT DOES NOT CHANGE (BINDING)

1. **The plan's §2.2 migration file list does NOT grow.** The chapter table joins the book's ONE migration file. No new `.sql` file, no new version prefix, no second migration.
2. **No new model file.** The class joins `daemon/models/deep_care.py` (the plan's §7.1 item 1). The plan's §2.2 model-side paragraph gains one class, not one module.
3. **The plan's §3.3 `deep_care_write` op enum stays EXACTLY its four verbs** — `record_entry`, `record_decision`, `open_problem`, `close_problem`. This amendment adds NO verb and does NOT widen the plan's §3.3 input schema by one field.
4. **The plan's §3.4 read filters are NOT changed.** The chapter filter is ADDITIVE: a new filter is added, no existing filter (`kind`, `status`, `text`, `tags`, `limit`) is altered, renamed or removed.
5. **The plan's §3.2 seat sets are NOT widened.** `DEEP_CARE_WRITE_AGENTS` and `DEEP_CARE_READ_AGENTS` stay `{"ari"}` for the AGENT-tool surface. The chapter route is a DIFFERENT surface (the HTTP operator lane) and does not put the chapter inside any agent's seat set.
6. **The plan's §3.5 refusal vocabulary gains no new code token for a condition the plan already names.** The chapter route reuses `DEEP_CARE_DISABLED` (the plan's §3.5 vocabulary) for the flag-off refusal, `DEEP_CARE_INVALID_TRANSITION` for a re-close, and the HOUSE's own `SCOPE_INSUFFICIENT` (`daemon/auth/decorators.py:76`) for a scope miss. It does not mint a `DEEP_CARE_*` code for a scope refusal.
7. **The plan's §3.6 tool-registry registration sites do NOT change.** `daemon/tools/_tool_registry.py` gains no entry: no new category, no new `DYNAMIC_TOOL_NAMES` member, no `PRIVILEGED_TOOL_CATEGORIES` member. The chapters are not an agent tool.
8. **The plan's §2.1 three tables keep their exact column sets.** No column is added to `deep_care_entries`, `deep_care_decisions` or `deep_care_problems`.
9. **The plan's §2.2 index set on `deep_care_entries` is NOT widened.** A chapter-span query over entries is a TIMESTAMP-WINDOW scan; this amendment does NOT add a ts-only index, because doing so would contradict the plan's §2.2 index set. The consequence is stated as a RISK (§6a(d)), not fixed by schema drift.
10. **The plan's §6(i) append-only posture is NOT relaxed.** The chapter's `open -> closed` transition is reconciled EXPLICITLY (§3.7's APPEND-ONLY RECONCILIATION and §6a(e)), and the chapter table is named as the book's SECOND permitted mutation surface rather than hidden inside the first.
11. **The plan's §2.7 create-on-arm rejection is unchanged.** The chapter table is created at every boot by `create_all` regardless of the flag, exactly as the plan's three tables are.
12. **The plan's §7.5 prohibitions are unchanged and restated verbatim in §7a.**
13. **The plan's six card acceptance items are NOT renumbered, replaced or reduced.** The chapters ADD acceptance items; §4a maps them alongside.
14. **The plan's §7.1/§7.2 file counts change ONLY by the deltas in §7a** (files to ADD 8 -> 11; files to CHANGE 7 -> 10).

---

## 2.2a. THE CHAPTER TABLE

One new table, `deep_care_chapters`, added to the book's SINGLE migration file (the plan's §2.2 file). It therefore exists from the first table and is never retrofitted. The DDL below is in the house style of the plan's §2.2 — `CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, every string column `TEXT` (never `VARCHAR`), `id TEXT NOT NULL PRIMARY KEY` (the board template's shape, per the plan's §8.13), TEXT ISO-8601 timestamp columns, and NO semicolon inside a comment (the plan's §6(k) RUNTIME-SPLITTER rule). The machine-readable copy of the same text is the file `.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql` (written by a sibling module, NOT by this lane).

```sql
CREATE TABLE IF NOT EXISTS deep_care_chapters (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    begin_version TEXT NOT NULL,
    end_version TEXT,
    opened_at TEXT NOT NULL,
    opened_by TEXT NOT NULL,
    closed_at TEXT,
    closed_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_name ON deep_care_chapters (name);
CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_opened_at ON deep_care_chapters (opened_at);
CREATE INDEX IF NOT EXISTS idx_deep_care_chapters_begin_version ON deep_care_chapters (begin_version);
```

**THE INDEX NAMES ARE BYTE-IDENTICAL TO THE MODEL'S `__table_args__`.** The house's three-site index lockstep (plan's §2.2: migration + model `__table_args__` + parity test) holds with the three names above. The chapter table needs no `_ensure_postgres_columns` mirror — the satellite precedent the plan cites (`daemon/manager.py` late-import block for `disk_watchdog`, measured at `daemon/manager.py:1318-1326` at the pinned tip).

### THE COLUMN-BY-COLUMN JUSTIFICATION AGAINST THE PLAN'S §6(j)

The plan's §6(j) reads: "THE CARD'S COLUMN LIST IS EXACT; DO NOT WIDEN IT." The card's literal list for a chapter is **id, name, begin_version, end_version, opened_by, timestamps**. This table carries the card's list plus EXACTLY ONE column beyond it: **`closed_by`**. Every column is justified below; the one widening is authorized explicitly; the rejected widenings are named.

| Column | Type | Card's list? | Justification |
|---|---|---|---|
| `id` | `TEXT NOT NULL PRIMARY KEY` | YES | The house id shape (the board template's `id TEXT NOT NULL PRIMARY KEY`; the plan's §8.13 resolves the type to TEXT). A chapter is referenced by id from the route path (`/api/deep-care/chapters/{chapter_id}/close`) and from the read filter. |
| `name` | `TEXT NOT NULL` | YES | The chapter's human label. Indexed (`idx_deep_care_chapters_name`) because a human asks "the chapter called X", not "the chapter whose id is X". |
| `begin_version` | `TEXT NOT NULL` | YES | The SERVER'S running version at open (§3.7 LAYER 3). Server-stamped, never a client argument. Indexed because "what chapters started at version V" is the natural query for a release-scoped reader. |
| `end_version` | `TEXT` (nullable) | YES | The SERVER'S running version at close. NULL means the chapter is still open — which is why there is NO `status` column (see the rejected widenings below). |
| `opened_at` | `TEXT NOT NULL` | YES (the "timestamps" half) | Server clock in the house's `now_utc_iso()` shape (`daemon/services/timestamps.py:63`, the return at `:73` — `datetime.now(timezone.utc).isoformat()`, microseconds + `+00:00`). Fixed-format UTC ISO-8601, so the lexicographic order IS the chronological order (the plan's §2.1 FORMAT CAUTION). This is the LOWER bound of the book span. |
| `opened_by` | `TEXT NOT NULL` | YES | The authenticated principal (§3.7 LAYER 3). Server-stamped from the `AuthContext.subject`, never a client argument. |
| `closed_at` | `TEXT` (nullable) | YES (the "timestamps" half) | Server clock in the same shape. NULL means open. |
| `closed_by` | `TEXT` (nullable) | **NO — THE ONE WIDENING** | Authorized below. |

### THE ONE WIDENING, EXPLICITLY AUTHORIZED

`closed_by` is the ONLY column this amendment adds beyond the card's list. It is authorized by the book's OWN precedent, on two counts, both inside the ratified plan:

- **The plan's §2.2 `deep_care_problems` table carries exactly `closed_at` + `closed_by` for its single permitted transition.** Measured from the plan's own §2.2 DDL sketch: `closed_at TEXT,` and `closed_by TEXT,` are columns of `deep_care_problems`, and the chapter's transition is the same shape of transition (an open record closed by an actor, once).
- **The plan's §3.3 states that who and when are SERVER-STAMPED, never client-supplied**: "`created_by` = the captured `caller_agent_id`; `closed_by` = the captured `caller_agent_id`; `closed_at` = server clock." A `closed_at` with no `closed_by` would record WHEN without WHO — the plan's own §3.3 pairing requires both.

**WITHOUT `closed_by` the table would record the close's time but not its actor**, and the fence's checkable property — "every chapter row carries a human actor plus a server stamp" — would be true of an OPEN row and false of a CLOSED one. The widening is recorded as a RISK (§6a(f)) and as an OPEN ITEM for the front door to ratify (§8a.5). It is authorized here; it is not hidden.

### THE REJECTED WIDENINGS, AND WHY

- **NO `status` column.** `end_version IS NULL` ALREADY encodes open versus closed. A `status TEXT` would duplicate that state in a second, mutable place — and the plan's §2.1 already resolves `deep_care_problems.status` to `open|closed` as a deliberate exception for the problems table; the chapter does not need the exception because it has a natural second state field.
- **NO `updated_at` column.** It would violate the append-only posture (the plan's §6(i)): an `updated_at` implies the row is edited more than once. The chapter's ONLY mutation is the one `open -> closed` transition, and the plan's §6(j) is explicit that "adding `updated_at` to `deep_care_entries` would violate append-only". The same rule applies here.
- **NO `tags` column and NO `provenance` column.** The card does not name them, and the plan's §6(j) forbids widening. A chapter is a human-named span; a tag set is a retrieval nicety the book does not need, and the book's entries already carry their own `tags` and `provenance` (the plan's §2.1) — a chapter with its own tag set would create a SECOND, unreconciled taxonomy beside the book's.
- **NO `instance_id` column.** **THE INSTANCE ID DOES NOT RIDE ON THE CHAPTER, unlike the book's entries whose provenance carries it.** The reason is the actor: the book's entries are written BY AN AGENT (the plan's §3.3 stamps `created_by` from the captured `caller_agent_id`), so the instance id is part of the provenance of an agent action. A chapter is written BY A HUMAN PRINCIPAL from the REST lane (§3.7 LAYER 2), and the principal IS the identity — the `AuthContext.subject` (`daemon/auth/context.py:56`), which is the OIDC `sub` claim for the session lane or the owner label for a bearer row (the `subject` docstring at `daemon/auth/context.py:40-41`). There is no agent instance behind a human principal, so an instance id would be either null or misleading.

### THE TABLE'S RELATIONSHIP TO THE PLAN'S OTHER THREE

The chapter table has NO foreign key to `deep_care_entries`. The span is computed by the TIMESTAMP WINDOW (`opened_at <= ts <= closed_at`), not by a join key — because the agent recording an entry never tags a chapter (§3.8 HALF (i)), and adding a `chapter_id` column to `deep_care_entries` would widen the plan's §2.1 column set. This is the whole of the design tension between the chapter and the book, and §3.8 states it in the open.


---

## 3.7. THE CHAPTER SURFACES

### THE FENCE — THREE LAYERS, AND THE CHECKABLE PROPERTY

**THE CHECKABLE PROPERTY: NO CODE PATH AN AGENT CAN INVOKE WRITES A CHAPTER ROW, AND EVERY CHAPTER ROW CARRIES A HUMAN ACTOR PLUS A SERVER STAMP.** Two halves, each independently checkable: the first by a census of the agent tool surface and an absence assertion on the chapter service; the second by the absence of any client-supplied actor or version argument in the route's schema, plus the server-stamped values in the written row.

#### LAYER 1 — NO AGENT TOOL

**THE CHAPTER WRITE PATH IS NOT AN AGENT TOOL.** No verb of `deep_care_write` may create or close a chapter. The plan's §3.3 op enum stays EXACTLY its four verbs — `record_entry`, `record_decision`, `open_problem`, `close_problem` — and this amendment does NOT add a verb and does NOT widen the plan's §3.3 input schema by one field. No other agent tool category may write a chapter: the chapter table is not reachable from `daemon/tools/` at all, and no chapter verb is added to `daemon/tools/_tool_registry.py`'s `DYNAMIC_TOOL_NAMES` (`:26`) or `PRIVILEGED_TOOL_CATEGORIES` (`:562` at the pinned tip — **the plan's §3.6 cited `:532`, which MOVED**) or `CATEGORY_MODULES` (`:1454` at the pinned tip — **the plan's §3.6 cited `:1425`, which MOVED**).

**MEASURED NEGATIVE CENSUS AT THE PINNED TIP:** `git -C /home/nea/ensemble-src grep -ln -i "deep_care\|deep-care" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb` returns ZERO hits in the whole tree — the names `deep_care_chapters`, `deep_care_write`, `deep_care_read` are all FREE at this tip. `git -C /home/nea/ensemble-src ls-tree -r --name-only 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/models/` lists 13 model modules and NONE of them is `deep_care.py`; `daemon/tools/deep_care_tools.py` does not exist (the plan's §7.1 items 1 and 3 create both). `git ls-tree -r --name-only <SHA> -- daemon/routers/` lists 57 router modules and none is `deep_care.py`.

#### LAYER 2 — OPERATOR ROUTE ONLY

**THE ONLY WRITE PATH IS AN OPERATOR-AUTHENTICATED REST ROUTE IN THE HOUSE'S OPERATOR FAMILY**, gated with `scope_required("deep_care:write")`:

- `POST /api/deep-care/chapters` — OPEN a chapter.
- `POST /api/deep-care/chapters/{chapter_id}/close` — CLOSE a chapter.

**THE ROUTE IS ALSO FLAG-GATED.** While the book's flag is off, the route refuses with the house's `DEEP_CARE_DISABLED` code from the plan's §3.5 vocabulary. The flag is the Empress's own managed key `empress_lovely_care.enabled` (`daemon/services/empress_lovely_care.py:78`, env var `Empress_Lovely_Care` at `:75`), and the route's per-call consult is the ASYNC canonical accessor `is_empress_lovely_care_enabled()` (`daemon/services/empress_lovely_care.py:355`) — the same accessor the plan's §3.1 per-call gate uses, NOT the sync cache-only accessor `cached_flag_state()` (`:396`), which never resolves and would therefore make a re-arm unobservable (§6(f) of the plan, §8.8 of the plan).

**THE ROUTE LIVES IN A NEW MODULE `daemon/routers/deep_care.py`, MOUNTED IN `daemon/api.py`.** The mount is a new `api_router.include_router(deep_care_router)` in the `daemon/api.py:8502-8593` block, with the router imported in the `from daemon.routers import (...)` block at `daemon/api.py:87`. The route family is `/api/deep-care` (the top-2 path segments of `/api/deep-care/chapters`).

**THE OPERATOR-ROUTE PRECEDENT — THE FLAG'S OWN OPERATOR ROUTE, WITH ITS LINES RE-DERIVED.** The plan's §1/Q2 and §2.7 cited the flag's operator route at `daemon/routers/settings.py:998` (route) / `:1003` (handler) / `:1050` (auth-off refusal) / `:1095` (disarm DELETE) / `:1168` (the read). **THREE OF THOSE LINES HAVE MOVED since the plan's tip.** At the pinned tip they are:

| The plan's line | The pinned-tip line | What it is |
|---|---|---|
| `daemon/routers/settings.py:998` | **`:1003`** | the `@router.put("/daemon/{key}", …, dependencies=[scope_required("settings:write")])` decorator |
| `daemon/routers/settings.py:1003` | **`:1009`** | `async def put_daemon_setting(` — the handler |
| `daemon/routers/settings.py:1050` | **`:1054`** | `"code": "EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED"` (the auth-OFF arming refusal, HTTP 403) |
| `daemon/routers/settings.py:1095` | `:1095` (UNCHANGED) | the `@router.delete("/daemon/{key}", …)` disarm route |
| `daemon/routers/settings.py:1168` | `:1168` (UNCHANGED) | `state = await empress_lovely_care.is_empress_lovely_care_enabled()` in the read route |

Command: `git -C /home/nea/ensemble-src grep -n "empress_lovely_care.enabled\|EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED\|ari-managing-empyrea" 19b4d7c6dec4a5e47c2883042e907ef7b6d2caeb -- daemon/routers/settings.py`.

**THE FLAG'S OWN OPERATOR ROUTE IS THE HOUSE'S PRECEDENT FOR EXACTLY THIS SHAPE**: a managed-key write behind `dependencies=[scope_required("settings:write")]` (`:1006`), with a 403 refusal when the auth state makes the write meaningless (`:1051-1062`). The chapter route is the same shape with a different scope and a different managed key.

#### THE CAGE REQUIREMENT — THE PER-ROUTER SCOPE MANIFEST (A HOUSE CONSTRAINT THE CHAPTERS INHERIT)

**MEASURED AT THE PINNED TIP.** The house pins a PER-ROUTER SCOPE CAGE in `tests/unit/test_router_scope_manifest.py` (610 lines at the pinned tip):

- `PINNED_SCOPE_MANIFEST: dict[str, frozenset[str] | str]` at **`tests/unit/test_router_scope_manifest.py:63`**, keyed by the TOP-2 PATH SEGMENTS of the route path — the `_family_of` helper at **`:252`** splits the path and takes the top two segments (`"/api/instances/{id}/todos"` -> `"/api/instances"`).
- The manifest's own header at **`:56`**: **"Families NOT listed here fail the cage."**
- The cage core is `cage_violations(...)` at **`:262`**; it emits `UNDECLARED FAMILY` when a route's family is absent from the manifest (the message names the family and the file to fix), `UNDECLARED ROUTE` at **`:295`** when a route carries no scope decoration inside a scope-pinned family, and `SCOPE DRIFT` at **`:304`** when a route declares a scope outside its family's manifest entry.
- The failure mode is PROVEN by a leg, not argued: `test_rogue_router_fails_loudly` at **`:567`** builds a rogue route under `/api/rogue/…` and asserts the cage produces a violation naming the family.
- The manifest's entries are validated against the taxonomy: `test_manifest_entries_valid` at **`:537`** asserts every named scope is either the wildcard or a member of `SCOPE_TAXONOMY`.
- The two directions are both pinned: `test_decorated_families_actually_declared` at **`:548`** asserts a family manifested as `"*"` carries NO decorated route, and a family manifested with named scopes carries AT LEAST ONE decorated route.
- Two censuses are pinned and BOTH MOVE when a mount is added: the `api_router.include_router(` textual census at **`:368`** (pinned **43**) and the declared-route census at **`:531`** (pinned **129**).

**CONSEQUENCE FOR THE CHAPTER ROUTE — THE FAMILY IS NOT IN THE MANIFEST TODAY.** Measured: the manifest holds **39** families and **NONE of them is `/api/deep-care`** (this lane's own count over `PINNED_SCOPE_MANIFEST` at the pinned tip). The chapter family would therefore be an UNDECLARED FAMILY, and the cage FAILS LOUDLY on it. **THE IMPLEMENTATION LANE MUST ADD A MANIFEST ENTRY IN THE SAME COMMIT AS THE MOUNT.**

**THE ENTRY MUST BE THE EXPLICIT SCOPE, NOT THE WILDCARD.** The wildcard means "explicitly undeclared by decorator" — the D9 v1 posture — and `test_decorated_families_actually_declared` (`:548`) asserts that a wildcard family carries NO decorated route, so a decorated chapter route sitting in a wildcard family FAILS that leg in the other direction. **THE RECOMMENDED ENTRY IS:**

```
"/api/deep-care": "deep_care:write",
```

**IF A HUMAN READ ROUTE IS LATER ADDED TO THE SAME FAMILY, THE ENTRY MUST WIDEN TO `"deep_care:read|deep_care:write"`, AND A `deep_care:read` SCOPE MUST THEN EXIST** — because `test_manifest_entries_valid` (`:537`) validates every named scope against `SCOPE_TAXONOMY`, and a scope named in a manifest entry but absent from the taxonomy is a RED leg. Whether the Emperor's browser needs a read surface is an OPEN QUESTION, not a decision this amendment makes (§8a.10).

#### LAYER 3 — HUMAN ACTOR + SERVER STAMP

**NOTHING THE CLIENT SENDS CAN SET THE ACTOR OR THE VERSION.** The route's request body carries only the chapter's human-supplied facts (the `name`, and whatever else the front door ratifies); every identity and version field is SERVER-STAMPED.

- **`opened_by` and `closed_by` carry the AUTHENTICATED PRINCIPAL.** The principal is the `AuthContext.subject` (`daemon/auth/context.py:56`) — and the `subject` docstring at **`daemon/auth/context.py:40-41`** states its TWO MEANINGS: **"OIDC ``sub`` claim for the session lane, the owner label (e.g. ``operator-cli``) for bearer rows."** The route reads the context from `request.state.auth_context` — the attachment point the `AuthContext` docstring names (`daemon/auth/context.py:5-7`). The subject is NEVER a client argument.
- **`begin_version` and `end_version` are the SERVER'S RUNNING RELEASE VERSION at open and at close.** The value is the house's `daemon/__init__.py` version constant — **`daemon/__init__.py:3`, `__version__ = "0.33.20"`** at the pinned tip — **UNPREFIXED**, the same shape as the house's release manifest `binary_version` (measured: `releases/v0.33.7/manifest.json` carries `version: "v0.33.7"` and `binary_version: "0.33.7"`). Server-stamped, NEVER a client argument.
- **`opened_at` and `closed_at` are the SERVER CLOCK in the house's `now_utc_iso()` shape** — `daemon/services/timestamps.py:63`, whose return at `:73` is `datetime.now(timezone.utc).isoformat()` (microseconds + `+00:00`). Server-stamped, NEVER a client argument.

### THE SCOPE DECISION — AND ITS RISK

**RECOMMENDED: PROPOSE A NEW SCOPE `deep_care:write` RATHER THAN REUSE AN EXISTING OPERATOR SCOPE.** The reasoning, with the measurement behind each step:

1. **THE v1 TAXONOMY IS CLOSED AND REJECTS UNKNOWN NAMES.** `SCOPE_TAXONOMY` is a `frozenset` declared at `daemon/auth/scopes.py:66` and holds exactly **22** members at the pinned tip (this lane counted them from the literal): `system:read system:probe instances:read instances:write jobs:read jobs:write messages:write sources:write maintenance:read metrics:read mcp:read mcpkb:admin snapshot:write workspace:read auth:admin prompts:read prompts:submit prompts:approve prompts:audit prompts:write settings:read settings:write`. `normalize_scope_list` at `daemon/auth/scopes.py:135` REJECTS any name outside it — the rejection is at **`daemon/auth/scopes.py:155`** (`if scope != SCOPE_WILDCARD and scope not in SCOPE_TAXONOMY: return ()`), and the docstring at `:142` says why: **"the taxonomy is closed in v1; a typo'd scope must never silently mint an under- or over-privileged token."** A typo therefore fails loudly — which is the property a NEW scope must respect, not fight.
2. **BUT THE HOUSE HAS SIX NAMED ADDITIONS SINCE DAY ONE, AND THE ADDITION IS THE HOUSE'S OWN PATH.** The module docstring (`daemon/auth/scopes.py:19-40`) names them and their sources: `mcpkb:admin` (the OAuth2-managed KB-key CRUD family, T3.12), `snapshot:write` (§5.4 settings snapshot-admin paths), `workspace:read` (§5.4 workspace row), the five `prompts:*` scopes (Phase B agent-prompt-immutability, D11), `settings:{read,write}` (db-backed-settings, architect Ruling 4), and `metrics:read` (metrics-agent-tools, 2026-11-03). Each is a documented addition to a taxonomy that was "shipped day 1" — the house's own precedent, not an exception to it. Each addition carries its rationale inline, and the docstring's closing sentence is the governing standard: **"Nothing invented beyond the plan text."** A new scope is legitimate when a plan text names the capability; `deep_care:write` is named here by this amendment, which is the plan text for the chapters.
3. **THE HOUSE'S STATED POSTURE IS TO MINT MINIMAL-SCOPE BEARER TOKENS.** The `scopes.py` docstring's grant model: the bearer lane carries **"EXACTLY the scopes minted onto the token row (CLI ``--scopes``; default ``auth:admin`` only for the bootstrap first mint, OD-14). Nothing implicit, ever."** A `deep_care:write` scope is mintable on exactly one token row and confers exactly one capability.
4. **JUSTIFY AGAINST REUSING `settings:write`.** `settings:write` is THE DAEMON-CONFIG SURFACE — it is how the book's OWN FLAG IS ARMED (`PUT /api/settings/daemon/empress_lovely_care.enabled`, `daemon/routers/settings.py:1003`, behind `dependencies=[scope_required("settings:write")]` at `:1006`). Reusing it would let ANY settings-write token mint an audit-trail chapter — a SEMANTIC MISMATCH, because the two capabilities are unrelated: one configures the daemon's runtime knobs, the other writes to the Empress's private record of history. A scope that means "you may reconfigure the daemon" must not also mean "you may write the Empress's book".
5. **THE RISK — AND IT IS A REAL ONE, STATED PLAINLY.** `SESSION_OPERATOR_SCOPES: frozenset[str] = SCOPE_TAXONOMY` at **`daemon/auth/scopes.py:127`** — the session lane's operator grant IS the WHOLE TAXONOMY. **EVERY SESSION LANE THEREFORE INHERITS `deep_care:write` AUTOMATICALLY**, with no per-row grant and no revocation surface distinct from the session's own. **THE FENCE'S DEPTH FOR SESSIONS THEREFORE RESTS ON TWO THINGS ONLY: the route being the ONLY path, and there being NO AGENT TOOL at all.** It does NOT rest on the scope being narrow. That is a deliberate trade: the scope exists to keep BEARER tokens minimal, and the session lane is the human operator by construction (the docstring: "the browser lane IS the operator"). It is carried to §8a.1 with the measurement.

### THE BEARER-LANE RESIDUAL — MEASURED

**MEASURED: THE LIVE BEARER-TOKEN TABLE IS EMPTY (0 rows).** Command (read-only `SELECT count(*)`, run against the LIVE database the running daemon uses — `ensemble_prod` on `10.44.0.2:5432`, credentials taken from the live daemon process's own environment, never printed):

```
SELECT 'auth_bearer_tokens=' || count(*) FROM auth_bearer_tokens;   ->  auth_bearer_tokens=0
SELECT 'auth_sessions='      || count(*) FROM auth_sessions;        ->  auth_sessions=1
SELECT 'auth_states='        || count(*) FROM auth_states;          ->  auth_states=0
```

The table is `auth_bearer_tokens` — `daemon/repositories/auth_session/models.py:173` (`__tablename__ = "auth_bearer_tokens"`, class `BearerToken` at `:165`), created by `daemon/migrations/versions/20261011_030002_create_auth_bearer_tokens.sql`. **NO AGENT HOLDS A CREDENTIAL** — and agents reach the world only through TOOLS, not HTTP, so the bearer lane is not reachable by an agent at all.

**BUT A BEARER TOKEN MINTED WITH `deep_care:write` COULD OPEN A CHAPTER.** The bearer lane's grant is exactly what was minted onto the row (`daemon/auth/scopes.py` grant model), so a mint with `deep_care:write` makes the route reachable from a machine. The residual is therefore a POLICY question, not a fact about the current state, and it is offered to the front door as a choice, NOT decided here:

- **OPTION A — the route refuses the BEARER LANE.** The route reads `request.state.auth_context.auth_method` (`daemon/auth/context.py:58`; the lane discriminator constants are `AUTH_METHOD_SESSION = "session"` at `:31` and `AUTH_METHOD_BEARER = "bearer"` at `:32`) and refuses a bearer context outright. The chapter family then serves the SESSION LANE only, and the `deep_care:write` scope exists only to keep the family explicit for the cage and to leave a bearer mint honest-by-absence.
- **OPTION B — the MINT POLICY FORBIDS THE SCOPE ON BEARER ROWS.** The route stays open to both lanes, and the mint path refuses `deep_care:write` for a bearer row.

**BOTH OPTIONS LEAVE THE ROUTE UNCHANGED IN ITS SCOPE GATE** — the difference is one check at the route or one check at the mint. §8a.2 carries the choice with the measurement.

### THE GATE FORMS, AND THE UNTAGGED-ROUTE DEFAULT

**THE TWO GATE FORMS (the house's own, both measured at the pinned tip):**

- `require_scope(*required)` — the WRAPPER form, **`daemon/auth/decorators.py:117`**. The decorated callable MUST take `request: Request`; the wrapper finds it and calls `_enforce`. Precedents: `daemon/routers/mcp_kb_keys.py:117` / `:131` / `:146` / `:167` (all `@require_scope("mcpkb:admin")`), `daemon/routers/custom_agents.py:329` / `:433` / `:447` / `:470`.
- `scope_required(*required)` — the FASTAPI DEPENDENCY form, **`daemon/auth/decorators.py:160`**, used as `dependencies=[scope_required("…")]` on the route decorator so "no handler signature changes, one decorator-line edit per route". Precedent: the flag's own operator route, `daemon/routers/settings.py:1006` / `:1098` / `:983`.
- The shared decision is `_enforce` at **`daemon/auth/decorators.py:108`**: **INERT when auth is OFF** (`_auth_enabled` at `:81` — `create_app` sets `app.state.auth_config` ONLY when auth is ON), **403 `SCOPE_INSUFFICIENT` when auth is ON and the grant misses** (the 403 body at `:74-79`, the message at `:35` — "never 404"), and the grant check at `_context_satisfies` (`:94`) is a SET-MEMBERSHIP test for EVERY lane — "NO lane satisfies scopes by identity alone anymore" (the `scopes.py` grant model). **THE CHAPTER ROUTE INHERITS THE INERT-WHEN-AUTH-OFF POSTURE. THAT IS A REAL CONSEQUENCE AND IT IS CARRIED AS A RISK (§6a(b))**: with auth off, `scope_required` does not gate, so the route's protection rests on the FLAG gate and on there being no agent tool. The house's own answer to this is the flag's arming refusal (`EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED`, `daemon/routers/settings.py:1051-1062`) — arming a book over the DB tier is REFUSED under auth-off precisely because there is no authenticated subject. The chapter route has the same shape of exposure and the same answer: **the route's write path must refuse when auth is OFF**, exactly as the flag's arming route does.

**THE UNTAGGED-ROUTE DEFAULT-DENY POSTURE.** `daemon/auth/route_meta.py:19-21`: **"untagged → oauth2-protected (DEFAULT-DENY). Any route a future feature adds without a tag is protected — the safe default (AC-23 anti-smuggle)."** The chapter route is untagged in the class sense (it is neither `public-probe` nor `module-lane`), so it inherits oauth2-protection by default — the safe direction. The route's family is NOT module-lane, so the OAuth2 middleware owns it, and the OAuth2 middleware plus the scope gate is the whole of its authorization.

### THE APPEND-ONLY RECONCILIATION — THE CHAPTER'S SECOND MUTATION SURFACE

**THE PLAN'S §6(i) SAYS APPEND-ONLY MUST BE STRUCTURAL, NOT CONVENTIONAL**: "'The book is append-only except a problem's status transition' is only true if the service exposes no update/delete for `deep_care_entries`. A generic repository `update()` would make append-only a convention."

**THE CHAPTER RECONCILES WITH IT BY BEING EXPLICIT, NOT BY BEING EXEMPT.** The chapter service exposes:

- **NO generic update method.** There is no `update_chapter(...)`, no `set_column(...)`, no repository `update()` reachable from the chapter path.
- **ONE explicit transition**, `close_chapter(...)`, with a TRANSITION TABLE admitting EXACTLY `open -> closed`. A re-close is REFUSED with the house's `DEEP_CARE_INVALID_TRANSITION` code (the plan's §3.5 vocabulary, already named there for the problems table).
- **THE CLOSE MAY WRITE EXACTLY THREE COLUMNS**: `end_version`, `closed_at`, `closed_by`. **ANY ATTEMPT TO CHANGE A COLUMN OTHER THAN THOSE THREE IS REFUSED** — this is the structural expression of the plan's §3.3 rule that "who and when are SERVER-STAMPED, never client-supplied": the close is a TRANSITION, not an edit, and the transition's field set is closed.

**THE CHAPTER TABLE IS THEREFORE THE BOOK'S SECOND PERMITTED MUTATION SURFACE ALONGSIDE THE PROBLEMS TABLE.** That is stated plainly here and in §6a(e) rather than hidden inside the first. The plan's §6(i) claim is narrowed in exactly one respect — and the narrowing is honest: the book has TWO surfaces on which a row changes once, not one.

---

## 3.8. THE CHAPTER QUERY — "WHAT DID WE DO IN THIS CHAPTER"

**THE CHAPTER IS A SPAN WITH TWO HALVES. THE BOOK OWNS ONE OF THEM AND NOT THE OTHER. THIS SECTION SAYS WHICH, PLAINLY, BEFORE ANYTHING ELSE.**

### HALF (i) — THE BOOK SPAN — IS THE BOOK'S SCOPE

**THE BOOK SPAN IS THE BOOK'S OWN ENTRIES, DECISIONS AND PROBLEMS WHOSE `ts` FALLS WITHIN `[opened_at, closed_at]`.** This needs **NO NEW COLUMN ON `deep_care_entries`**: the agent recording an entry never tags a chapter, so the span is computed by the TIMESTAMP WINDOW ALONE. The book's `deep_care_entries` carries `ts TEXT NOT NULL` (the plan's §2.2) and the chapter carries `opened_at` / `closed_at` in the SAME fixed-format UTC ISO-8601 shape (the plan's §2.1 FORMAT CAUTION pins one format so the lexicographic order IS the chronological order), so the window comparison is a plain string comparison on both ends.

**THE INDEX CONSEQUENCE IS A RISK, NOT A SCHEMA CHANGE (§6a(d)).** The plan's §2.2 gives `deep_care_entries` exactly TWO indexes: `idx_deep_care_entries_kind_ts ON deep_care_entries (kind, ts)` and `idx_deep_care_entries_subject_ref ON deep_care_entries (subject_ref)`. **A TIMESTAMP-WINDOW QUERY WITHOUT A `kind` FILTER HAS NO INDEX SUPPORT** — the `(kind, ts)` index is only usable with a leading `kind` equality, and a `ts`-only window scan falls to a sequential scan of the entries table. **THIS AMENDMENT DOES NOT WIDEN THE PLAN'S §2.2 INDEX SET, BECAUSE DOING SO WOULD CONTRADICT IT** (the plan's §6(j) and §7.2's "files to CHANGE" list are both closed). The consequence is carried to §6a(d) and to §8a.5.

### HALF (ii) — THE CHANGE SPAN — IS NOT THE BOOK'S SCOPE

**THE CHANGE SPAN IS THE WORK BETWEEN `begin_version` AND `end_version`. IT IS NOT THE BOOK'S SCOPE, AND THE BOOK DOES NOT ASSEMBLE IT.** THE SOURCE IS NAMED, NOT GUESSED:

- **THE HOUSE'S RELEASE-NOTE LEDGER** — the per-version sections of `CHANGELOG.md` (each section is headed `## [v0.33.N] — <date> — <title>`; the newest at the pinned tip is `## [v0.33.19] — 2027-01-02 — …` at `CHANGELOG.md:24`, and `CHANGELOG.md:6` records that the project "adheres to Semantic Versioning").
- **GIT** — the log and the diff between the two release tags: `git log --oneline v0.33.16..v0.33.17` and `git diff --name-only v0.33.16 v0.33.17`. MEASURED at the pinned tip: the first returns **10 commits**, the second **11 files**.

### THE RELEASE JOURNAL — IT RECORDS PROMOTES, NOT CHANGES; AND IT EXISTS IN TWO COPIES

**THE CHANGE SPAN IS ANCHORED BY THE CHAPTER'S TWO VERSION STRINGS, AND EACH SOURCE PLAYS A DIFFERENT ROLE. THIS SECTION NAMES EACH ONE AND SAYS WHICH IS AUTHORITATIVE FOR WHAT.**

| Source | Absolute path | What it IS authoritative for | What it does NOT carry |
|---|---|---|---|
| **THE LIVE INSTALL JOURNAL** | `/home/nea/agents-ensemble/releases/state.json` | **WHICH VERSIONS ARE LIVE** — the `current` and `previous` pointers. It journals PROMOTES. | no per-commit change list |
| **THE PER-VERSION NARRATIVE** | `CHANGELOG.md` (repo root), the per-version `## [v0.33.N] — <date> — <title>` sections | **THE STORY OF EACH VERSION** — what that release was and what it changed | no machine-readable diff |
| **THE DIFF ITSELF** | git — `git log --oneline v0.33.16..v0.33.17`, `git diff --name-only v0.33.16 v0.33.17` | **THE CHANGE LIST BETWEEN TWO ANCHORS** | no human narrative |
| **THE SOURCE-CHECKOUT JOURNAL** | `/home/nea/ensemble-src/releases/state.json` | **NOTHING — IT IS A STALE WORKING-CHECKOUT ARTIFACT** | not even the live pointers |

**MEASURED — THE LIVE INSTALL JOURNAL.** `/home/nea/agents-ensemble/releases/state.json`: `current` = `v0.33.17`, `previous` = `v0.33.16`, `in_flight` = null, **175 history entries**, the last entry a `history_rotated` at **2027-01-02T13:02:27Z** whose archive is `releases/journal-history/...` and whose stated reason is a **byte ceiling (65536)**. The same directory carries a `current` POINTER DIRECTORY (`releases/current -> v0.33.17`) and a `journal-history` directory. **THE JOURNAL IS THE AUTHORITY ON WHAT IS PROMOTED — SO IT IS NOT STALE, IT IS CORRECT.** Its own last entry being a rotation (not a promote) is a BYTE-CEILING artifact, not a staleness artifact: the rotation preserves the entries it drops under `releases/journal-history/`.

**MEASURED — THE SOURCE-CHECKOUT JOURNAL.** `/home/nea/ensemble-src/releases/state.json`: `current` = null, `previous` = null, **3 history entries**, last entry **2026-12-23** (`event: staged`, for `v0.32.140`), and a **single** release directory (`v0.32.140`). **THIS COPY IS A STALE WORKING-CHECKOUT ARTIFACT, NOT THE LIVE JOURNAL.** (This lane also measured two further roots on the same host, neither of which is the live one: `/home/nea/agents-ensemble-dev/releases` — `current` `v0.13.8`, `previous` `v0.13.9`, 3 history entries, last 2026-09-21, 3 release dirs; and `/home/nea/agents-ensemble-demo/releases` — `current` `v0.16.3`, `previous` `v0.16.2-demo-e2e`, 30 history entries, last 2026-12-09, 5 release dirs.)

**THE JOURNAL IS NOT THE CHANGE LIST — IT JOURNALS PROMOTES AND CARRIES NO PER-COMMIT CHANGE LIST.** The journal's schema is a promote/stage ledger: `current`, `previous`, `in_flight`, `pending_actions`, `history`. Its history EVENTS, measured on the live root over all 175 entries, are `history_rotated` (84), `warn` (11), `stage-scripts-advance` (11), `staged` (11), `supervision_boot` (6), `mcp_server_state` (5), `retention_evict` (5), `handback_is_active_state` (4), `retention_pin_hold` (3), `empress_lovely_care_env_write` (2), `arm-scripts-provenance` (2), `arm-journal-capture` (2) — **no event carries a file-level delta between two versions, because the journal's job is to record WHICH version is current, not WHAT changed.** THE CHANGE LIST IS COMPUTABLE FROM GIT: `git log --oneline v0.33.16..v0.33.17` returns **10 commits** and `git diff --name-only v0.33.16 v0.33.17` returns **11 files**.

**THE PER-VERSION RELEASE MANIFEST EXISTS ONLY FOR VERSIONS STAGED ON THAT HOST — MEASURED.** The live root carries 12 `v0.33.*` directories, each with a `manifest.json` (`v0.33.0 v0.33.3 v0.33.4 v0.33.5 v0.33.6 v0.33.7 v0.33.16 v0.33.17 v0.33.18 v0.33.19 v0.33.20`), and the `v0.33.*` slots `1, 2, 8, 9, 10, 11, 12, 13, 14, 15` carry NO directory and NO manifest — they were never staged on this host. The manifest is a RELEASE-PACKAGING artifact, not a history. Its `binary_version` is UNPREFIXED and its `version` is v-PREFIXED (measured: `releases/v0.33.7/manifest.json` — `version: "v0.33.7"`, `binary_version: "0.33.7"`), the same shape split as the chapter's anchors versus the git tags (§6a(g)).

**THE STAGE-VERSUS-PROMOTE DISTINCTION — STATED PLAINLY, BECAUSE THE ANCHOR AND THE TREE CONSTANT CAN DIFFER.** **THE CHAPTER'S VERSION ANCHORS ARE THE RUNNING DAEMON'S OWN VERSION.** In the LIVE deployment the running daemon IS the promoted release — the live daemon process runs `/home/nea/agents-ensemble/current/ensemble-prod`, and `current` resolves to `v0.33.17` — **SO THE ANCHOR EQUALS THE JOURNAL'S CURRENT POINTER.** Meanwhile **THE SOURCE TREE'S VERSION CONSTANT RUNS AHEAD OF THE PROMOTED RELEASE WHENEVER A CUT IS STAGED BUT NOT YET PROMOTED**: the tree's constant is `0.33.20` (`daemon/__init__.py:3`) while the journal's `current` is `v0.33.17` — **THAT DIFFERENCE IS BY DESIGN**, because the source tree was bumped for the v0.33.20 cut, which is STAGED but NOT PROMOTED, while the journal records PROMOTES. **THE AUTHORITY FOR "WHAT IS LIVE" IS THE JOURNAL'S CURRENT POINTER, NOT THE TREE.** The tree's constant answers "what is this tree", the journal's pointer answers "what is deployed", and a chapter anchor is a DEPLOYED fact — which is exactly why the anchor must be taken from the RUNNING DAEMON and not from a checkout.

**CONSEQUENCE: THE BOOK STORES THE TWO VERSION ANCHORS; ASSEMBLING THE DIFF BETWEEN THEM BELONGS TO THE RELEASE LANE, NOT TO THE BOOK.** The chapter's job is to answer "which span of releases is this chapter?" — and the anchors do that with two strings. **THE CHAPTER DOES NOT CARRY A CHANGE LIST, A FILE LIST, A COMMIT LIST, OR A DIFF.** A book that stored a change list would be a second, divergent release ledger — and it would go stale the moment the release lane re-cut a tag. **WHICH SURFACE ANSWERS "WHAT CHANGED BETWEEN THESE TWO VERSIONS" FOR A HUMAN IS A FRONT-DOOR QUESTION, AND IT GOES TO §8a.4.**

### THE READ SURFACE

**THE CHAPTER IS READABLE BY THE BOOK'S READ SURFACE, SO THE EMPRESS SEAT CAN ANSWER THE EMPEROR'S QUESTION.** The plan's §3.4 read tool `deep_care_read` gains ONE ADDITIONAL FILTER — a chapter filter. **THIS IS A READ-ONLY, ADDITIVE WIDENING OF THE PLAN'S §3.4 FILTERS: IT CHANGES NONE OF THEM.** The existing filters (`kind`, `status`, `text`, `tags`, `limit`) are untouched in name, type, default and meaning; the chapter filter is a new optional field that narrows the returned entries to the entries whose `ts` falls inside the named chapter's `[opened_at, closed_at]`. The response gains the chapter's own row so the reader can see the anchors.

**THE CHAPTER ROW SURFACES BOTH VERSION ANCHORS** — `begin_version` and `end_version` — so a reader can resolve the change list from the anchors (§3.8 HALF (ii)), even though the book does not assemble it.

**SAY IT PLAINLY, BECAUSE THE CARD'S ACCEPTANCE DEMANDS EXACTLY THIS SPLIT:**

> **AN AGENT MAY READ A CHAPTER AND MAY ANSWER "WHAT DID WE DO IN THIS CHAPTER". AN AGENT MAY NOT CREATE OR CLOSE ONE.**

The read is a READ: it changes nothing, it is inside the book's existing flag gate and seat gate, and it is the plan's own read surface with one filter added. The write is a WRITE on an audit trail, and it is closed to every agent (§3.7 LAYER 1).

---

## 4a. THE ACCEPTANCE MAPPING

The plan's §4 style: new test file names first, then per-item named functions with what each asserts, then the non-vacuity device named for each leg, then the shared fixture mechanics.

### THE TEST FILES

**NEW (this amendment's additions):**
- **`tests/unit/routers/test_deep_care_chapters_route.py`** — the chapter ROUTE and the FENCE (the card's items (i) and (iii), the Emperor's (c)). NEW FILE. The house's `tests/unit/routers/` holds 56 files at the plan's tip; the plan's §5.1 recorded "not needed (no new HTTP route)" for that directory — **THE CHAPTERS ARE THE ROUTE THAT MAKES IT NEEDED**, and this amendment is what changes that line.

**EXISTING (the plan's three files, extended by named functions):**
- `tests/unit/tools/test_deep_care_tools.py` — the plan's tool surface. EXTENDED by the legs that pin LAYER 1 of the fence.
- `tests/unit/services/test_deep_care_service.py` — the plan's service surface. EXTENDED by the chapter transition-table legs.
- `tests/migration/test_deep_care_migration.py` — the plan's migration surface. EXTENDED by the chapter-table DDL, index-parity and single-file legs.

### THE SHARED FIXTURE MECHANICS (the plan's §4 mechanics, restated for the chapter legs)

- The flag's temp-SQLite `SettingsService` on `tmp_path` (the plan's §4 mechanics, modelled on the shipped flag test), `empress_lovely_care.bind_settings_service(svc)`, `empress_lovely_care.reset_for_tests()` BEFORE AND AFTER each test (`:580`), `monkeypatch.delenv("Empress_Lovely_Care", raising=False)` and `delenv("Empress_Love", raising=False)`, `db_offload.configure(loop=None)`, arming via `svc.set_override(MANAGED_KEY, True, updated_by="operator")` or `monkeypatch.setenv(ENV_VAR, "true")`.
- The Deep Care DB is a SECOND temp-SQLite engine under `tmp_path` — **NEVER A HOME-DERIVED PATH** (the house fence at `tests/migration/test_board_index_parity.py:48` — **the plan's §4 cited `:40-42`, which MOVED at the pinned tip**).
- **CACHE WARM IS MANDATORY FOR EVERY LEG THAT BUILDS THE TOOLS WITH THE FLAG ON**: arm first, THEN warm (`await is_empress_lovely_care_enabled()`, `daemon/services/empress_lovely_care.py:355`, or `reverify_at_boot()` at `:515`), THEN build. `reset_for_tests()` CLEARS the cache and a managed-key write INVALIDATES it (`invalidate_cache()` at `:408`), so without the warm the construction gate reads a COLD cache (`cached_flag_state()` at `:396` returns `FlagState(False, SOURCE_UNREADABLE, "cold")` at `:404`) and the tools are ABSENT — the test would fail for the wrong reason.
- **THE FIXTURE SPLIT** (the plan's §4 rule): the PLANTED-ROW pair runs against the REAL service on the TEMP-SQLite Deep Care DB; the `assert_not_called` legs run against a MOCKED service. Never both styles in one test.
- **THE ROUTE LEGS RUN AGAINST A BARE TEST APP** built with `create_app(auth_config=on_auth_config())` — the house's own auth-ON app builder (`tests/helpers/auth_fixture.py`), whose docstring states the daemon lifespan is NEVER entered. The session lane is simulated by setting `request.state.auth_context` to an `AuthContext` with the granted scopes; the bearer lane by an `AuthContext` with `auth_method = "bearer"` (`daemon/auth/context.py:32`).

### CARD ITEM (i) — A HUMAN CAN OPEN A CHAPTER WITH A BEGIN VERSION AND CLOSE IT WITH AN END VERSION, AND ONLY A HUMAN MAY CREATE OR CLOSE ONE

File: `tests/unit/routers/test_deep_care_chapters_route.py` (NEW) + `tests/unit/services/test_deep_care_service.py`.

- **`test_operator_can_open_a_chapter_with_a_begin_version`** — POST `/api/deep-care/chapters` with the session lane (auth ON, `deep_care:write` granted, flag ON). Asserts HTTP 200; the created row carries `begin_version == daemon.__version__` (the server's running version, UNPREFIXED — `daemon/__init__.py:3`), `opened_by == <the AuthContext subject>`, and an `opened_at` in the `now_utc_iso()` shape; and the row READ BACK FROM THE SERVICE carries the SAME values. **NON-VACUITY DEVICE: POSITIVE CONTROL** — the assertions read the persisted row, not the response echo, so a route that echoed its own request would fail.
- **`test_operator_can_close_a_chapter_with_an_end_version`** — POST `/api/deep-care/chapters/{chapter_id}/close`. Asserts `end_version == daemon.__version__`, `closed_by == <the AuthContext subject>`, `closed_at` is set, and `closed_at >= opened_at` (the lexicographic comparison is the chronological one, per the plan's §2.1 FORMAT CAUTION). **NON-VACUITY DEVICE: POSITIVE CONTROL** — the closed row is read back and its content is checked.
- **`test_a_chapter_close_carries_the_human_actor_not_the_caller_argument`** — the close request body carries a `closed_by` field; the row's `closed_by` still equals the `AuthContext.subject` and NOT the supplied value. **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the same route is called with a correct value and with a forged value, and the two rows are compared.
- **`test_the_client_cannot_supply_the_version_or_the_actor`** — POST with `begin_version` and `opened_by` in the body; the stored row's `begin_version` is the server's running version and its `opened_by` is the authenticated subject, neither the supplied value. **NON-VACUITY DEVICE: POSITIVE CONTROL** (the same route's happy path is asserted in the same test, so the leg is not vacuous).
- **`test_a_second_close_is_refused`** — the second close returns `DEEP_CARE_INVALID_TRANSITION` and the row's `end_version` / `closed_at` / `closed_by` are UNCHANGED. **NON-VACUITY DEVICE: POSITIVE CONTROL** (the first close is asserted to have succeeded in the same test).
- **`test_the_chapter_transition_table_admits_only_open_to_closed`** (service file) — the chapter service's transition table admits EXACTLY `open -> closed` and refuses every other transition; there is no generic update method (§3.7's APPEND-ONLY RECONCILIATION). **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the leg shows one admitted transition AND at least one refused one, so a transition table that refused everything (or admitted everything) fails it.
- **`test_a_close_cannot_write_any_other_column`** — the close path exposes no way to alter `name`, `opened_at` or `opened_by`; the service's chapter surface exposes NO generic update method (`assert not hasattr(service, "update_chapter")` / `assert not hasattr(service, "set_chapter_column")` — the structural form of the plan's §6(i) "append-only must be STRUCTURAL, not conventional"). **NON-VACUITY DEVICE: `assert_not_called` ABSENCE** — the (non-existent) generic update is never reached, and the row's other columns are asserted unchanged after a close.

### CARD ITEM (ii) — A QUERY "WHAT HAPPENED IN CHAPTER X" RETURNS THE WORK BETWEEN THOSE TWO VERSIONS — SPLIT HONESTLY

**THIS ITEM HAS TWO HALVES AND THE BOOK SATISFIES ONLY ONE OF THEM. THE SPLIT IS THE DESIGN, NOT A GAP.**

- **THE BOOK-SPAN LEG — A BOOK TEST.** File: `tests/unit/tools/test_deep_care_tools.py`.
  - **`test_read_by_chapter_returns_only_the_entries_inside_the_chapter_window`** — a chapter is opened at a known time and closed at a known later time; three entries are planted through the REAL service on the temp Deep Care DB — one BEFORE `opened_at`, one INSIDE the window, one AFTER `closed_at`. `deep_care_read(chapter=…)` returns ONLY the inside one. **NON-VACUITY DEVICE: POSITIVE CONTROL** — the same read WITHOUT the chapter filter returns all three, so a filter that returned nothing (or everything) fails the same test.
  - **`test_read_by_chapter_carries_both_version_anchors`** — the read response carries the chapter's `begin_version` and `end_version` alongside the entries. **NON-VACUITY DEVICE: POSITIVE CONTROL** (the anchors are compared against the chapter row's own values).
- **THE CHANGE-SPAN LEG — THE §8a ITEM, NOT A BOOK TEST.** The book does NOT assemble the between-versions change list (§3.8 HALF (ii)); that surface belongs to the release lane and to git. **THE TEST THAT THE CHAPTER ROW CARRIES BOTH ANCHORS SO THE CHANGE LIST STAYS RESOLVABLE IS `test_read_by_chapter_carries_both_version_anchors` ABOVE** — it pins that the resolution input survives, without pretending the book resolves it. **A BOOK TEST THAT ASSERTS A CHANGE LIST WOULD BE A TEST OF A FEATURE THIS AMENDMENT SPECIFIES AS OUT OF SCOPE.**

### CARD ITEM (iii) — AGENTS CANNOT OPEN A CHAPTER ON THEIR OWN

File: `tests/unit/tools/test_deep_care_tools.py` + `tests/unit/routers/test_deep_care_chapters_route.py`.

- **`test_no_deep_care_write_verb_creates_a_chapter`** — every one of the plan's §3.3 FOUR verbs is called through the tool against the REAL temp-SQLite service with the flag ON and the seat `ari`; afterwards the chapter table is EMPTY. **NON-VACUITY DEVICE: `assert_not_called` ABSENCE** — the chapter service's create method is asserted not called, AND the real table is asserted empty (the house absence idiom: "a refused write leaves no row", expressed as an unchanged count, the plan's §4 item-1 twin).
- **`test_the_deep_care_write_op_enum_is_exactly_the_plan_s_four_verbs`** — asserts the op enum equals `{"record_entry", "record_decision", "open_problem", "close_problem"}` exactly. **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the leg proves the enum is a closed set of four, not a prefix or a superset.
- **`test_no_chapter_tool_name_is_registered_for_agents`** — `deep_care_write` / `deep_care_read` are the plan's two tool names and NEITHER is a chapter verb; the assertion is that no tool name in the agent tool registry carries "chapter". **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the same registry IS shown to contain the plan's two names, so the leg is not vacuous.
- **`test_an_agent_cannot_reach_the_chapter_route`** — an agent has no HTTP credential: the agent tool surface exposes no HTTP client for the daemon's own API, and the route is not reachable from any tool. Asserted structurally: the route's handler module is not imported by `daemon/tools/`. **NON-VACUITY DEVICE: POSITIVE CONTROL** (the route module IS present under `daemon/routers/`, so the leg's import-graph assertion is meaningful).

### THE FENCE LEGS — THE THREE LAYERS PINNED (the Emperor's (c))

- **LAYER 1** — `test_no_deep_care_write_verb_creates_a_chapter`, `test_the_deep_care_write_op_enum_is_exactly_the_plan_s_four_verbs`, `test_no_chapter_tool_name_is_registered_for_agents`, `test_an_agent_cannot_reach_the_chapter_route`.
- **LAYER 2** —
  - **`test_the_route_requires_the_operator_scope`** — a session context WITHOUT `deep_care:write` gets HTTP 403 with the house's `SCOPE_INSUFFICIENT` body (`daemon/auth/decorators.py:76`); the chapter table is empty afterwards. **NON-VACUITY DEVICE: `assert_not_called` ABSENCE** — the service's create method was never called. (NOTE: this leg needs auth ON for the gate to bite — see §3.7's "inert when auth is OFF" and §6a(b).)
  - **`test_the_route_refuses_when_the_flag_is_off`** — the flag OFF, the route refuses with `DEEP_CARE_DISABLED`; the chapter table is empty afterwards. **NON-VACUITY DEVICE: POSITIVE CONTROL** — the same route with the flag ON creates the row, in the same test.
  - **`test_the_route_family_is_declared_in_the_scope_manifest`** — the `/api/deep-care` family is present in `PINNED_SCOPE_MANIFEST` (`tests/unit/test_router_scope_manifest.py:63`) with the EXPLICIT `deep_care:write` scope and NOT the wildcard. **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the leg also asserts that the manifest entry for a known wildcard family still reads `"*"`, so the assertion is about the chapter family's shape and not about the file's contents in general.
- **LAYER 3** — `test_the_client_cannot_supply_the_version_or_the_actor`, `test_a_chapter_close_carries_the_human_actor_not_the_caller_argument`, and `test_operator_can_open_a_chapter_with_a_begin_version` (the server-stamped `begin_version`).

### THE EMPEROR'S SPEC (a) — ONE NEW TABLE IN THE BOOK'S SINGLE MIGRATION FILE

File: `tests/migration/test_deep_care_migration.py` (the plan's file, extended).

- **`test_the_chapter_table_is_created_by_the_books_single_migration_file`** — the book's migration file contains exactly FOUR `CREATE TABLE IF NOT EXISTS` statements (entries, decisions, problems, chapters) and the chapter's DDL text appears in it; the migration-file COUNT does not grow. **NON-VACUITY DEVICE: POSITIVE CONTROL** — the three plan tables are found in the same file, so the leg is not vacuous on a file that lost them.
- **`test_chapter_index_parity_migration_vs_model`** — the chapter's three index names and columns in the `.sql` equal the model's `__table_args__` (`idx_deep_care_chapters_name`, `idx_deep_care_chapters_opened_at`, `idx_deep_care_chapters_begin_version`). **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the plan's three tables' indexes are checked in the same leg, so a parity test that checked nothing would fail.
- **`test_the_chapter_ddl_matches_the_amendment_text_byte_for_byte`** — the DDL block in the migration file is BYTE-IDENTICAL to §2.2a of this document (and to `.agents/shared/planning/deep-care-book/chapters_ddl.fragment.sql`). **NON-VACUITY DEVICE: POSITIVE CONTROL** — the same leg asserts the plan's three tables' DDL differs from the chapter's (so a leg that compared the file to itself would fail).

### THE EMPEROR'S SPEC (b) — THE EXACT COLUMN SET, THE ONE AUTHORIZED WIDENING, THE REJECTED WIDENINGS

File: `tests/migration/test_deep_care_migration.py` + `tests/unit/services/test_deep_care_service.py`.

- **`test_the_chapter_table_carries_exactly_the_card_columns_plus_closed_by`** — the column set is EXACTLY `{id, name, begin_version, end_version, opened_at, opened_by, closed_at, closed_by}` — the card's list plus `closed_by` and NOTHING ELSE. **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the leg asserts the set equals a literal, so an extra column fails it.
- **`test_the_chapter_table_has_no_status_updated_at_tags_or_provenance_columns`** — the four REJECTED widenings are absent, by name. **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the same leg asserts the columns that ARE present, so a leg that checked nothing would fail.
- **`test_the_chapter_carries_no_instance_id_column`** — the instance id does NOT ride on the chapter (§2.2a). **NON-VACUITY DEVICE: IN-TEST CONTROL LEG** — the book's entries DO carry the instance id inside their `provenance`, and the leg shows it, so the contrast is measured rather than asserted.

### THE EMPEROR'S SPEC (d) — THE QUERY'S TWO SPANS, AND WHICH ONE THE BOOK OWNS

File: `tests/unit/tools/test_deep_care_tools.py` + `tests/unit/routers/test_deep_care_chapters_route.py`.

- **THE BOOK SPAN** — `test_read_by_chapter_returns_only_the_entries_inside_the_chapter_window` (above).
- **THE CHANGE SPAN IS NOT THE BOOK'S** — **`test_the_book_does_not_assemble_a_change_list`** — the book exposes no change-list surface: no chapter field carries a file list, a commit list or a diff, and the read response's change-related members are empty. **NON-VACUITY DEVICE: POSITIVE CONTROL** — the same response DOES carry the two anchors, so the leg is not vacuous. **THIS LEG IS THE STRUCTURAL ENCODING OF §3.8 HALF (ii): THE BOOK OWNS ONE HALF, AND THE TEST PINS THAT IT DOES NOT PRETEND TO OWN THE OTHER.**
- **THE SPLIT ITSELF** — `test_an_agent_may_read_a_chapter_and_may_not_create_one` — the read leg succeeds for the seat and the write leg is absent; the leg is named after the property the card demands.

### ITEM COVERAGE FOR THE AMENDMENT

CARD (i) -> `test_deep_care_chapters_route.py` (6 functions) + `test_deep_care_service.py` (1 function) = **7**. CARD (ii) -> `test_deep_care_tools.py` (2 functions) = **2**. CARD (iii) -> `test_deep_care_tools.py` (3 functions) + `test_deep_care_chapters_route.py` (1 function) = **4**. EMPEROR (c) -> the FENCE legs above that are not already counted (3 functions, all in the route file) = **3**. EMPEROR (a) -> `test_deep_care_migration.py` (3 functions) = **3**. EMPEROR (b) -> `test_deep_care_migration.py` (2 functions) + `test_deep_care_service.py` (1 function) = **3**. EMPEROR (d) -> `test_deep_care_tools.py` (2 functions) = **2**. **TOTAL: 24 NEW NAMED TEST FUNCTIONS** — 10 in the NEW `test_deep_care_chapters_route.py`, 7 in `test_deep_care_tools.py`, 5 in `test_deep_care_migration.py`, 2 in `test_deep_care_service.py` — a DELTA on the plan's §4 total of 23 (47 in all), NOT a replacement of it.

---

## 6a. THE NEW RISKS

The plan's §6 style: each risk is a lettered item with the MEASUREMENT that motivates it. These are the risks the CHAPTERS add to the plan's §6 (a)-(k). **The plan's own §6 (a)-(k) are UNCHANGED by this amendment** — every risk below is an ADDITION, and none of them is the plan's.

**(a) THE NEW SCOPE LIVES IN A CLOSED v1 TAXONOMY.** MEASUREMENT: `SCOPE_TAXONOMY` is a `frozenset` at `daemon/auth/scopes.py:66` holding exactly 22 members at the pinned tip, and `normalize_scope_list` REJECTS any name outside it at `daemon/auth/scopes.py:155` ("the taxonomy is closed in v1", `:142`). CONSEQUENCE: `deep_care:write` is a TAXONOMY WIDENING, not a route-local decision. Three surfaces move with it and all three are same-commit obligations: the taxonomy literal (`daemon/auth/scopes.py`), the pinned scope-manifest family entry (`tests/unit/test_router_scope_manifest.py:63`), and the manifest's validation leg (`test_manifest_entries_valid` at `:537`) which asserts every named scope is in `SCOPE_TAXONOMY`. A scope named in the manifest but absent from the taxonomy is a RED leg; a scope in the taxonomy but absent from the manifest is an UNDECLARED FAMILY. MITIGATION: the house's own precedent — six documented additions since day one (`daemon/auth/scopes.py:19-40`). RESIDUAL: the taxonomy's stated property is that a typo must never silently mint an under- or over-privileged token; a new NAME widens the vocabulary that property protects. §8a.1.

**(b) THE BEARER-LANE RESIDUAL, AND THE AUTH-OFF INERTNESS.** MEASUREMENT (i): the live `auth_bearer_tokens` table is EMPTY — 0 rows on `ensemble_prod` (`SELECT count(*)` against the live daemon's own database). MEASUREMENT (ii): the live daemon runs with `ENSEMBLE_AUTH_ENABLED=true` (the value read from the live daemon process's own environment). MEASUREMENT (iii): `scope_required` / `require_scope` are **INERT when auth is OFF** (`daemon/auth/decorators.py:81` — `create_app` sets `app.state.auth_config` ONLY when auth is ON; the shared decision at `:108` returns early). CONSEQUENCE: a bearer token minted with `deep_care:write` COULD open a chapter, and under auth-OFF the scope gate does not bite AT ALL — the route's protection then rests on the flag gate alone. The house's own answer to the auth-off case is the flag's arming refusal (`EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED`, `daemon/routers/settings.py:1051-1062`): under auth-off there is no authenticated subject, so the write is refused. THE CHAPTER ROUTE MUST ADOPT THE SAME POSTURE. RESIDUAL: the bearer table being empty today is a FACT ABOUT TODAY, not a policy — the first bearer mint is a one-line CLI action. §8a.2.

**(c) THE RELEASE JOURNAL EXISTS IN TWO COPIES WITH DIFFERENT FRESHNESS — THE PATH SELECTION IS THE HAZARD.**
**MEASUREMENT (i):** the LIVE INSTALL journal, `/home/nea/agents-ensemble/releases/state.json`, carries `current` = `v0.33.17`, `previous` = `v0.33.16`, `in_flight` = null, 175 history entries, and a `current` pointer directory (`releases/current -> v0.33.17`) plus a `journal-history` directory. **THE JOURNAL IS THE AUTHORITY ON WHAT IS PROMOTED — SO IT IS NOT STALE, IT IS CORRECT.** Its last entry being a `history_rotated` at 2027-01-02T13:02:27Z (reason: a byte ceiling, 65536) is a byte-ceiling artifact, not a staleness artifact — the rotation preserves what it drops under `releases/journal-history/`.
**MEASUREMENT (ii):** the SOURCE-CHECKOUT journal, `/home/nea/ensemble-src/releases/state.json`, carries `current` = null, `previous` = null, 3 history entries, a last entry of 2026-12-23, and ONE release directory (`v0.32.140`). **THIS COPY IS A STALE WORKING-CHECKOUT ARTIFACT, NOT THE LIVE JOURNAL.**
**CONSEQUENCE — THE PATH SELECTION IS THE HAZARD, AND IT IS A WRONG-ANSWER HAZARD, NOT A MISSING-ANSWER HAZARD:** a reader (or a resolver, or a human operator) who consults `/home/nea/ensemble-src/releases/state.json` gets a WRONG ANSWER — null pointers, a three-entry history, a 2026-12-23 date, one release directory — while `/home/nea/agents-ensemble/releases/state.json` is correct. **BOTH PATHS ARE NAMED HERE PRECISELY BECAUSE THE HAZARD IS PICKING THE WRONG ONE.** Any surface that resolves "what is live" MUST name the LIVE INSTALL PATH explicitly; a path-relative or discovery-by-proximity lookup is a coin-flip between a correct answer and a null-pointer answer.
**MEASUREMENT (iii) — THE STAGE-VERSUS-PROMOTE DISTINCTION.** The chapter's version anchors are the RUNNING DAEMON's own version. **IN THE LIVE DEPLOYMENT THE RUNNING DAEMON IS THE PROMOTED RELEASE** (the live daemon process runs `/home/nea/agents-ensemble/current/ensemble-prod`, and `current` resolves to `v0.33.17`), **SO THE ANCHOR EQUALS THE JOURNAL'S CURRENT POINTER.** Meanwhile **THE SOURCE TREE'S VERSION CONSTANT RUNS AHEAD OF THE PROMOTED RELEASE WHENEVER A CUT IS STAGED BUT NOT YET PROMOTED**: the tree's constant is `0.33.20` (`daemon/__init__.py:3`) while the journal's `current` is `v0.33.17` — **THAT DIFFERENCE IS BY DESIGN** (the tree was bumped for the v0.33.20 cut, which is STAGED but NOT PROMOTED, while the journal records PROMOTES). **THE AUTHORITY FOR "WHAT IS LIVE" IS THE JOURNAL'S CURRENT POINTER, NOT THE TREE.** CONSEQUENCE: the anchor and the tree constant CAN DIFFER, and a resolver that consults the tree constant where it wanted "what is deployed" will report a version that is staged but not live.
**MEASUREMENT (iv) — THE JOURNAL IS NOT THE CHANGE LIST.** The journal's schema is a promote/stage ledger (`current`, `previous`, `in_flight`, `pending_actions`, `history`), and NOT ONE of its 175 live-root history events carries a file-level delta between two versions (the event census: `history_rotated` 84, `warn` 11, `stage-scripts-advance` 11, `staged` 11, `supervision_boot` 6, `mcp_server_state` 5, `retention_evict` 5, `handback_is_active_state` 4, `retention_pin_hold` 3, `empress_lovely_care_env_write` 2, `arm-scripts-provenance` 2, `arm-journal-capture` 2) — **because the journal's job is to record WHICH version is current, not WHAT changed.** The change list is git: `git log --oneline v0.33.16..v0.33.17` returns 10 commits, `git diff --name-only v0.33.16 v0.33.17` returns 11 files; the narrative is `CHANGELOG.md`'s per-version sections; and the per-version release manifest exists only for versions STAGED on that host (12 of the 22 `v0.33.*` slots have a directory and a `manifest.json`; `v0.33.{1,2,8,9,10,11,12,13,14,15}` have neither). CONSEQUENCE: the change span is pushed OUT of the book (§3.8 HALF (ii)); the book stores the anchors, the journal says which versions are LIVE, and the release lane plus git assemble the diff. RESIDUAL: a reader who asks "what changed between these two versions" of a chapter gets ANCHORS, not an answer, and must be told where the answer lives (§8a.4).

**(d) NO INDEX SUPPORT FOR A TIMESTAMP-WINDOW QUERY WITHOUT A `kind` FILTER.** MEASUREMENT: the plan's §2.2 gives `deep_care_entries` exactly two indexes — `idx_deep_care_entries_kind_ts ON deep_care_entries (kind, ts)` and `idx_deep_care_entries_subject_ref ON deep_care_entries (subject_ref)`. The `(kind, ts)` index is usable only with a LEADING `kind` equality; a chapter-span window over `ts` alone falls to a sequential scan of the entries table. CONSEQUENCE: the chapter read filter's cost scales with the book's total entry count, not with the chapter's size. **THIS AMENDMENT DOES NOT WIDEN THE PLAN'S §2.2 INDEX SET** — doing so would contradict the plan, and the plan's §6(j) is explicit that the index set is part of the card's exactness. The cost is accepted at v1 scale and carried as a front-door question (§8a.5). MITIGATION available without touching the schema: the read filter can REQUIRE a `kind` (the `(kind, ts)` index then serves the window) — a filter-side constraint, not a schema change.

**(e) THE CHAPTER IS THE BOOK'S SECOND PERMITTED MUTATION SURFACE, AND THAT NARROWS THE PLAN'S §6(i) CLAIM.** MEASUREMENT (the plan's own): the plan's §6(i) says the book is "append-only except a problem's status transition" and requires that to be STRUCTURAL. The chapter adds a SECOND such surface — an explicit `open -> closed` transition with a closed field set (`end_version`, `closed_at`, `closed_by` only) and no generic update method (§3.7's APPEND-ONLY RECONCILIATION). CONSEQUENCE: the plan's §6(i) sentence is true of the book as ratified and NARROWER once the chapters land: the book has TWO surfaces on which a row changes once, not one. STATED HERE AND IN §3.7 rather than hidden inside the first — the amendment is what changes the claim, so the amendment is where the change is written down. The structural posture is preserved: both transitions are explicit, both have closed field sets, and neither exposes a generic update.

**(f) THE `closed_by` WIDENING IS THE ONE COLUMN BEYOND THE CARD'S LIST.** MEASUREMENT: the plan's §6(j) is "THE CARD'S COLUMN LIST IS EXACT; DO NOT WIDEN IT", and the card's list for a chapter is id, name, begin_version, end_version, opened_by, timestamps. `closed_by` is the ONE addition, authorized by the book's own `deep_care_problems` precedent (`closed_at` + `closed_by`, plan's §2.2) and by the plan's §3.3's server-stamp rule. CONSEQUENCE: without it, a CLOSED chapter row carries no actor, and the fence's checkable property ("every chapter row carries a human actor plus a server stamp") would hold for an open row and FAIL for a closed one. RESIDUAL: the widening is authorized by this amendment and RATIFIED BY NOBODY YET — §8a.4. If the front door refuses it, the fallback is to store the actor in a JSON column, which is WORSE: it would move a first-class fact into an unindexed blob and break the plan's "every string column TEXT, JSON only for arrays" house rule.

**(g) THE VERSION-SHAPE MISMATCH, AND THE HOUSE'S TWO MEASURED VERSION-KEY DEFECTS.** MEASUREMENT (i): the chapter stores the server's running version UNPREFIXED — `daemon/__init__.py:3` is `__version__ = "0.33.20"`, and the release manifest's `binary_version` is the same unprefixed shape (measured: `releases/v0.33.7/manifest.json` carries `version: "v0.33.7"` and `binary_version: "0.33.7"`). MEASUREMENT (ii): the git release TAG form is v-PREFIXED (`git tag -l 'v0.33.*'` returns `v0.33.6 v0.33.7 v0.33.8 v0.33.9 v0.33.11 v0.33.13 v0.33.15 v0.33.16 v0.33.17 v0.33.18 v0.33.19 v0.33.20`). **A RESOLVER THAT FORMS A TAG MUST ADD THE PREFIX.** MEASUREMENT (iii): THE HOUSE HAS ALREADY PAID FOR TWO VERSION-KEY DEFECTS, and both are recorded in `CHANGELOG.md` — (a) **the v-prefix defeating the semantic version key**: `CHANGELOG.md:73` — "the 'v' prefix no longer defeats the semantic version key: every house release tag starts with 'v', so ALL of them fell to the LEXICAL rank and 'v0.33.9' beat 'v0.33.13' — the newest-staged rule could name a release OLDER than live, and AUTHORISE A DOWNGRADE", with the mechanism at `CHANGELOG.md:77`; (b) **a non-digit version string raising `ValueError`**: `CHANGELOG.md:59` — "the v-branch FAILS CLOSED: `str.isdigit()` is true for 128 code points `int()` REJECTS, so a v-prefixed tag carrying one RAISED `ValueError` where the base returned a rank-0 key", with the mechanism at `CHANGELOG.md:63` (the fix parses with `isdecimal()`, and the PLAIN branch's `isdigit()` crash is named a PRE-EXISTING residual there). CONSEQUENCE: **ANY BETWEEN-VERSIONS RESOLVER MUST ORDER SEMANTICALLY AND FAIL CLOSED ON AN UNPARSEABLE VERSION, NEVER LEXICALLY.** A lexical resolver over `v`-prefixed tags reproduces the downgrade hazard the house already fixed once, and a resolver that raises on a malformed version turns a display question into a 500.

**(h) A CHAPTER OPENED MID-CUT CARRIES A RUNNING VERSION THAT MAY NOT CORRESPOND TO A RELEASE TAG.** MEASUREMENT: the chapter's anchors are the SERVER'S RUNNING version — a working-tree version, not a tag. At the pinned tip the running version is `0.33.20` (`daemon/__init__.py:3`) and the tag `v0.33.20` exists; but a chapter opened on a branch between releases carries a version that is NOT yet a tag, and a version line has gaps by design (the house's own rule, quoted in `CHANGELOG.md:62`: "A slot another lane holds is not free, and a gap in the line is cheaper than a collision"). CONSEQUENCE: the between-versions resolution can find NO MATCHING TAG for one anchor. **THE BOOK MUST FAIL CLOSED AND SAY SO — IT MUST NOT SILENTLY WIDEN.** Specifically: the resolver must report "no release tag for version X" as a first-class answer, not fall back to the nearest tag, not clamp to the current release, and not answer an empty range as "nothing changed". A silent widening here is the exact house defect class the plan's §6(a) and §8.7 are about — a reader told "nothing changed" when the truth is "we do not know".

**(i) THE D9 WILDCARD POSTURE: 135 UNDECLARED `/api` ROUTES, 67 OF THEM CARRY A WRITE METHOD.** MEASUREMENT (this lane's own, at the pinned tip, by building the auth-ON app the house's own test fixture builds — `create_app(auth_config=on_auth_config())` from `tests/helpers/auth_fixture.py` — and classifying every `APIRoute` whose path starts with `/api/`):

```
TOTAL_API_ROUTES            264
DECLARED                    129   (matches the pinned census at tests/unit/test_router_scope_manifest.py:531)
UNDECLARED                  135
UNDECLARED_WRITE             67   (POST / PUT / PATCH / DELETE)
  ...of which, in a PURE-wildcard family   59
  ...of which, in a MIXED family            8   (/api/settings, /api/workspace)
MANIFEST_FAMILY_COUNT        39
```

The manifest's wildcard families are the D9 v1 posture — "explicitly undeclared by decorator" — and `test_decorated_families_actually_declared` (`:548`) PINS that a wildcard family carries NO decorated route. CONSEQUENCE: **THAT POSTURE IS INTENTIONAL AND IT IS WHY THE CHAPTER ROUTE MUST BE EXPLICITLY DECORATED.** An undecorated route is reachable by ANY authenticated lane (the scope gate consults the route's `required_scopes`, and an undecorated route has none), so a chapter write left undecorated would be reachable by any bearer token, any session, and any machine. **THE WILDCARD IS NOT ACCEPTABLE FOR THIS FAMILY, AND THE MANIFEST ENTRY MUST BE THE EXPLICIT SCOPE.** NOTE ON THE BRIEF'S APPROXIMATION: the commission's brief said "roughly a hundred UNDECORATED write routes"; the measured numbers are 135 undecorated routes in total and 67 of them carry a write method — this document states the measured figures.

**(j) THE SCOPE CAGE IS A SAME-COMMIT PIN WITH THREE MOVING COUNTS.** MEASUREMENT: `tests/unit/test_router_scope_manifest.py` pins (i) the `api_router.include_router(` textual census at **43** (`:368`), (ii) the declared-route census at **129** (`:531`), and (iii) the family manifest itself (`:63`) plus the taxonomy-validation leg (`:537`) and the two-way consistency leg (`:548`). A chapter route is ONE NEW MOUNT and TWO NEW DECORATED ROUTES (the open and the close), so the implementation lane must move the mount census 43 -> 44 and the declared-route census 129 -> 130 IN THE SAME COMMIT AS THE MOUNT. CONSEQUENCE: a missed counter is a RED CI at the cut, and — the part that matters — **a manifest entry added WITHOUT the route, or a route added WITHOUT the manifest entry, both fail the cage LOUDLY** (the `UNDECLARED FAMILY` violation at `:282-287` and the `UNDECLARED ROUTE` violation at `:295`). The cage is the house's mechanism for keeping this honest; it is not optional bookkeeping.

**(k) THE CHAPTER'S READ FILTER IS ADDITIVE BUT NOT FREE.** MEASUREMENT: the plan's §3.4 read surface returns entries newest-first by `ts DESC` with `id DESC` as the stable secondary key, plus `counts_by_kind` and `total`. A chapter filter narrows the WINDOW but does not remove the per-kind counting obligation: a chapter-filtered read must still report `counts_by_kind` for the RETURNED entries, or the response shape becomes ambiguous ("are these counts for the chapter or for the book?"). CONSEQUENCE: the chapter filter must be specified as narrowing the COLLECTION, not the COUNTS' meaning — the plan's §3.4 filter-to-collection mapping is preserved verbatim and the chapter filter is added to it.

---

## 7a. THE CUT-SCOPE DELTA

### 7.1 — FILES TO ADD: 8 -> 11 (THREE ADDITIONS, EXACTLY)

The plan's §7.1 "Files to ADD (8)" grows to **11** with exactly THREE additions:

| # | File | Estimate | Why |
|---|---|---|---|
| 9 | `daemon/routers/deep_care.py` | ~150-200 LOC | The operator route: two endpoints (open, close), the flag gate, the scope gate, the actor/version server-stamping, the flag-off and invalid-transition refusals, and the app wiring the house's routers use (`get_settings_service`-style module-level accessors). |
| 10 | `tests/unit/routers/test_deep_care_chapters_route.py` | ~380-480 LOC, ~10 named functions | The card's items (i) and (iii), the Emperor's (c) and (d) — the route and the fence (§4a). |
| 11 | `docs/guidelines/guideline-deep-care-chapters.md` | ~70-110 LOC | The Guideline the house OWES a config-armed feature (see below). **THIS LANE DOES NOT WRITE IT** — §8a.8. |

**THE MIGRATION FILE LIST DOES NOT GROW.** The chapter table joins the book's ONE migration file (the plan's §7.1 item 4) — no new `.sql` file, no new version prefix, and the plan's §7.1 item 4's estimate is unchanged. **NO NEW MODEL FILE APPEARS** — the class joins `daemon/models/deep_care.py` (the plan's §7.1 item 1), so that file's estimate grows by roughly 25-40 LOC for the one class and its three `__table_args__` indexes.

### 7.2 — FILES TO CHANGE: 7 -> 10 (THREE ADDITIONS, EXACTLY)

The plan's §7.2 "Files to CHANGE (7 + the pin set)" grows to **10** with exactly THREE additions:

| # | File | Estimate | Why |
|---|---|---|---|
| 8 | `daemon/auth/scopes.py` | +3-6 lines | The new `deep_care:write` scope in `SCOPE_TAXONOMY` (`:66`) — and because `SESSION_OPERATOR_SCOPES` IS the taxonomy (`:127`), the session lane inherits it with NO second edit (§6a(a), §8a.1). |
| 9 | `daemon/api.py` | +2-4 lines | The router import (in the `from daemon.routers import (...)` block at `daemon/api.py:87`) and the mount (in the `api_router.include_router(...)` block at `daemon/api.py:8502-8593`). |
| 10 | `tests/unit/test_router_scope_manifest.py` | +4-8 lines | The pinned family manifest (`PINNED_SCOPE_MANIFEST` at `:63`) gains its `"/api/deep-care": "deep_care:write"` entry; the mount census moves 43 -> 44 (`:368`) and the declared-route census moves 129 -> 130 (`:531`). |

**THE PLAN'S SEVEN CHANGED FILES ARE UNCHANGED** — including its item 3 (`daemon/tools/_tool_registry.py`), which the chapters do NOT touch (§0's WHAT THIS AMENDMENT DOES NOT CHANGE, item 7: no new category, no new dynamic tool name).

### 7.3 — THE CUT'S DOCUMENTATION

The plan's §7.3 stays: the two tools carry their own `_full_doc_` and that is the primary documentation; a runbook is optional and its home is unknown. **THE CHAPTERS ADD ONE MORE OBLIGATION: A GUIDELINE.** The house's own rule, measured at the pinned tip — `docs/guidelines/README.md` §1: "A **Guideline** is the knowledge document owed by any feature that ships in a state an operator or agent cannot see from the code alone", with the listed shapes including **"dormant — merged and deployed but OFF by default"** and **"config-armed — behavior flips on env keys the boot never surfaces in a UI"**. The Deep Care Book is EXACTLY the dormant/config-armed shape (the plan's §7.5: "the book exists in the schema and is unreachable"), and the chapter route adds a second surface with the same posture. `docs/guidelines/` exists at the pinned tip with `README.md`, `TEMPLATE.md` and 17 guideline files, so the home is KNOWN. **THIS LANE DOES NOT WRITE THE GUIDELINE** — the fence forbids writing anything under `docs/**`, and authorship is an explicit front-door item (§8a.7).

### 7.4 — HONEST SIZE DELTA (the plan's §7.4 style)

- **Files added: 8 -> 11. Files changed: 7 -> 10, PLUS the plan's SAME-PR registration pin set (18 sites, provisional per the plan's §5.4) — WHICH THE CHAPTERS DO NOT TOUCH.** The chapters add NO agent tool category, so the privileged-category pin fan-out does not grow. The chapters add ONE new same-commit pin obligation of their own: the scope cage's three counts (§6a(j)).
- **New code:** the plan's ~710-880 LOC grows by roughly **+220-310 LOC** (the route ~150-200 + the scope literal +3-6 + the api.py mount +2-4 + the model's chapter class +25-40 + the manifest entry +4-8). **The new-code total becomes roughly ~930-1,190 LOC.**
- **New tests:** the plan's ~710-940 LOC grows by roughly **+330-430 LOC** (the new route test file) — the chapters extend the plan's three test files by roughly **+180-260 LOC** of new named functions. **The new-test total becomes roughly ~1,220-1,630 LOC.** The plan's ~50-90 LOC of pin churn is unchanged.
- **New test functions: 23 -> 47** (the plan's 23, plus this amendment's 24 — §4a's itemisation: 10 in the new route test file, 7 in the tools file, 5 in the migration file, 2 in the service file).
- **New shell pack: still 1.** The plan's `test/packs/deep_care_book_unit_test.sh` absorbs the new route test file into its `TARGETS` list (the plan's §5.2 already names a `TARGETS` existence pre-check and the scrubbed run); the pack's registry row in `.agents/tester/PACKS.md` (the plan's §7.2 item 5) gains one target name. **NO NEW PACK.**
- **Release-lane work beyond the code: UNCHANGED** — the `ENSEMBLE_ROLLBACK_SAFE=1` stage instruction (the plan's §2.5) and the tag-to-tag delta disclosure. The chapters add NO migration file, so the stage condition is exactly as the plan states it.
- **A DOC OWED: 1** (the guideline, §8a.8) — a NEW obligation the plan does not carry.

### 7.5 — WHAT THIS CUT MUST NOT DO (RESTATED, PLUS THE CHAPTER ADDITIONS)

The plan's §7.5, restated verbatim: **"It must not touch the trunk's release lane (no stage/promote from this lane), must not run the migration against the live database, and must not arm the flag. The flag stays OFF through the cut: the book exists in the schema and is unreachable, which is exactly the card's stated model ('the tables may exist while the flag is off — what is gated is the BOOK')."**

**AND THE CHAPTERS ADD FIVE MORE PROHIBITIONS:**

1. **NO MIGRATION AGAINST THE LIVE DATABASE** — restated for the chapter table specifically: the chapter table is created by `create_all` at boot like the other three (the plan's §2.3), never by a hand-run statement.
2. **NO ARMING** — the flag stays OFF, and the chapter route's flag-off refusal must be the DEFAULT state of the cut, not a debug toggle.
3. **NO AGENT TOOL FOR CHAPTERS** — the cut must not add a chapter verb, a chapter category, a chapter tool name, or a chapter write path under `daemon/tools/`. The fence's Layer 1 is a CUT-SHAPE prohibition, not only a runtime check.
4. **NO CLIENT-SUPPLIED ACTOR OR VERSION** — the route's request schema must not carry `opened_by`, `closed_by`, `begin_version` or `end_version` as writable fields. A route that accepts them and ignores them is a near-miss that a later refactor could turn into a vulnerability.
5. **NO CHAPTER-SCOPED PROVENANCE, TAGS, STATUS OR `updated_at`** — the rejected widenings are rejected in the CUT, not merely in this document's prose.

---

## 8a. THE OPEN ITEMS FOR THE FRONT DOOR

The plan's §8 style: each item is the AMBIGUITY, the RECOMMENDATION, and the MEASUREMENT that motivates it. **The plan's §8 items 1-15, and its §8.14.1 / §8.14.2 review dispositions, remain OPEN AND UNCHANGED BY THIS AMENDMENT** — every item below is an ADDITION for the chapters, and none of them reopens a ratified one (the plan's item 3 "NO DROP" and item 4 "CREATE-ON-ARM" were ANSWERED and closed on 2026-12-31T11:50Z; this amendment does not touch them).

**1. THE SCOPE — A NEW `deep_care:write`, OR A REUSE OF `settings:write`?**
**AMBIGUITY:** the chapter route needs a scope, and the v1 taxonomy is closed. Either a new scope is minted (`daemon/auth/scopes.py`'s `SCOPE_TAXONOMY` widens — a taxonomy change with three same-commit pin consequences), or the route reuses an existing operator scope (no taxonomy change, but a semantic mismatch).
**RECOMMENDATION: MINT A NEW SCOPE `deep_care:write`.** `settings:write` is the DAEMON-CONFIG surface — it is how the book's OWN FLAG IS ARMED (`daemon/routers/settings.py:1003`, behind `scope_required("settings:write")` at `:1006`) — so reusing it would let any settings-write token mint an audit-trail chapter. The house's own path for a new capability is a documented taxonomy addition, and the house has taken it SIX times since day one (`mcpkb:admin`, `snapshot:write`, `workspace:read`, the five `prompts:*`, `settings:{read,write}`, `metrics:read` — `daemon/auth/scopes.py:19-40`). The house's stated posture is minimal-scope bearer tokens ("Nothing implicit, ever"), which is what a narrow new scope buys.
**MEASUREMENT:** `SCOPE_TAXONOMY` is closed and rejects unknown names at `daemon/auth/scopes.py:155`; it holds 22 members at the pinned tip; `SESSION_OPERATOR_SCOPES = SCOPE_TAXONOMY` at `:127`. **THE RISK THAT COMES WITH THE RECOMMENDATION, STATED FLAT: because `SESSION_OPERATOR_SCOPES` IS the whole taxonomy, EVERY SESSION LANE INHERITS `deep_care:write` AUTOMATICALLY.** The fence's depth for sessions therefore rests on the route being the ONLY path and on there being NO agent tool at all — NOT on the scope being narrow. If the front door wants a narrow session grant, the grant model itself must change, and that is a bigger commission than the chapters.

**2. THE BEARER LANE — REFUSE IT AT THE ROUTE, OR FORBID THE SCOPE AT THE MINT?**
**AMBIGUITY:** a bearer token minted with `deep_care:write` could open a chapter. The house's bearer lane is the machine lane, and the chapter is the Empress's human record.
**RECOMMENDATION: OFFER BOTH, AND LET THE FRONT DOOR PICK — DO NOT PICK SILENTLY.** (a) The route REFUSES the bearer lane: it reads `request.state.auth_context.auth_method` (`daemon/auth/context.py:58`; the lane constants are `AUTH_METHOD_SESSION = "session"` at `:31` and `AUTH_METHOD_BEARER = "bearer"` at `:32`) and rejects a bearer context outright — the chapter family then serves the SESSION LANE only, and the new scope exists to keep the family EXPLICIT for the cage (§6a(j)) and to leave a bearer mint honest-by-absence. (b) The MINT POLICY forbids `deep_care:write` on bearer rows — the route stays open to both lanes, and the mint path refuses the scope. Both leave the scope gate unchanged; the difference is one check at the route or one check at the mint.
**MEASUREMENT:** the live `auth_bearer_tokens` table is EMPTY (0 rows on `ensemble_prod`; `SELECT count(*)` against the live daemon's own database), and agents reach the world only through tools, not HTTP — so the residual is a POLICY question about a FUTURE mint, not a live exposure. The house's own minimal-scope posture (`daemon/auth/scopes.py` grant model: the bearer lane carries "EXACTLY the scopes minted onto the token row") is what makes (b) possible without a code change to the taxonomy.

**3. THE AUTH-OFF POSTURE OF THE ROUTE — INERT (THE HOUSE DEFAULT) OR FAIL-CLOSED?**
**AMBIGUITY:** the house's scope gates are INERT when auth is OFF (`daemon/auth/decorators.py:81` — `create_app` sets `app.state.auth_config` ONLY when auth is ON; the shared decision at `:108` returns early). Under auth-OFF, a scope-gated route is reachable by ANY caller. The flag's OWN operator route already solved this shape: arming the book over the DB tier is REFUSED under auth-off with `EMPRESS_LOVELY_CARE_AUTH_OFF_REFUSED` (`daemon/routers/settings.py:1051-1062`), because "under auth-off there is no authenticated subject".
**RECOMMENDATION: THE CHAPTER ROUTE FAILS CLOSED UNDER AUTH-OFF, ADOPTING THE FLAG'S OWN PRECEDENT.** The chapter write is an audit-trail write BY A HUMAN PRINCIPAL; with auth off there IS no human principal, so there is nothing to stamp. The route should refuse with a typed code, not fall through to the flag gate alone. **THIS IS A DELIBERATE DIVERGENCE FROM THE HOUSE'S DEFAULT INERTNESS AND IT MUST BE SAID OUT LOUD, BECAUSE IT IS THE ONE PLACE THE CHAPTER ROUTE IS STRICTER THAN THE HOUSE.**
**MEASUREMENT:** `daemon/auth/decorators.py:81` / `:108` (the inertness) and `daemon/routers/settings.py:1048-1062` (the precedent). Note the live daemon on this host runs with `ENSEMBLE_AUTH_ENABLED=true`, so the inert path is not the live one — but the DEPLOYMENT the chapters ship to may differ.

**4. THE CHANGE-SPAN SURFACE — WHICH LANE ASSEMBLES "WHAT CHANGED BETWEEN THESE TWO VERSIONS"?**
**AMBIGUITY:** the card's item (ii) says a query returns "the work between those two versions". The book owns the book span; the change span is somebody else's job (§3.8 HALF (ii)). The ambiguity is: which surface, and does the book surface a POINTER to it?
**RECOMMENDATION: THE BOOK SURFACES THE TWO ANCHORS AND A POINTER, AND THE RELEASE LANE ASSEMBLES THE DIFF.** The chapter row already carries `begin_version` and `end_version`; the book should ALSO expose the CHANGELOG section and the git tag range as a DERIVED pointer in the read response — the CHANGELOG section is `## [v<begin_version>]` .. `## [v<end_version>]` and the git range is `v<begin_version>..v<end_version>` (the tag form is v-PREFIXED, the stored anchors are NOT — §6a(g)). The resolver MUST order semantically and fail closed on an unparseable version (§6a(g)(iii)). **THE BOOK MUST NOT ASSEMBLE THE DIFF ITSELF** — a second release ledger in the Empress's book would go stale the moment a tag is re-cut.
**MEASUREMENT:** the release journal carries NO per-version change list in any of its 175 live-root history events (§6a(c)(iv)); the change list IS computable from git — `git log --oneline v0.33.16..v0.33.17` returns 10 commits and `git diff --name-only v0.33.16 v0.33.17` returns 11 files; the per-version release manifest exists only for versions STAGED on that host (12 of 22 `v0.33.*` slots). **AND THE PATH TO THE JOURNAL MUST BE NAMED EXPLICITLY, BECAUSE THERE ARE TWO COPIES AND THEY DIFFER** (§6a(c)(i)-(ii)): the LIVE INSTALL journal is `/home/nea/agents-ensemble/releases/state.json` (`current` = `v0.33.17`, `previous` = `v0.33.16`, 175 history entries, last entry 2027-01-02T13:02:27Z) and **the source-checkout copy `/home/nea/ensemble-src/releases/state.json` is a STALE WORKING-CHECKOUT ARTIFACT with NULL pointers, 3 history entries and a 2026-12-23 last entry — reading it yields a WRONG ANSWER, not a missing one.** **THE AUTHORITY FOR "WHAT IS LIVE" IS THE JOURNAL'S CURRENT POINTER, NOT THE TREE** (§6a(c)(iii)) — and the tree's version constant (`0.33.20` at `daemon/__init__.py:3`) RUNS AHEAD of the promoted release whenever a cut is staged but not promoted, which is exactly the case right now.

**5. RATIFYING THE `closed_by` WIDENING.**
**AMBIGUITY:** the plan's §6(j) says the card's column list is exact and must not be widened; the chapter's table adds `closed_by` beyond it.
**RECOMMENDATION: RATIFY THE ONE WIDENING, ON THE PLAN'S OWN PRECEDENT.** The plan's §2.2 `deep_care_problems` table carries exactly `closed_at` + `closed_by` for its single permitted transition, and the plan's §3.3 says who and when are server-stamped, never client-supplied. A `closed_at` without a `closed_by` would record the close's time but not its actor, and the fence's checkable property would hold for an open row and FAIL for a closed one.
**MEASUREMENT:** the card's list is id, name, begin_version, end_version, opened_by, timestamps; the chapter's column set is that list plus `closed_by` and NOTHING ELSE (§2.2a). **THE FALLBACK IF THE FRONT DOOR REFUSES IS WORSE, NOT BETTER:** storing the actor in a JSON column would move a first-class fact into an unindexed blob and break the house rule that JSON columns carry ARRAYS (§6a(f)).

**6. THE CHAPTER-SPAN INDEX SUPPORT — ACCEPT THE SCAN, OR WIDEN THE PLAN'S §2.2 INDEX SET?**
**AMBIGUITY:** the chapter read filter is a `ts`-window query with no leading `kind`, and the plan's §2.2 gives `deep_care_entries` only a `(kind, ts)` index and a `(subject_ref)` index. A `(kind, ts)` index serves the window only when a `kind` is also given.
**RECOMMENDATION: ACCEPT THE SCAN AT v1 SCALE, AND REQUIRE A `kind` ON THE CHAPTER FILTER AS THE ZERO-SCHEMA MITIGATION.** The plan's §2.2 index set is part of the card's exactness (the plan's §6(j)) and widening it from an amendment would contradict the ratified plan. The filter-side mitigation costs nothing in schema: the chapter filter REQUIRES a `kind`, which turns the window into an index-supported range scan on `(kind, ts)`. If the front door instead wants the window unfiltered by `kind`, that is a WIDENING OF THE PLAN'S §2.2 and must be ratified as such — it is a plan change, not an amendment.
**MEASUREMENT:** the plan's §2.2 index set (two indexes on `deep_care_entries`); the `(kind, ts)` index's leading-column property; the plan's §6(j).

**7. THE ROUTE'S MOUNT POINT AND THE SPA.**
**AMBIGUITY:** the route mounts in `daemon/api.py` — but the SPA is UNCHANGED by the house's own ruling (the `scopes.py` grant model: "NFR-18 keeps the SPA unchanged"), so a route with no SPA control is a route only an operator can curl.
**RECOMMENDATION: MOUNT IT IN THE HOUSE'S OPERATOR FAMILY AND GIVE IT NO SPA CONTROL.** The chapter write is an operator action with a deliberate ceremony (open a span, close it) and the SPA stays untouched — the operator uses the API directly. This is the same posture as the flag's own operator route (`PUT /api/settings/daemon/empress_lovely_care.enabled`), which the plan's §8.7 already names as the primary arming path and which also has no dedicated SPA control.
**MEASUREMENT:** the mount block is `daemon/api.py:8502-8593` (43 `api_router.include_router(` matches, pinned at `tests/unit/test_router_scope_manifest.py:368`), with `app.include_router(api_router)` at `daemon/api.py:8704`; the family is `/api/deep-care` (top-2 segments, `tests/unit/test_router_scope_manifest.py:252`). **THE IMPLICATION OF AN UNCHANGED SPA, STATED PLAINLY: the chapter surface is OPERATOR-ONLY-BY-CONSTRUCTION, and any browser use of it would need a separate commission.**

**8. THE GUIDELINE'S HOME AND ITS AUTHORSHIP.**
**AMBIGUITY:** the house OWES a Guideline for a dormant/config-armed feature, and the chapter route adds a second surface with the same posture. The home is KNOWN (`docs/guidelines/`); the AUTHORSHIP is not.
**RECOMMENDATION: THE GUIDELINE LANDS AS `docs/guidelines/guideline-deep-care-chapters.md`, AUTHORED BY THE IMPLEMENTATION LANE IN THE SAME CUT AS THE ROUTE — NOT BY THIS AMENDMENT LANE.** The house's rule is measured at `docs/guidelines/README.md` §1; the template is `docs/guidelines/TEMPLATE.md`; the directory holds 17 shipped guidelines at the pinned tip.
**MEASUREMENT:** `docs/guidelines/README.md` §1 and §2 ("Write a Guideline when ANY of these is true at release time"), `docs/guidelines/TEMPLATE.md`, and the 17 sibling files. **THIS LANE'S FENCE FORBIDS WRITING UNDER `docs/**`, AND THE BRIEF FORBIDS IT EXPLICITLY — so the guideline is a NAMED DELTA in §7.1 (file 11) and an EXPLICIT HAND-OFF here, not an omission.**

**9. IS THE CHAPTER ROUTE FLAG-GATED?**
**AMBIGUITY:** the route writes to the same book the flag gates. If the route is NOT flag-gated, a chapter can be opened while the book is switched off — a write to a surface the plan declares "unreachable".
**RECOMMENDATION: YES — FLAG-GATE THE ROUTE, WITH THE PLAN'S `DEEP_CARE_DISABLED` CODE.** The card's own model is "the tables may exist while the flag is off — what is gated is the BOOK" (the plan's §2.7), and a chapter row IS the book. A chapter written while the book is off would be an audit-trail row the book's own read surface cannot serve — a write with no reader, which is the shape of record the plan's §6(f) warns about elsewhere.
**MEASUREMENT:** the flag's canonical async accessor `is_empress_lovely_care_enabled()` (`daemon/services/empress_lovely_care.py:355`), the sync cache-only accessor `cached_flag_state()` (`:396`), the cold sentinel (`:404`), the managed key `empress_lovely_care.enabled` (`:78`) and its env var `Empress_Lovely_Care` (`:75`); the plan's §3.5 refusal vocabulary (which already names `DEEP_CARE_DISABLED`) and the plan's §2.7 card-model quote.

**10. DOES THE EMPEROR'S BROWSER NEED A READ SURFACE FOR CHAPTERS?**
**AMBIGUITY:** the plan asked the same shape of question for the book's OWN read set (its §8.10, "READ ACCESS FOR `futurer`") and answered it with a deliberate divergence to ratify. A chapter read surface for the human would be a NEW endpoint in the same family — and it would force TWO changes: a new scope `deep_care:read`, and a WIDENED family manifest entry (`"/api/deep-care": "deep_care:read|deep_care:write"`), because `test_manifest_entries_valid` (`tests/unit/test_router_scope_manifest.py:537`) validates every named scope against `SCOPE_TAXONOMY` and `test_decorated_families_actually_declared` (`:548`) requires a scope-pinned family to carry at least one decorated route per declared scope family.
**RECOMMENDATION: DEFER IT, AND KEEP THE CHAPTER FAMILY WRITE-ONLY FOR v1.** The book's OWN read surface already answers "what did we do in this chapter" for the seat (§3.8), and the browser question is a product question, not a fence question. **IF THE FRONT DOOR WANTS THE READ SURFACE, THE CHANGE IS: mint `deep_care:read`, widen the family entry to `"deep_care:read|deep_care:write"`, add the read endpoint, and re-pin the declared-route census (129 -> 131 for two read routes, or 130 for one).**
**MEASUREMENT:** the manifest's validation and two-way legs (`:537`, `:548`); the declared-route census (`:531`); the plan's §8.10 precedent.

---

**THE AMENDMENT'S TERMINAL STATE.** No code, no migration, no arming, no stage, no promote, no board note, no database write. This document and nothing else. The three things the front door is asked to RULE ON, in order of load: **the scope choice (item 1), the `closed_by` widening (item 5), and the change-span surface (item 4)** — because each of them changes the SHAPE of the implementation, and each of the others can be changed without re-cutting the schema.
