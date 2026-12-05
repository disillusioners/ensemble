# Phase 1 — Schema + Ownership Foundation

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Implements:** D-XR-1 (sentinel ownership), D-XR-5 (the one partial unique index, recorded three ways), **D-XR-14** (the GUARDED index creation — leader ruling **D2**), **D-XR-15** (the scope-keyed system-room lookups — leader ruling **D1**).
**Depends on:** nothing. **Blocks:** Phase 2 (strictly).
**Revision 2 (2026-12-04):** the architecture review's A-1 / A-2 / A-7 / A-13 findings and the leader's D1/D2 are folded in. The two **release-shape** changes are: (i) the `.sql` file becomes **RECORD-ONLY** and the index is created by a **guarded, savepoint-protected** path on **both** drivers; (ii) the system-room lookups are **scope-keyed** on the sentinel.

---

## 1. Objective

Lay the schema and ownership foundation every later phase assumes:

1. the **one partial unique index** that makes "at most one ACTIVE room per `system_kind`" a database invariant — recorded **three ways** (the `.sql` **record-only file**, the model `__table_args__` mirror, and the **guarded live creation** that actually creates it on both drivers);
2. the **sentinel constant** and the **system-kind constant**, moved to their single home in `daemon/repositories/room/models.py`;
3. the **scope-keyed system-room lookups** (D1 / A-1) — the machinery APIs that every later phase calls, keyed so a legacy per-tree room can never be adopted as, or read as, the global room;
4. the **extended parity pin sets** that keep the three recordings in lockstep — and the **SQLite test-DB re-pins** the model index forces (A-7).

**Foundation before code (D-AR-7, reaffirmed):** the index and the constants land first, because the carve-out (Phase 2) keys on the kind constant and the materialization's adopt belt assumes the index is live.

**The boot must never brick (D2 / A-2 — and the hazard is OBSERVED on live, D11):** the index creation is **savepoint-guarded** on both drivers, the duplicate-rows failure is **contained** with a loud structured warning, and the `.sql` file is **record-only** so the migration runner can never abort a dev boot. ⚠️ **Live prod holds FOUR conflicting ACTIVE `ari_room` rows and NO index** (`decisions.md` §0.2 E6/E7/E8) ⇒ the guarded creation is **MANDATORY, not precautionary**: the first boot of the code cut **will** fail the creation, **will** warn with the count, and **will** survive. **The index is ABSENT on live from the promote until the first successful reconcile** — the operator-visible window (gate **G1.10**, criterion **AC1.14**).

---

## 2. File footprint (EXACT — nothing outside this list)

| Path | Action | Change |
|---|---|---|
| `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` | **CREATE** | the whole file — §3.1 |
| `daemon/repositories/room/models.py` | MODIFY | the `text` import (`:62-69`); the two constants (after `:166`); the `__table_args__` mirror (`:198-207`) |
| `daemon/repositories/room/repository.py` | MODIFY | the **three machinery-only system-room APIs** (T1.8) — the scope-keyed lookup, the legacy enumeration, the retire |
| `daemon/manager.py` | MODIFY (containment-risk) | the **guarded** index-creation helper `_ensure_system_room_unique_index()` (T1.9) + its **unconditional** call site (after `:1125`). **NOT** a statement tuple in the `_ensure_postgres_columns` shared list (that list is the boot-abort hazard — A-2) |
| `daemon/services/joined_room_context.py` | MODIFY | delete the local `SYSTEM_ROOM_KIND_ARI` (`:132`); add the import from `models` |
| `tests/unit/repositories/test_room_models_and_migration.py` | MODIFY | extend the index/constraint pin sets (`:274`, `:308`) |
| `tests/unit/repositories/test_room_migration_runner_execution.py` | MODIFY | extend the executed-schema pins (`:298+`) |
| `tests/helpers/migration_execution.py` | MODIFY | add the new migration filename constant beside `RESOLUTION_WARNINGS_MIGRATION_FILENAME` (`:35-37`) + `__all__` (`:61-78`) — the prior lane's precedent for naming a migration in the pin helpers |
| `tests/unit/tools/test_instance_auto_join.py` | MODIFY (re-pin, A-7) | the **SQLite test-DB re-pins** — `:259`, `:319`, `:321`, `:385` (**six** sites together with `test_room_repository.py`'s two; ⚠️ **R9-2: `:294` is NOT a re-pin site** — its test seeds exactly ONE ACTIVE `ari_room` row, so the partial unique index never fires there and a CLOSED marker would be invisible to the ACTIVE-scoped probes ⇒ the re-pin would break its own target test; `:259`/`:385` are **VACUOUS no-ops** — see T1.11) |
| `tests/unit/repositories/test_room_repository.py` | MODIFY (re-pin, A-7) | the same re-pins — `:1238`, `:1244` |
| `tests/unit/repositories/test_room_system_room_index_guard.py` | **CREATE** | the guarded-creation unit tests (T1.9): the duplicate-rows case (P-17), the happy path, and the warning payload |

---

## 3. Tasks — the EXACT code to write

### T1.1 — CREATE the migration file

**Path:** `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql`
**Naming:** per `daemon/migrations/README.md:38-49` (`{YYYYMMDD}_{HHMMSS}_{description}.sql`); the timestamp prefix must be globally unique — `tests/unit/repositories/test_room_models_and_migration.py:111-118` pins that.
**Doctrine (D-AR-7, reaffirmed in `decisions.md` §3):** this is a **NEW** file; the prior lane's applied `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` is **not** touched. **No new table** ⇒ no new per-table `.sql` obligation.

**The file, verbatim:**

```sql
-- Migration: 20261204_000000_add_chatrooms_uq_system_kind_active
-- Created: 2026-12-04
-- Author: system
-- MANUAL: TRUE
-- Description:
--   SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14): at most ONE
--   ACTIVE system room per system_kind — the DB-level race backstop for
--   the global Ari-room materialization. Partial: NULL system_kind rows
--   (every ordinary room) and CLOSED system rows (retired legacy rooms)
--   are excluded, so ordinary traffic can never collide and a post-GC
--   re-materialization stays possible.
--
--   CANONICAL DDL ONLY — THIS FILE IS NEVER AUTO-APPLIED. The MANUAL
--   marker makes the migration runner SKIP it (daemon/migrations/
--   runner.py:133 parses the marker; :858-869 skips such files in
--   run_pending_migrations). That is deliberate: the runner's
--   idempotent-error swallow list (runner.py:678-721) does NOT cover a
--   unique violation, so an auto-applied CREATE UNIQUE INDEX on a
--   database holding >=2 ACTIVE ari_room rows would raise, and
--   manager.py:1123 calls run_pending_migrations() with NO try/except =>
--   THE DEV BOOT WOULD ABORT.
--
--   The index is actually created by the GUARDED live creation
--   (InstanceManager._ensure_system_room_unique_index, daemon/manager.py):
--   its own transaction, a SAVEPOINT, the duplicate-rows failure
--   CONTAINED with a loud structured warning
--   ("... conflicting_active_system_kind_rows=N reconcile required"),
--   and a re-attempt at the end of a successful legacy reconcile
--   (Phase 3). Apply this file BY HAND only after the reconcile has
--   retired the duplicate rows.
--
--   House precedent for a MANUAL-only artefact: the runner's own
--   docstring names 20260621_000002_drop_legacy_completion_columns.sql;
--   20260927_000001_create_maintenance_runs_table.sql is the
--   "CANONICAL DOC ONLY" precedent.
--
--   Rollback: drop the index live on both drivers (additive-only).
--   PostgreSQL DOWN (manual — _ensure_postgres_columns is ensure-only):
--     DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;

-- UP
CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active
    ON chatrooms (system_kind)
    WHERE system_kind IS NOT NULL AND state = 'active';

-- DOWN
DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
```

**Notes:**
- **`MANUAL: TRUE` is load-bearing (D2).** The file is the **persistent audit record** of the index's definition (D-AR-7); the **creator** is the guarded live creation (T1.9). A file with this marker never enters the migration ledger on its own ⇒ `rollback_migration` on an un-applied file raises `MigrationError` — the expected behaviour of a manual-only artefact, and the reason the operator path is "apply by hand after the reconcile".
- The DOWN is **LIVE** (not commented/inert): `rollback_migration` strips full-line `--` comments then splits on `;` (`daemon/migrations/runner.py:788-795`); a commented DOWN would execute nothing while still deleting the ledger row ⇒ a false `rollback_safe` disclosure. The prior lane's ARC-14 ruling applies verbatim.
- `PRECONDITION: sqlite>=3.8.0` — partial indexes need SQLite ≥ 3.8.0; the room migrations already pin ≥ 3.35. The runner parses the precondition at `runner.py:144-147` and gates the DOWN at `:767-786`.
- **The index MUST stay partial on `state='active'`** — an unconditional unique index would permanently brick re-materialization after the first GC pass (the closed/purged row would keep holding the slot).

### T1.2 — add the `text` import to `models.py`

**Path:** `daemon/repositories/room/models.py:62-69` — the import block is currently:

```python
from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
```

**After T1.2 it reads:**

```python
from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
```

⚠️ `text` is **absent today** (verified). Without it the module raises `ImportError` at import time, which reddens every room test — hence gate G1.2.

### T1.3 — the two constants, in their single home

**Path:** `daemon/repositories/room/models.py` — immediately **after** `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`:161-166`) and **before** `NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`:173`).

**The block, verbatim:**

```python
#: SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari room is
#: materialized ONCE per database. The sentinel is BOTH its
#: tree_root_id and its owner_instance_id: a fixed nil-UUID that no
#: UUIDv4 minting can ever produce, therefore:
#:   * the per-tree active-room budget (counted by tree_root_id,
#:     membership.py:296-311 and repository.py:574-588) never mixes
#:     the system room with any tree's rooms;
#:   * _owner_ancestry_chain seeds {sentinel} and finds no Instance
#:     row => the ancestry conjunct grants NOTHING to anyone;
#:   * close_room's owner-equality check (:668-671) is unreachable
#:     => no caller can close the system room.
SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"
#: The one system room kind (moved here from joined_room_context.py:131;
#: joined_room_context re-imports it so its public name survives).
SYSTEM_ROOM_KIND_ARI = "ari_room"
```

**Why here (D-XR-1):** the sentinel is a **value**, not a column — `tree_root_id`/`owner_instance_id` stay `nullable=False` (`models.py:217-224`). Placing the constants beside the terminal-status set keeps every "who counts as dead" rule in one place, and `models.py` is the module every layer already imports (`membership.py:61`, `repository.py:87`).

⚠️ **CORRECTION (the "FK emphasis" item is VACUOUS — re-verified at base `0f63e145d`):** `ChatRoom.tree_root_id` and `ChatRoom.owner_instance_id` are **plain `Text` columns with NO foreign key** (`models.py:217-231`; the model's only two `ForeignKey(...)` declarations are `chatroom_members.room_id → chatrooms.room_id` at `:308` and `room_messages.room_id → chatrooms.room_id` at `:421`). ⇒ The guarantee this lane buys is **NOT referential integrity**: it is the **SCOPE-KEYED PREDICATE** (`system_kind` + BOTH sentinel conjuncts + `state='active'`) applied at every call site (T1.10's ONE helper) plus the partial unique index. The sentinel is a string a `uuid4` mint can never produce, and every rule that reads it is a **predicate**, never a join. Any plan row that described the sentinel as "referentially enforced" is **WITHDRAWN** (recorded as an amendment in `decisions.md`).

### T1.4 — the model index mirror

**Path:** `daemon/repositories/room/models.py:198-207` — `ChatRoom.__table_args__` gains **one** entry after the existing three `Index` objects (`:202`, `:204`, `:206`):

```python
        # SYSTEM-LEVEL COMMISSION #2: at most ONE ACTIVE row per
        # system_kind (the global materialization's DB-level race
        # backstop). Partial: NULL system_kind (ordinary rooms) and
        # closed system rows are excluded.
        Index(
            "uq_chatrooms_system_kind_active",
            "system_kind",
            unique=True,
            sqlite_where=text("system_kind IS NOT NULL AND state = 'active'"),
            postgresql_where=text("system_kind IS NOT NULL AND state = 'active'"),
        ),
```

**Why the model mirror is mandatory:** fresh PostgreSQL databases get their schema from `SQLModel.metadata.create_all()`, not from the `.sql` runner — the runner **skips non-SQLite engines** (`daemon/manager.py:9153-9160`; `daemon/migrations/runner.py:815-842`). Without the mirror, a fresh PG deployment would have no index.

### T1.5 — the PostgreSQL mirror is **NOT** a shared-list statement (D2 / A-2)

**The plan's earlier T1.5 — a statement tuple inside `_ensure_postgres_columns`'s shared list — is WITHDRAWN.** That list runs in **ONE transaction with NO exception handling** (`manager.py:1140`, `:1150-1152`: *"a single bad entry there aborts the whole boot and rolls back every OTHER lane's ensure statement"*; the method's own docstring at `:9389-9395`: *"this method does NOT catch exceptions … startup aborts"*; the loop at `:10957`). A `CREATE UNIQUE INDEX` there fails on any database holding **≥2 active `system_kind` rows** — exactly what today's per-tree materializer produces (one active row per Ari-bearing tree) — and the reconcile that would retire the duplicates runs at **first Ari spawn, after boot** ⇒ the self-heal is unreachable.

**The replacement is T1.9 (the guarded creation)**, which runs on **both** drivers in its **own** transaction with a SAVEPOINT, and whose failure is contained with a loud structured warning. The `IF NOT EXISTS` idempotence requirement (`manager.py:9384-9396`) still holds — the guarded helper is re-runnable on every boot.

**The fail-soft precedent this replaces the shared-list entry with** is the memoir lane (`manager.py:1148-1159`): *"A SEPARATE, fail-soft ensure — NOT the shared statement list … this lane's DDL therefore runs in its own transaction with its own try/except, so a failure is CONTAINED (a warning; the boot continues) instead of taking the other lanes' schema with it."*

### T1.6 — relocate the kind constant's home (the public name survives)

**Path:** `daemon/services/joined_room_context.py` — the local definition at `:132`

```python
SYSTEM_ROOM_KIND_ARI = "ari_room"
```

is **deleted**, and the module gains the import (place it with the other module-level imports, after the `.context_block` import block that ends at `:41`):

```python
from daemon.repositories.room.models import (
    SYSTEM_ROOM_KIND_ARI,
    SYSTEM_ROOM_TREE_SCOPE_ID,
)
```

**Why the import (not a re-definition):** `joined_room_context.py` is the module the prior lane's tests import `SYSTEM_ROOM_KIND_ARI` from; the re-import keeps its **public name** alive at the old address so no test or caller has to move. `SYSTEM_ROOM_TREE_SCOPE_ID` is imported now because Phase 2 and Phase 3 both use it in this module.

⚠️ **Circular-import check:** `daemon.repositories.room.models` imports only `daemon.repositories.infra.types` and `sqlmodel` (verified: `models.py:60-72`) ⇒ no cycle.

### T1.7 — extend the parity pin sets (three-way lockstep)

**Files:**
- `tests/unit/repositories/test_room_models_and_migration.py` — the 3-site index lockstep pin `test_index_lockstep_models_vs_migration` (`:274`) and the unique-constraint pin `test_unique_constraints_pinned_in_models` (`:308`) must now cover `uq_chatrooms_system_kind_active` (model ↔ executed schema ↔ the pin set). The prior lane's precedent `tests/migration/test_drift_events_index_parity.py` is the shape to follow.
- `tests/unit/repositories/test_room_migration_runner_execution.py` — the executed-schema pins (`class TestExecutedSchemaShape`, `:298+`) must assert the index's **presence and partial predicate** on the executed SQLite schema (not merely the columns).
- `tests/helpers/migration_execution.py` — add the filename constant beside `RESOLUTION_WARNINGS_MIGRATION_FILENAME` (`:35-37`) and to `__all__` (`:61-78`), and add the new file **LAST** in the apply chain.

**The pin must assert the PARTIAL PREDICATE, not just the name.** A pin that only checks the index name would pass against an unconditional unique index — which would brick re-materialization after the first GC pass. Assert the predicate text (`system_kind IS NOT NULL AND state = 'active'`) on both drivers.

### T1.8 — the scope-keyed system-room APIs (D1 / A-1 / D-XR-15)

**Path:** `daemon/repositories/room/repository.py` — placed near `get_system_room` / `find_system_room_any_owner` (`:704-735`). **These are NOT exposed on the agent-facing service surface and NOT on any tool** (constraint 2, D-XR-6).

**T1.8a — the SCOPE-KEYED lookup.** The single source of truth for "the global room":

```python
    def find_active_system_room_by_kind(
        self, system_kind: str
    ) -> dict[str, Any] | None:
        """The ONE active GLOBAL system room of this kind.

        SCOPE-KEYED (D-XR-15 / leader ruling D1): the query carries the
        SENTINEL-ROOM predicate — system_kind AND tree_root_id ==
        SYSTEM_ROOM_TREE_SCOPE_ID AND owner_instance_id ==
        SYSTEM_ROOM_TREE_SCOPE_ID AND state == 'active'.

        A legacy per-tree system room (tree_root_id != sentinel) can
        therefore NEVER be adopted as, or read as, the global room: the
        scope key is what turns the intermediate state into
        "no global room => auto-join skips" (fail-closed) instead of
        "cross-tree Aris join a tree-scoped room" (fail-open).

        limit-1 is defence-in-depth; the partial unique index
        uq_chatrooms_system_kind_active is the DB-level backstop.
        """
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .where(ChatRoom.tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.state == "active")
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
        with Session(self._engine) as session:
            room = session.exec(stmt).first()
            return room_payload(room) if room is not None else None
```

⚠️ **`SYSTEM_ROOM_TREE_SCOPE_ID` must be imported** into `repository.py` from `daemon.repositories.room.models` (Phase 1's constants, T1.3) — beside the existing `ChatRoom` / `ChatRoomMember` imports (`repository.py:87`).

**T1.8b — the legacy enumeration (deliberately NOT scope-keyed).**

```python
    def list_system_rooms_by_kind(
        self, system_kind: str
    ) -> list[dict[str, Any]]:
        """Every room stamped with this system_kind, ACTIVE ones first
        (the legacy reconcile's enumeration surface).

        DELIBERATELY NOT SCOPE-KEYED (D-XR-15): this API must be able to
        SEE the legacy per-tree rooms so the reconcile can retire and
        carry them. The CALLER filters tree_root_id !=
        SYSTEM_ROOM_TREE_SCOPE_ID (Phase 3, T3.2). Scope-keying it would
        make the legacy rooms invisible and the reconcile a silent
        no-op.
        """
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .order_by(ChatRoom.state.desc(), ChatRoom.created_at.desc())
        )
        with Session(self._engine) as session:
            return [room_payload(r) for r in session.exec(stmt).all()]
```

**T1.8c — the retire (machinery-only, forward-only).**

```python
    def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:
        """MACHINERY-ONLY retire (the legacy reconcile) — the
        forward-only active->closed move WITHOUT the owner-equality
        authorization check (the caller is the daemon's own reconcile,
        never an agent). NOT exposed on the service's agent surface or
        any tool — no new auth surface (K). Idempotent: an already
        closed room returns its payload unchanged.

        It sets state='closed', closed_at=now, updated_at=now, returns
        the room_payload, refuses nothing else, and writes NO event row
        (the same posture as close_room, repository.py:677-680).
        """
```

⚠️ **DISCLOSURE (A-14.3):** this retire fires **NO** `room_closed` lifecycle broadcast — `close_room` fires it through the service's lifecycle notifier (`service.py:242-258`), and a repository-level retire does not ⇒ SSE subscribers never learn that a legacy room closed. The rooms' history stays readable (Q-XR-5); only the *notification* is absent. **Disclosed, not fixed.**

**`get_system_room` / `find_system_room_any_owner` STAY** — their production callers vanish (PATH 1 `:241` and the foreign probe `:267` are rewritten), but the prior lane's tests use them as **fixture builders** (`tests/unit/repositories/test_room_repository.py:1233-1251`, `tests/unit/tools/test_instance_auto_join.py:151/:400`), and the Phase-3 reconcile tests need exactly that.

### T1.9 — the GUARDED index creation (D2 / D-XR-14) — the boot must never brick

**Path:** `daemon/manager.py` — a new method on `InstanceManager`, plus its call site.

⚠️ **ANCHOR RE-DERIVED at base `0f63e145d` (the leader's rule: record both the old and the new).** The plan said "`EnsembleManager._ensure_system_room_unique_index()`" and "the call site in `EnsembleManager.initialize()` (`manager.py:1123-1125`)". **Neither name exists**: there is **no `EnsembleManager` class anywhere in `daemon/`** — the class is **`InstanceManager`** (`daemon/manager.py:665`), and `:1123` (the `run_pending_migrations()` call) sits inside **`InstanceManager.__init__`** (`:686`), **not** inside an `initialize()` method. ⚠️ **R9-4a — the plan's earlier prose was FALSE here and is CORRECTED:** it read "(`async def initialize` at `:4649` belongs to a **different class** and initialises the **checkpointer adapter**)" — the "different class" claim is **wrong**: `async def initialize` at `:4649` is **`InstanceManager`'s OWN method** (`InstanceManager` is the only class in `daemon/manager.py`; the method initialises the **checkpointer adapter**, not the boot migration path). ⇒ The **conclusion is unchanged**: ⇒ The helper is a method on **`InstanceManager`**, and its call site goes **immediately after `run_pending_migrations()` inside `InstanceManager.__init__`** — the same place the plan already pointed at by LINE NUMBER, so the plan's line anchor was right and its SYMBOL anchor was wrong. **The gates are unaffected** (they probe by NAME: `'def _ensure_system_room_unique_index'`), but every prose reference is corrected.

**T1.9a — the helper (verbatim).**

```python
    def _ensure_system_room_unique_index(self) -> dict[str, Any]:
        """SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14) —
        GUARDED creation of the partial unique index on
        chatrooms(system_kind).

        WHY THIS IS NOT A SHARED-STATEMENT-LIST ENTRY: the shared list
        of _ensure_postgres_columns runs inside ONE transaction with NO
        exception handling (manager.py:1140, :1150-1152, :9389-9395,
        :10957) — "a single bad entry there aborts the whole boot and
        rolls back every OTHER lane's ensure statement".

        WHAT IT CONTAINS: a database holding >=2 ACTIVE system_kind rows
        (today's per-tree materializer produces one per Ari-bearing
        tree) — the unique index cannot be created there. The boot must
        NOT abort: the reconcile (runtime, first Ari spawn) retires the
        duplicates, and Phase 3 re-attempts this helper at the end of
        that successful reconcile.

        NON-BRICKING MEANS *ANY* sqlalchemy.exc.DBAPIError (leader ruling
        R-W3, 2026-12-04): the duplicate-rows conflict is a DBAPIError,
        and so is every OTHER database fault (a typo in the DDL, a
        permissions failure, a dead connection). The boot must SURVIVE
        every one of them — the helper returns created=False and the
        boot transaction continues. A DISTINCT loud warning is emitted
        per class, so a uniqueness conflict and an unrelated DB fault
        never read alike.
        """
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError, IntegrityError

        index_name = "uq_chatrooms_system_kind_active"
        ddl = (
            f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
            "ON chatrooms (system_kind) "
            "WHERE system_kind IS NOT NULL AND state = 'active'"
        )
        try:
            with self._engine.begin() as conn:
                conn.execute(text("SAVEPOINT ens_system_room_uq"))
                try:
                    conn.execute(text(ddl))
                except DBAPIError as exc:
                    # ROLLBACK TO (not ROLLBACK): it recovers the
                    # transaction — on PostgreSQL a failed statement poisons
                    # it until the rollback — while keeping the OUTER
                    # transaction alive. RELEASE then destroys the
                    # savepoint.
                    #
                    # R-W3: each of the two recovery statements is
                    # INDIVIDUALLY guarded — a failure of the recovery
                    # must not escape and brick the boot that this
                    # helper exists to protect.
                    try:
                        conn.execute(
                            text("ROLLBACK TO SAVEPOINT ens_system_room_uq")
                        )
                        conn.execute(
                            text("RELEASE SAVEPOINT ens_system_room_uq")
                        )
                    except DBAPIError as recovery_exc:
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s recovery_class=%s "
                            "reconcile may be required",
                            index_name,
                            type(exc).__name__,
                            type(recovery_exc).__name__,
                        )
                        return {
                            "created": False,
                            "index": index_name,
                            "conflicting_active_system_kind_rows": 0,
                        }
                    conflicting = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM chatrooms "
                                "WHERE system_kind IS NOT NULL AND state = 'active'"
                            )
                        ).scalar()
                        or 0
                    )
                    if isinstance(exc, IntegrityError):
                        # CLASS 1 — the uniqueness conflict: the count of
                        # conflicting ACTIVE system_kind rows is the
                        # operator's signal.
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s conflicting_active_system_kind_rows=%d "
                            "reconcile required",
                            index_name,
                            conflicting,
                        )
                    else:
                        # CLASS 2 — any OTHER database fault. A DISTINCT
                        # warning: it must never read like a uniqueness
                        # conflict (R-W3).
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s reconcile may be required",
                            index_name,
                            type(exc).__name__,
                        )
                    return {
                        "created": False,
                        "index": index_name,
                        "conflicting_active_system_kind_rows": conflicting,
                    }
                conn.execute(text("RELEASE SAVEPOINT ens_system_room_uq"))
        except DBAPIError as exc:
            # The OUTER transaction could not be opened or committed. The
            # helper must NEVER raise: the boot survives (R-W3).
            logger.warning(
                "system-room unique index creation failed: "
                "index=%s error_class=%s reconcile may be required",
                index_name,
                type(exc).__name__,
            )
            return {
                "created": False,
                "index": index_name,
                "conflicting_active_system_kind_rows": 0,
            }
        return {
            "created": True,
            "index": index_name,
            "conflicting_active_system_kind_rows": 0,
        }
```

**The pysqlite SAVEPOINT caveat (named explicitly, R-W3).** pysqlite's legacy
transaction control (the default ``isolation_level=""``) opens a transaction
IMPLICITLY only before DML (``INSERT``/``UPDATE``/``DELETE``/``REPLACE``); a DDL
statement otherwise runs in AUTOCOMMIT mode ⇒ **the explicit ``SAVEPOINT`` is
what puts the ``CREATE UNIQUE INDEX`` inside a transaction on SQLite**, and the
explicit ``ROLLBACK TO SAVEPOINT`` is what recovers it. On PostgreSQL (psycopg)
the DDL is transactional and the SAVEPOINT sits inside the transaction that
``engine.begin()`` opens. ⇒ The helper MUST issue the SAVEPOINT as the FIRST
statement on the connection (it does) and MUST NOT rely on the driver opening a
transaction. ⚠️ The consequence for the **guard**: on SQLite the failure mode
of a partially-applied DDL is "the statement ran", and on PostgreSQL it is "the
transaction is poisoned until the ROLLBACK TO" — hence the ROLLBACK TO (never a
plain ROLLBACK) and the per-statement recovery guard above.

**P-17 grows a second assertion (R-W3):** besides "the helper returns
``created=False`` and **no exception escapes**", the test MUST assert that **the
connection stays usable after a caught failure** — i.e. a subsequent statement on
the SAME engine succeeds (the transaction was recovered, not poisoned). A helper
that returns cleanly while leaving the connection unusable would brick the next
caller instead of the boot.

**The six legs the leader demanded, and where each one lives:**

| Leg | Where | What |
|---|---|---|
| **(i) where the guarded creation lives on each driver** | `daemon/manager.py`, `InstanceManager._ensure_system_room_unique_index()` | ONE helper, **both** drivers — the SQL is dialect-neutral (`CREATE UNIQUE INDEX IF NOT EXISTS … WHERE …` is valid on SQLite ≥ 3.8.0 and PostgreSQL) |
| **(ii) the SAVEPOINT usage and the caught exception** | the helper's body | `SAVEPOINT ens_system_room_uq` → the DDL → on `sqlalchemy.exc.DBAPIError` (**ANY** class — R-W3): `ROLLBACK TO SAVEPOINT ens_system_room_uq` + `RELEASE SAVEPOINT ens_system_room_uq` (each individually guarded); `IntegrityError` gets the uniqueness-conflict warning, every other class gets a DISTINCT warning; `created=False` is returned and the boot continues |
| **(iii) the structured warning payload** | the helper's `logger.warning(...)` | `"system-room unique index creation failed: index=%s conflicting_active_system_kind_rows=%d reconcile required"` — the count is `SELECT count(*) FROM chatrooms WHERE system_kind IS NOT NULL AND state = 'active'` (**≥2** = the conflict; **1** = healthy); the literal `reconcile required` is the operator's signal |
| **(iv) it NEVER aborts the boot transaction** | the call site + the helper | the helper opens its **own** transaction (`with self._engine.begin() as conn:`), so no other lane's ensure statement shares it; the failure path **returns** (it does not raise) |
| **(v) the re-attempt at the end of a successful reconcile** | Phase 3 (T3.2, **step 4** — the re-attempt; step 5 persists the disclosure) | under `SYSTEM_ROOM_LOCK_KEY`, after the retire→ensure→carry sequence succeeds, the reconcile calls this helper again — by then the duplicates are retired and the index lands |
| **(vi) the `.sql` record vs the guarded creation on SQLite** | T1.1 | the `.sql` is **RECORD-ONLY** (`MANUAL: TRUE`) ⇒ the runner never auto-applies it ⇒ **the runner cannot brick a dev boot**; the index reaches SQLite via `SQLModel.metadata.create_all` on a FRESH database (`manager.py:1118`, the model mirror) and via this helper on an EXISTING one |

**T1.9b — the call site (verbatim).** Immediately after the migration runner block in **`InstanceManager.__init__`** (`manager.py:1123-1125` — re-derived: `:1123` is the `run_pending_migrations()` call **inside `__init__`**, which begins at `:686`; the class is `InstanceManager` at `:665`, and there is **no `EnsembleManager`** in `daemon/`):

```python
        # ── SYSTEM-LEVEL COMMISSION #2 (D2 / D-XR-14): the GUARDED
        # system-room index creation. UNCONDITIONAL — SQLite AND
        # PostgreSQL — because the .sql record is MANUAL-only (never
        # auto-applied) and the SQLite path on an EXISTING database has
        # no other creator. Fail-soft: a duplicate-rows failure warns
        # ("... reconcile required") and the boot continues; Phase 3
        # re-attempts it at the end of a successful reconcile.
        self._ensure_system_room_unique_index()
```

⚠️ **The call site must be OUTSIDE the `if self._ensemble_config.is_postgres:` block** (`manager.py:1139`) — the SQLite driver needs it too.

**T1.9c — the PostgreSQL wiring.** Nothing is added to `_ensure_postgres_columns`' shared statement list. The PG lane's schema evolution for this index rides **this helper only**, exactly like the memoir lane (`manager.py:1148-1159`). The `_ensure_postgres_columns` room block (`:9571-9572`) keeps its `chatrooms.system_kind` ADD COLUMN tuple and gains **nothing**.

**T1.9d — the SQLite wiring.** The same helper, same call site. On a **fresh** SQLite database the model mirror has already created the index (`manager.py:1118` → `SQLModel.metadata.create_all`), so the helper is a no-op (`IF NOT EXISTS`). On an **existing** SQLite database the helper is the only creator.

**T1.9e — the model mirror's dialect predicate (A-7).** T1.4's mirror already carries `sqlite_where=` **and** `postgresql_where=`; this task records **why that is mandatory** (a bare `Index(..., unique=True)` is a **FULL** index ⇒ on fresh-PG `create_all` it forbids a second `ari_room` row **in any state** ⇒ post-GC re-materialization permanently bricked) and adds the test-DB consequence (T1.11).

**T1.9f — the fallback (leader-mandated).** If the implementer proves the guarded creation infeasible on a driver, the architect's two-cut split is the fallback — and **this phase REPORTS BACK BEFORE TAKING IT**. It does not silently change the ship shape.

### T1.10 — the sentinel-room predicate contract (the carve-out's key — D1)

**This task owns the DECISION; the CODE lands in Phase 2's T2.1** (the carve-out block is in `daemon/repositories/room/membership.py`, which is Phase 2's file). The purpose of stating it here is that **one predicate** is used in **more than two** places, and two copies would drift.

⚠️ **CORRECTION (W4 — the review found the predicate spelled THREE times with two different conjunct sets):** the plan previously said "one definition, **two** call sites". The predicate has **three** conjuncts (`system_kind` + BOTH sentinel conjuncts) and it is used at **≥ 5** Python call sites across **four** modules, and the phase files had drifted to **two** conjuncts at two of them (`phase2-plan.md:527-529` and `phase3-plan.md:573-576` omitted the `owner_instance_id` conjunct) — a **kind-only** drift, which is exactly the fail-open shape A-1 rejected. **This task's ruling: ONE helper function, used at EVERY site.**

**T1.10a — the helper (NEW code, in `daemon/repositories/room/models.py`, beside the two constants).** It accepts EITHER a `ChatRoom` ORM row (attribute access) OR a room **payload dict** (item access), because the sites span the repository (ORM), the tools (payload) and the delivery service (payload):

```python
def is_global_system_room(room: Any) -> bool:
    """ONE definition of the global-system-room predicate (D1 / W4).

    THE predicate of this lane: the room is the ONE global system room
    of its kind. It is used at EVERY site that must recognise the
    global room (the join carve-out, the two read branches, the
    decision gate, the notice target, the default-room resolver's
    consumer) — a second COPY of it would drift (the W4 finding: two
    call sites had silently dropped the owner conjunct).

    Accepts EITHER a ChatRoom ORM row (attribute access) OR a room
    payload dict (item access) — the call sites span four modules.

    The scope-keyed LOOKUP is a SQL WHERE clause and therefore cannot
    call this helper; its conjuncts are the ONE SQL-side spelling and
    gate G1.9 asserts that the two agree.
    """
    def _get(name: str) -> Any:
        if isinstance(room, Mapping):
            return room.get(name)
        return getattr(room, name, None)

    return (
        _get("system_kind") == SYSTEM_ROOM_KIND_ARI
        and _get("tree_root_id") == SYSTEM_ROOM_TREE_SCOPE_ID
        and _get("owner_instance_id") == SYSTEM_ROOM_TREE_SCOPE_ID
    )
```

**T1.10b — the imports the helper needs** (same module): `from collections.abc import Mapping` and `from typing import Any` — **verify both are present at implementation time** and add only what is missing.

**The sentinel-room predicate (ONE helper — the call-site table):**

| # | Call site | Module | Phase | What it does with the predicate |
|---|---|---|---|---|
| 1 | the **scope-keyed lookup** (`find_active_system_room_by_kind`) — **SQL WHERE clause** | `daemon/repositories/room/repository.py` | **1** (T1.8a) | the WHERE clause ⇒ a legacy per-tree room is invisible to it |
| 2 | the **join carve-out** (`validate_room_join`, conjunct 3) | `daemon/repositories/room/membership.py` | **2** (T2.1) | the carve-out condition ⇒ a legacy per-tree room keeps the tree-root conjunct ⇒ a cross-tree Ari is **refused** against it |
| 3 | the **read branch** at `_require_room_access` | `daemon/repositories/room/repository.py` | **2** (T2.6) | narrows the read to `is_active_member` |
| 4 | the **read branch** at `list_readable_rooms_for_caller` | `daemon/repositories/room/repository.py` | **2** (T2.7) | narrows the read to `is_active_member` |
| 5 | the **decision gate** (`room_task_decision`) | `daemon/tools/room.py` | **2** (T2.11) | the system-room authority branch (D4) |
| 6 | the **notice target** (`_notice_target_instance_id`) | `daemon/services/room_delivery.py` | **3** (T3.8a) | the target member's own tree root |

**The rule every call site shares:** a legacy per-tree `ari_room` row (any `system_kind` stamp, any tree) must **never** be (a) adopted as the global room, (b) read as the global room, (c) admitted cross-tree, or (d) resolved as the default `room_id`. **The call-site assertion is SPLIT BY OWNERSHIP (REVISION 8a / C9):** Phase 1's **G1.9** asserts only what Phase 1 PRODUCES (the ONE definition, the scope-keyed lookup, and the helper's BODY ⇄ the SQL symbols); the **call-site count** is asserted by the gates that OWN the sites — **G2.4 + G2.12** (Phase 2's carve-out, the two read branches, the decision gate) and **G3.10** (Phase 3's notice target). Every site calls the helper **by name** — it never re-spells the conjuncts — and **Phase 2's G2.12 is re-based on the helper name** (the old gate was vacuous at base).

**The second-order benefit (stated because it repairs a plan row):** with both call sites scoped, the intermediate state "Phase 2 without Phase 3" is **"no global room ⇒ auto-join skips"** (fail-closed) — the plan's §6.4 row becomes **true**.

### T1.11 — the SQLite test-DB re-pins (A-7)

**The rule (one sentence):** **no SQLite test database may hold TWO ACTIVE `ari_room` rows.** The model mirror's index is emitted into **every** SQLite test database, so the tests that legitimately create a second active `ari_room` row go RED from this cut onward.

**The re-pin list (A-7 — exactly these SIX sites — R9-2):**

| File | Lines | What the site builds | The re-pin |
|---|---|---|---|
| `tests/unit/tools/test_instance_auto_join.py` | `:259` | the per-tree `ari_room` fixture (`tree_root_id="root-1", owner_instance_id="root-1"`) | **VACUOUS no-op** (R9-2) — that database holds exactly ONE ACTIVE `ari_room` row, so the partial unique index never fires here ⇒ **no re-pin is required**; the site is **listed (annotated, NOT silently dropped) so the count reads SIX** |
| `tests/unit/tools/test_instance_auto_join.py` | `:319`, `:321` | `r1` **and** `r2` in ONE test (the tie-break case) | `r2` must be **closed**; the tie-break reads `created_at`, not `state` |
| `tests/unit/tools/test_instance_auto_join.py` | `:385` | the "close it" fixture | **VACUOUS no-op** (R9-2) — the row is closed later in the test and its database holds only ONE ACTIVE `ari_room` row ⇒ **no re-pin is required**; the site is **listed (annotated, NOT silently dropped) so the count reads SIX** |
| `tests/unit/repositories/test_room_repository.py` | `:1238`, `:1244` | the owner-conjunct room + the foreign-owned room | one of the two must be **closed** |

⚠️ **R9-2 — `:294` is DROPPED from the re-pin list (and from AC1.12): the set is SIX sites, not seven.** `tests/unit/tools/test_instance_auto_join.py:294` (the **foreign-owned marker** room in `test_foreign_owned_marker_skip`) creates **exactly ONE ACTIVE** `ari_room` row ⇒ the partial unique index never fires there ⇒ there is **no second ACTIVE row to eliminate**. Prescribing "create it **closed**" would **break its own target test**: both probes filter `state == 'active'` (`repository.py:704-735`), so a CLOSED marker is **invisible** ⇒ PATH 1 materialises a NEW room and the asserted `auto-join: skipped (foreign-owned-system-room)` is **never produced** ⇒ **G1.8 / AC1.12 would be RED on a correct Phase-1 tree**. ⇒ `:294` is **not** re-pinned here; it is **superseded at Phase 2** (R9-3b — Phase 2's T2.9 deletes the foreign-owned probe and its skip reason, AC2.6) and it **stays green at the Phase-1 boundary**.

**The six sites (R9-2 — the count reads SIX; the two vacuous ones are ANNOTATED, never silently dropped):** `test_instance_auto_join.py:259`, `:319`, `:321`, `:385` + `test_room_repository.py:1238`, `:1244`.

**The implementer's latitude:** the minimal edit per site (close the second room, or use a different `system_kind`) is theirs, as long as **the test's original intent is preserved** — the re-pin must assert the NEW truth, not merely be green (the prior lane's R-XR-11 discipline).

**The invariant the gate asserts (G1.8):** for each of the **six** sites, the number of ACTIVE `ari_room` rows in that test's database is **≤ 1** at every point in the test.

⚠️ **R9-3(c) — the `:306` adaptation (OWNING PHASE: Phase 1).** `tests/unit/tools/test_instance_auto_join.py:306` (`test_duplicate_markers_newest_wins`) asserts `len(active) == 2` — a shape this phase's own re-pin (`:319/:321`) breaks ⇒ the test **cannot stay green-unmodified**. It is **adapted HERE, in Phase 1**, per `technical-analysis.md:558` ("`:306` duplicate-markers → adapt to the **kind-based lookup**"): the enumeration assertion is replaced by the kind-based truth — the DB invariant admits **exactly ONE** ACTIVE marker (a second ACTIVE create is **refused**), the seeded set is exactly {one ACTIVE, one CLOSED}, and the **winner is derived INDEPENDENTLY** of the lookup under test (from the seeded rows' `created_at`) so the leg cannot read GREEN on an inverted tie-break. ⇒ `:306` is **NOT** claimed green-unmodified anywhere in this plan set (Phase 3 §5, Phase 5 §5 and Phase 5's AC5.10 carve it out explicitly).

---

## 4. Verification steps (the implementer runs these; the gate re-runs them)

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room

# G1.1 — the migration file exists with the exact shape
test -f daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql
grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql   # expect 1
grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql                 # expect 1 (LIVE down, uncommented)  # C4: the ^ anchor excludes the HEADER comment (a correct tree has 2 hits unanchored)
grep -c "CREATE TABLE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql                                                   # expect 0

# G1.2 — the model mirror + the import
grep -n "uq_chatrooms_system_kind_active" daemon/repositories/room/models.py          # expect the mirror block
python3 -c "from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID, SYSTEM_ROOM_KIND_ARI; assert SYSTEM_ROOM_TREE_SCOPE_ID == '00000000-0000-0000-0000-000000000000'; assert SYSTEM_ROOM_KIND_ARI == 'ari_room'; print('constants ok')"
python3 -c "import daemon.repositories.room.models as m; print([i.name for i in m.ChatRoom.__table_args__])"   # expect uq_chatrooms_system_kind_active present

# G1.3 — the index's DDL is constructed in EXACTLY ONE place (the guarded helper)
#   ⚠️ The DDL is a PARAMETERISED f-string (T1.9a): the f-string spells the
#   prefix "CREATE UNIQUE INDEX IF NOT EXISTS" and interpolates {index_name}.
#   The FULLY-SPELLED literal ("...uq_chatrooms_system_kind_active") therefore
#   does NOT appear in the source at all — grepping for it returns 0.
#   (The withdrawn shared-list mirror's gate grepped for that literal and was
#   unsatisfiable: AMD-XR-26 / defect 1.)
grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py   # expect 1 (the helper's INTERPOLATED f-string)
grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/manager.py   # expect 0 (the f-string spelling)
grep -c "uq_chatrooms_system_kind_active" daemon/manager.py              # expect >= 1 (the index_name binding)
#   ⚠️ the bare prefix is NOT a discriminator: daemon/manager.py ALREADY carries 13
#   other "CREATE UNIQUE INDEX IF NOT EXISTS" statements (the shared list's other
#   lanes' DDL — e.g. :9549, :9677, :9822). The gate therefore counts the
#   INTERPOLATED form, which is unique to this lane's helper.
#   and the shared PG statement list carries NO index statement (D2):
python3 - <<'PY'
import re
src = open('daemon/manager.py').read()
f = src.index('def _ensure_system_room_unique_index')
#   ⚠️ REVISION 8a — the second conjunct is scoped to the helper's OWN body
#   (the whole-file `in src` form was satisfied by the 13 PRE-EXISTING base
#   statements and proved nothing about the helper).
m = re.search(r'\n    (async )?def ', src[f + 10:])
seg = src[f:f + 10 + m.start()] if m else src[f:]
print("GUARD IS OUTSIDE THE SHARED LIST:", 'statements = [' not in seg and 'CREATE UNIQUE INDEX IF NOT EXISTS' in seg)
PY
#   C4 - the gate TABLE row for G1.3 used the BARE prefix with an expected
#   value of 1. RE-DERIVED AT BASE 0f63e145d: the bare prefix occurs **13** times
#   in daemon/manager.py (the shared list's other lanes' DDL - :9549, :9677,
#   :9682, :9687, :9692, :9700, :9822, :9946, :10527, :10550, :10647, :10795,
#   :11918) => a correct tree yields **14**, never 1. The AUTHORITATIVE command
#   for G1.3 is therefore the INTERPOLATED form above (== 1); the bare-prefix
#   count is a re-derivation NOTE, never a pass/fail.

# G1.4 — the three-way lockstep pins
python3 -m pytest tests/unit/repositories/test_room_models_and_migration.py \
  tests/unit/repositories/test_room_migration_runner_execution.py -q

# G1.5 — the LIVE pre-flight (read-only) — REPORT, never a blocker
#   ⚠️ The live DB holds FOUR active ari_room rows today and NO system_kind
#   index (decisions.md §0.2 E6/E7/E8 — the count is a MOVING TARGET).
#   E1's "exactly ONE active row" reading is SUPERSEDED (AMD-XR-22).
set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a
export PGPASSWORD="$POSTGRES_PASSWORD"
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT count(*) FROM chatrooms WHERE system_kind IS NOT NULL AND state='active';"   # 1 = healthy; >=2 = the reconcile must retire the extras
#   With D2 the count is NOT a boot blocker: the guarded creation contains the
#   failure and warns ("conflicting_active_system_kind_rows=N reconcile required").
#   REPORT the value; do NOT work around it (the reconcile retires the extras).
#   EXPECT >= 2 on live today (N = 4 at 23:45:15Z) — a value of 1 is HEALTHY
#   (the index then applies cleanly); a value >= 2 means the index is ABSENT
#   until the first successful reconcile (see G1.10).

# G1.6 — the GUARDED creation: its shape and its warning payload
grep -n "_ensure_system_room_unique_index" daemon/manager.py                        # expect the helper + its call site
#   C4 / XR-C-34 - the CALL-SITE count is 1, not 2: the def site reads
#   `def _ensure_system_room_unique_index(self)` and therefore does NOT contain the
#   string `self._ensure_system_room_unique_index()`. RE-DERIVED AT BASE
#   0f63e145d: the bare name has 0 hits (the helper does not exist yet); on a
#   CORRECT tree it has exactly 2 (the def + the ONE call site), of which only
#   ONE matches the `self.`-qualified call form.
grep -c "self._ensure_system_room_unique_index()" daemon/manager.py              # expect 1 (the call site)
grep -c "^    def _ensure_system_room_unique_index" daemon/manager.py              # expect 1 (the def site)
grep -c "SAVEPOINT ens_system_room_uq" daemon/manager.py                            # expect >= 2 (set + rollback-to)
grep -c "ROLLBACK TO SAVEPOINT ens_system_room_uq" daemon/manager.py               # expect >= 1
grep -c "RELEASE SAVEPOINT ens_system_room_uq" daemon/manager.py                    # expect >= 2
grep -c "conflicting_active_system_kind_rows" daemon/manager.py                     # expect >= 2 (log + return payload)
grep -c "reconcile required" daemon/manager.py                                     # expect >= 1 (the literal operator signal)
#   and the helper must NOT be inside the shared statement list:
#   (the f-string spells the PREFIX; the index name is bound separately — the
#    fully-spelled literal is absent by construction, so it must not be probed)
python3 - <<'PY'
import re
src = open('daemon/manager.py').read()
f = src.index('def _ensure_system_room_unique_index')
#   ⚠️ REVISION 8a — the window is the helper's OWN body (bounded by the next
#   same-indent `def`/`async def`/decorator), and the SECOND conjunct is now
#   scoped to that body. It used to be `'CREATE UNIQUE INDEX IF NOT EXISTS' in
#   src` — the WHOLE FILE — which is satisfied by the 13 PRE-EXISTING base
#   statements (:9549, :9677, :9682, :9687, :9692, :9700, :9822, :9946, :10527,
#   :10550, :10647, :10795, :11918) and therefore proved NOTHING about the
#   helper (base has 13 ⇒ a correct tree has 14).
m = re.search(r'\n    (async )?def ', src[f + 10:])
seg = src[f:f + 10 + m.start()] if m else src[f:]
print("GUARD IS OUTSIDE THE SHARED LIST:", 'statements = [' not in seg and 'CREATE UNIQUE INDEX IF NOT EXISTS' in seg)
print("INDEX NAME IS BOUND, NOT SPELLED:", 'index_name = "uq_chatrooms_system_kind_active"' in seg)
PY
#   and the NON-VACUOUS form of the old "no index statement in the shared list"
#   conjunct (R-W3): the shared list's OWN SPAN must not contain the index name.
python3 - <<'PY'
src = open('daemon/manager.py').read()
f = src.index('def _ensure_postgres_columns')
seg = src[f:src.index('\n    def ', f + 10)]
print("NO uq_chatrooms_system_kind_active INSIDE THE SHARED SPAN:",
      'uq_chatrooms_system_kind_active' not in seg)
PY

# G1.7 — the .sql file is RECORD-ONLY (the runner must skip it)
grep -c -- "-- MANUAL: TRUE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql   # expect 1
grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql   # expect 1
grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql   # expect 1 (LIVE down)  # C4: the ^ anchor excludes the HEADER comment (a correct tree has 2 hits unanchored)
#   the runner must SKIP it (never auto-apply) — the marker is parsed at runner.py:133
python3 - <<'PY'
import re, pathlib
src = pathlib.Path('daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql').read_text()
print("MANUAL MARKER PARSED:", bool(re.search(r"--\s*MANUAL:\s*TRUE", src, re.IGNORECASE)))
PY

# G1.8 — the SQLite test-DB re-pins (no test DB may hold TWO ACTIVE ari_room rows)
python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q
#   the six re-pin sites (R9-2): test_instance_auto_join.py:259,:319,:321,:385 ;
#   test_room_repository.py:1238,:1244      (:294 is NOT a re-pin site — see T1.11)

# G1.9 - the scope-keyed lookup + the ONE helper (D1 / W4)
#   ⚠️ REVISION 8a (C9) — THIS GATE IS SPLIT BY OWNERSHIP. Phase 1 asserts
#   ONLY what Phase 1 PRODUCES: (i) the scope-keyed lookup's WHERE carries
#   BOTH sentinel conjuncts, (ii) the ONE helper is DEFINED exactly once,
#   (iii) the helper's BODY is bound to the SAME SYMBOLS the SQL WHERE uses.
#   The CALL-SITE COUNT is WITHDRAWN from this gate: the carve-out (T2.1), the
#   two read branches (T2.6/T2.7) and the decision gate (T2.11) are PHASE 2's
#   files and the notice target (T3.8a) is PHASE 3's — at the Phase-1 boundary
#   those sites DO NOT EXIST, so the old conjunct ("TOTAL HELPER CALL SITES
#   >= 5") was FALSE on a correct tree. The call-site count now lives in the
#   gates that OWN the sites: **G2.4 + G2.12** (Phase 2) and **G3.10**
#   (Phase 3). The ONE-helper invariant itself is still tested here.
#   (The old `grep -A 20` window on the lookup was OFFSET-FRAGILE: it counted
#   the sentinel conjuncts only while they stayed inside 20 lines of the def.
#   The body extraction below is bounded by the def itself, so the conjuncts'
#   position inside the body does not matter.)
python3 - <<'PY'
import pathlib
models = pathlib.Path('daemon/repositories/room/models.py').read_text()
lookup_src = pathlib.Path('daemon/repositories/room/repository.py').read_text()

def body_of(src, header):
    """The function body that starts at `header` — bounded by the NEXT
    same-indent `def`/`async def`/decorator, so a LATER method's text can
    never satisfy a check scoped to THIS one."""
    i = src.index(header)
    lines = src[i:].split("\n")
    indent = len(lines[0]) - len(lines[0].lstrip())
    out = [lines[0]]
    for ln in lines[1:]:
        if ln.strip() and (len(ln) - len(ln.lstrip())) <= indent \
                and ln.lstrip().startswith(("def ", "async def ", "class ", "@")):
            break
        out.append(ln)
    return "\n".join(out)

#   ⚠️ REVISION 5 (N5) — the helper's BODY is EXTRACTED (not the whole file tail
#   after `def`) and is bound to the SAME SYMBOLS the SQL WHERE uses.
#   The earlier check scanned the file TAIL and looked only for the FIELD
#   NAMES ("system_kind", "tree_root_id", "owner_instance_id"), so a helper
#   that compared against the wrong CONSTANTS — or a body that merely
#   mentioned the field names elsewhere in the file — would have passed.
body = body_of(models, "def is_global_system_room(")
lookup = body_of(lookup_src, "def find_active_system_room_by_kind(")
print("ONE HELPER DEFINED:", models.count("def is_global_system_room(") == 1)
print("LOOKUP IS SCOPE-KEYED (BOTH SENTINEL CONJUNCTS):",
      "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" in lookup
      and "owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID" in lookup)
print("HELPER BODY USES THE SQL CONSTANTS:",
      "SYSTEM_ROOM_KIND_ARI" in body and "SYSTEM_ROOM_TREE_SCOPE_ID" in body)
print("HELPER BODY AND THE SQL WHERE SHARE THE CONSTANT:",
      "SYSTEM_ROOM_TREE_SCOPE_ID" in lookup and "SYSTEM_ROOM_TREE_SCOPE_ID" in body)
print("HELPER HAS ALL THREE CONJUNCTS:", all(
    k in body for k in ("system_kind", "tree_root_id", "owner_instance_id")))
#   NEGATIVE CONTROL (REVISION 8a): a helper body that compares against the
#   WRONG constant must flip the conjunct check. A gate that cannot go red
#   proves nothing.
mutated = body.replace("SYSTEM_ROOM_KIND_ARI", "system_kind")
print("NEGATIVE CONTROL (WRONG CONSTANT) FLIPS THE CONJUNCT CHECK:",
      not ("SYSTEM_ROOM_KIND_ARI" in mutated and "SYSTEM_ROOM_TREE_SCOPE_ID" in mutated))
PY

# G1.10 — the GUARDED-CREATION WINDOW on live (D11) — the boot survives, the
#   warning is loud, and the index is ABSENT until the first successful reconcile.
#   (a) the live conflict count is read (read-only) and REPORTED, not worked around
set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a
export PGPASSWORD="$POSTGRES_PASSWORD"
CONFLICTS=$(psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT count(*) FROM chatrooms WHERE system_kind IS NOT NULL AND state='active';")
echo "LIVE CONFLICTING ACTIVE system_kind ROWS: $CONFLICTS"   # live: 4 at 2026-12-03T23:45:15Z
#   (b) the index's presence on live (read-only) — ABSENT until the first successful reconcile
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT count(*) FROM pg_indexes WHERE indexname='uq_chatrooms_system_kind_active';"   # 0 = the window is OPEN
#   (c) the helper's OWN-transaction + fail-soft shape (the boot cannot abort)
python3 - <<'PY'
import re
src = open('daemon/manager.py').read()
f = src.index('def _ensure_system_room_unique_index')
#   ⚠️ REVISION 8a (C8) — the window is the helper's OWN body, bounded by the
#   next same-indent `def`/`async def`/decorator. A fixed 6000-char slice could
#   run past the helper into the NEXT method and make the checks non-specific.
m = re.search(r'\n    (async )?def ', src[f + 10:])
seg = src[f:f + 10 + m.start()] if m else src[f:]
print("OWN TRANSACTION:", 'with self._engine.begin() as conn:' in seg)
print("SAVEPOINT GUARD:", 'SAVEPOINT ens_system_room_uq' in seg and 'ROLLBACK TO SAVEPOINT ens_system_room_uq' in seg)
#   ⚠️ C8 — the literal was 'except DBAPIError:' which is NOT a substring of the
#   helper's own text 'except DBAPIError as exc:' (T1.9a's outer except) ⇒ the
#   conjunct was PERMANENTLY FALSE on a correct tree. The CORRECT literal is
#   'except DBAPIError as exc:'; with it, ALL FIVE prints below are True.
print("RETURNS, NEVER RAISES:", 'except DBAPIError as exc:' in seg and 'conflicting_active_system_kind_rows' in seg)
print("CAUGHT CLASS IS DBAPIError (ANY):", 'except DBAPIError as exc:' in seg)
print("PER-CLASS WARNINGS:", 'isinstance(exc, IntegrityError)' in seg)
PY
#   (d) the WINDOW is stated in the phase report (AC1.14) — EXECUTABLE check.
#   ⚠️ REVISION 8a — the old text had NO executable form (it only said "the
#   phase report MUST contain this sentence", so NOTHING could go red). The
#   required SENTENCE is AC1.14's, character-for-character (the casing IS the
#   criterion's casing — lower-case "the index", capitalised "ABSENT"):
#     the index is ABSENT on live from the promote until the first successful reconcile
: "${PHASE_REPORT:?set PHASE_REPORT to this phase's report file}"
grep -c 'the index is ABSENT on live from the promote until the first successful reconcile' "$PHASE_REPORT"   # expect >= 1
```

---

## 5. Dependencies, rollback, test obligations

- **Depends on:** nothing.
- **Blocks:** Phase 2 (strict) — the carve-out imports `SYSTEM_ROOM_KIND_ARI` and `SYSTEM_ROOM_TREE_SCOPE_ID`; the adopt belt assumes the index. Phase 3 (the reconcile re-attempts the guarded creation).
- **Rollback:** the DOWN is live on both drivers. `DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;` is safe at any time (it removes a constraint, never data). **PostgreSQL DOWN is manual** — `_ensure_postgres_columns` is ensure-only and never drops. `rollback_safe=true` is honest for this delta: additive-only, no data rewrite, no FK, no table. **With `MANUAL: TRUE` the file never enters the migration ledger on its own** ⇒ `rollback_migration` on it raises `MigrationError` — the expected behaviour of a manual-only artefact; an operator who applied it by hand rolls it back by hand (the same DOWN text). ⚠️ **The rollback hazard the operator must know (A-14.7):** rolling back to the OLD binary **with the index live** makes the old per-tree `create_room` violate the index ⇒ auto-join degrades to a **stamped skip** (fail-closed, no crash) — operator-visible, and it belongs in the **rollback runbook** (Phase 5).
- **Test obligations (this phase owns):**
  - the migration applies on SQLite and the index exists with the partial predicate;
  - the DOWN executes (the rollback assertion replaces the prior lane's per-column version — the prior lane's "replacement rollback assertion" pattern, `test_room_migration_runner_execution.py:298+`);
  - the model↔migration↔pin three-way lockstep holds;
  - the constants import and hold their exact values.
- **Test obligations (inherited, must stay green unmodified):** `test_room_models_and_migration.py` — the base-migration column pins (`:164-185`) and the "exactly three create tables" pin (`:140`) are **not** moved by an index-only migration; `test_room_boot_f1_pin.py:186`; `test_room_migration_runner_execution.py` full file.
- **Phase-local risks (carried into the program risk table):** R-XR-19 (the index creator is forgotten ⇒ no index on the live driver — now the **guarded** helper, not a PG mirror statement), R-XR-20 (the missing `text` import ⇒ `ImportError` ⇒ everything reddens), R-XR-8 (the index cannot be created on a database that already holds ≥2 active `ari_room` rows — **D2 contains it**: the guarded creation warns and continues, and Phase 3 re-attempts after the reconcile; the residual is that the DB-level invariant is absent until then — and on live that window is **REAL and OPEN at the promote**, with N = 4 today (D11 / E6/E7/E8): the first boot warns with the count, survives, and the index lands only after the first successful reconcile — **G1.10**), R-XR-1 (the global room's creation is refused by the index while the legacy row is active — the retire-first ordering exists for this). **Sub-risk (no new id — the program risk table is owned by `plan-overview.md`):** the scope key is applied at ONE of its two call sites and not the other ⇒ the fail-open intermediate state returns; G1.9 + Phase 2's G2.1 pin both.

---

## 6. Acceptance criteria

| ID | Criterion |
|----|-----------|
| **AC1.1** | `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` exists with the exact UP/DOWN text of §3.1; `grep -c "CREATE TABLE"` → 0; the DOWN is live and uncommented. |
| **AC1.2** | `models.py` imports `text` and defines `SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"` and `SYSTEM_ROOM_KIND_ARI = "ari_room"` with those exact values; `import daemon.repositories.room.models` succeeds. |
| **AC1.3** | `ChatRoom.__table_args__` contains `uq_chatrooms_system_kind_active` with `unique=True` and the partial predicate on BOTH dialects; the model's `create_all` on a fresh database produces the index. |
| **AC1.4** | `daemon/manager.py` constructs the index's DDL in **exactly one** place — the guarded helper's **parameterised f-string**. **The AUTHORITATIVE command is the INTERPOLATED form:** `grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py` == **1**; the **fully-spelled** literal (`CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active`) == **0**; the index name is bound as `index_name = "uq_chatrooms_system_kind_active"` (≥ 1 hit). ⚠️ **C4 — the BARE prefix is NOT a discriminator and NOT a pass/fail:** it occurs **13** times at base `0f63e145d` (the shared list's other lanes' DDL) ⇒ a correct tree yields **14**, never 1; the old "== 1" conjunct is WITHDRAWN. **The `_ensure_postgres_columns` shared statement list carries NO index statement** (D2) — its `chatrooms.system_kind` ADD COLUMN tuple is untouched, and the shared list's span contains **no** `uq_chatrooms_system_kind_active` (the non-vacuous form of the old conjunct). |
| **AC1.5** | `joined_room_context.py` no longer DEFINES `SYSTEM_ROOM_KIND_ARI` but still **exports** it (the re-import) — `from daemon.services.joined_room_context import SYSTEM_ROOM_KIND_ARI` succeeds and equals `"ari_room"`. |
| **AC1.6** | The three parity pin sets cover the index **including its partial predicate**, on both the SQLite executed schema and the guarded live creation; the prior lane's column/table pins are unmoved and green. |
| **AC1.7** | The `.sql` file carries `-- MANUAL: TRUE` (the runner parses it at `runner.py:133` and skips it at `:858-869`) ⇒ the migration runner **never** auto-applies it ⇒ **the `.sql` runner cannot brick a dev boot**; the file's header states the relation to the guarded creation in one sentence. |
| **AC1.8** | `daemon/manager.py` carries `InstanceManager._ensure_system_room_unique_index()` with the exact shape of T1.9a: `SAVEPOINT ens_system_room_uq` → the DDL → on **ANY** `sqlalchemy.exc.DBAPIError` (R-W3) `ROLLBACK TO SAVEPOINT` + `RELEASE SAVEPOINT` (each individually guarded) → **TWO distinct** `logger.warning` payloads (the uniqueness-conflict one carries `conflicting_active_system_kind_rows` **and** the literal `reconcile required`; the other-fault one carries `error_class=%s` and a DIFFERENT tail) → a `return` (never a raise), with the OUTER `engine.begin()` block itself wrapped so a COMMIT failure cannot escape. The helper is **not** a statement in `_ensure_postgres_columns`' shared list. |
| **AC1.9** | The guarded creation is called **unconditionally** (SQLite and PostgreSQL) immediately after `run_pending_migrations()` (`manager.py:1123`), outside the `is_postgres` block; on a fresh database it is a no-op (`IF NOT EXISTS`), on an existing one it creates the index. |
| **AC1.10** | `find_active_system_room_by_kind` carries the **sentinel-room predicate** (`system_kind` + `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID` + `owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID` + `state == 'active'`); `list_system_rooms_by_kind` is **not** scope-keyed (it is the legacy enumeration surface) and its docstring says so. |
| **AC1.11** | `retire_system_room` exists, is machinery-only, is idempotent, and writes no event row; the absence of a `room_closed` broadcast is **disclosed** in the code comment and in the phase report. |
| **AC1.12** | The SQLite test-DB re-pins are applied at exactly the **six** listed sites (`test_instance_auto_join.py:259/:319/:321/:385` + `test_room_repository.py:1238/:1244`), and **no** SQLite test database holds two ACTIVE `ari_room` rows. ⚠️ **R9-2 — `:294` is NOT a re-pin site and is NOT in this count** (its test seeds exactly ONE ACTIVE `ari_room` row ⇒ the partial unique index never fires ⇒ closing the marker would make it invisible to the ACTIVE-scoped probes and the test's `auto-join: skipped (foreign-owned-system-room)` would be unproducible ⇒ G1.8/AC1.12 red on a correct Phase-1 tree). `:259`/`:385` are **VACUOUS no-ops** (their databases hold one ACTIVE row already) — they are listed because the count must read SIX. |
| **AC1.13** | The guarded-creation unit tests exist (`tests/unit/repositories/test_room_system_room_index_guard.py`): the **duplicate-rows case** (a database seeded with **N ≥ 2** active `ari_room` rows ⇒ the helper returns `created=False`, the count is reported, and **no exception escapes** — the P-17 evidence), the happy path, and the warning payload's literal text. ⚠️ **R-W3 — P-17 gains a second assertion: the CONNECTION STAYS USABLE after the caught failure** (a subsequent statement on the SAME engine succeeds — the transaction was recovered, not poisoned). ⚠️ **S9 — the P-17 fixture builds the `chatrooms` table WITHOUT the model mirror's index** (the fixture creates the table itself, not via `SQLModel.metadata.create_all`) ⇒ the test exercises the GUARDED creation, not the model's `create_all`. |
| **AC1.14** | **The guarded-creation window on live is stated and owned (D11).** The phase report contains, verbatim, the sentence **`the index is ABSENT on live from the promote until the first successful reconcile`** (asserted EXECUTABLY by **G1.10(d)**: `grep -c` over `$PHASE_REPORT` ⇒ ≥ 1; the casing IS the criterion's casing — lower-case "the index", capitalised "ABSENT"). The phase report also states: the first boot of the code cut **will** fail the guarded creation with the live conflict count (N = 4 at 2026-12-03T23:45:15Z), **will** emit the loud warning, **and the boot will survive**; the index lands only when a reconcile has retired **all N** legacy ACTIVE rows and the re-attempt at the end of that reconcile succeeds; the window is **operator-visible** through the warning (`conflicting_active_system_kind_rows=N reconcile required`) and is the reason the guarded path — not the architect's two-cut split — is the ship shape. |

---

## 7. Gates

| ID | Gate | Passes when |
|----|------|--------------|
| **G1.1** | Migration file shape | §4's G1.1 block passes: the file exists; `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active"` == **1**; `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active"` == **1** (the **`^` anchor** — C4: the UNANCHORED count is **2** on a correct tree, the header comment + the live DOWN); `grep -c "CREATE TABLE"` == **0** |
| **G1.2** | Model mirror + import | `import daemon.repositories.room.models` succeeds; the constants hold their exact values; the index appears in `ChatRoom.__table_args__` |
| **G1.3** | The index's DDL is constructed in **exactly one** place | §4's G1.3 block passes. **The AUTHORITATIVE command (one command, one gate):** `grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py` == **1** (the helper's **INTERPOLATED** f-string); the **fully-spelled** literal == **0**; `grep -c "uq_chatrooms_system_kind_active" daemon/manager.py` ≥ **1**; and the helper's python3 snippet prints `GUARD IS OUTSIDE THE SHARED LIST: True`. ⚠️ **C4 — the old bare-prefix conjunct ("`grep -c "CREATE UNIQUE INDEX IF NOT EXISTS"` == 1") is WITHDRAWN**: re-derived at base `0f63e145d` it is **13** ⇒ a correct tree yields **14**. |
| **G1.4** | Three-way lockstep | the two parity test files pass, including the partial-predicate assertion |
| **G1.5** | Live pre-flight — **operator-run, read-only** | the live `SELECT` of §4 returns the active `system_kind` row count (read-only; the gate embeds a live-DB `psql` probe and MUST be run by the operator against the fenced DB, never by an unattended agent); a value ≥ 2 is **reported, not worked around** — with D2 it is **not** a boot blocker |
| **G1.6** | The guarded creation | §4's G1.6 block passes: the helper exists, the SAVEPOINT/ROLLBACK-TO/RELEASE triple is present, the warning payload carries `conflicting_active_system_kind_rows` + `reconcile required`, the helper is **outside** the shared statement list (the check is scoped to the helper's OWN body — the old whole-file conjunct was satisfied by the 13 pre-existing base statements and proved nothing), and the index name is **bound** (`index_name = "uq_chatrooms_system_kind_active"`) rather than spelled into the DDL (the f-string shape — see **G1.3**) |
| **G1.7** | The `.sql` file is RECORD-ONLY | §4's G1.7 block passes: the file carries `-- MANUAL: TRUE` (parsed by the runner), `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active"` == **1**, `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active"` == **1** (the **`^` anchor** — C4), and the runner's manual-skip path covers it |
| **G1.8** | The SQLite test-DB re-pins | the two re-pinned test files pass, and no test database holds two ACTIVE `ari_room` rows |
| **G1.9** | The scope-keyed lookup + the ONE helper (D1 / W4) — **PHASE-1 SCOPE** | §4's G1.9 block passes: the lookup carries **both** sentinel conjuncts in its WHERE clause; **the ONE helper `is_global_system_room` is DEFINED exactly once in `models.py`**; the helper's BODY is bound to the SAME SYMBOLS the SQL WHERE uses (`SYSTEM_ROOM_KIND_ARI` + `SYSTEM_ROOM_TREE_SCOPE_ID`); the helper has all three conjuncts; and the negative control prints `NEGATIVE CONTROL (WRONG CONSTANT) FLIPS THE CONJUNCT CHECK: True`. ⚠️ **C9 — this gate does NOT assert the call-site count** (the call sites are Phase 2's and Phase 3's files and do not exist at the Phase-1 boundary): the count lives in **G2.4 + G2.12** (Phase 2) and **G3.10** (Phase 3). The enumeration API is un-scoped; the carve-out's use of the same helper is asserted by Phase 2's G2.1 |
| **G1.10** | The guarded-creation window on live (D11) — **operator-run, read-only** | §4's G1.10 block passes: the live conflict count is read and **reported** (live: **4** at 2026-12-03T23:45:15Z — the count is a moving target), the index's presence on live is read (**0** = the window is OPEN), the helper's own-transaction + savepoint + fail-soft shape is asserted (**all five prints of G1.10(c) are `True`** — C8), and the phase report carries the window sentence **verbatim** (AC1.14) — asserted EXECUTABLY by G1.10(d)'s `grep -c` over `$PHASE_REPORT` (≥ 1). ⚠️ **operator-run, read-only** — the gate embeds live-DB `psql` probes; it is run by the operator against the fenced DB, never by an unattended agent |
