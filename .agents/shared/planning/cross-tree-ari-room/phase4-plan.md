# Phase 4 — Root Identity + Default-Room Ergonomics

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Implements:** D-XR-8 (root identity — deleted **for CORRECTNESS**, A-14.2), D-XR-9 (default `room_id` — resolved through the **scope-keyed** lookup, D-XR-15), D-XR-10 (the block carries the id).
**Revision 2 (2026-12-04):** the B2 branch's stated justification is **withdrawn** (the probe is instance-scoped, not role-scoped ⇒ the branch returns a FALSE name); the default-room resolver now reads the **scope-keyed** lookup, so a legacy per-tree room can never become the default.

**Revision 4 (2026-12-04 — the governor-council review-fix pass):** the **B2 deletion moved to Phase 2** (S6 — it is correctness-coupled to the **sentinel owner**, so it must ship with the sentinel ownership change, not a phase later): **Phase 2's T2.12** owns the deletion and its anchor (`:370-409`, re-derived at base `0f63e145d` — the plan's earlier `:372-409` started two lines late). **This phase keeps the ROOT-IDENTITY invariants** (a root joins like everyone else: the 8-hex short id, `role="child"`) and the default-room ergonomics. The three input classes' anchors are **re-derived** (§3.3a–c).
**Depends on:** Phase 2 (strict — the B2 branch is dead code only under the sentinel owner; the default resolves Phase 2's global room).
**Blocks:** Phase 5 (the block-content pin and the default-path proofs).

---

## 1. Objective

Two ergonomics changes that the commission bundles as items 2 and 3:

1. **Root identity** — a tree root is an ordinary member of the global room: its `member_name` is its 8-hex short id, its `role` is `"child"`. The B2 root self-join branch (which hard-coded `member_name='owner'`) is deleted.
2. **Default room** — `room_id` becomes OPTIONAL on `room_post`, `room_read` and `room_set_working_tags`. Omitted ⇒ the caller's system Ari room; explicit ⇒ byte-for-byte today's behaviour. The joined-room block carries the room id so the explicit path stays usable.

**The load-bearing property (D-XR-9):** the default is a **convenience, never a grant**. The resolver substitutes a concrete id; the **unchanged** membership gate still refuses a non-member.

---

## 2. File footprint (EXACT — nothing outside this list)

| Path | Action | Change |
|---|---|---|
| `daemon/services/joined_room_context.py` | MODIFY | `_JoinedRoomParts` gains `room_id` (`:626-639`); `_joined_room_parts` derives it; the template gains the id line (`:800-806`); the parts construction (`:728-735`). ⚠️ **The B2 deletion is NOT here — it moved to Phase 2's T2.12 (S6).** |
| `daemon/tools/room.py` | MODIFY | the three input classes (`:392`, `:430`, `:462`); the refusal token; `_resolve_default_room_id`; the resolver wiring in the three verbs |
| `tests/unit/tools/test_instance_auto_join.py` | MODIFY | the root-line pins (`:150-160`, `:653`, `:742`) and the fixture builders that used the tree-scoped `get_system_room` (`:151`, `:400` — `:329` is a COMMENT, not a builder) |
| `tests/unit/services/test_joined_room_context.py` | MODIFY | the block-content pin (`:95`) |
| `tests/unit/tools/test_room_default_system_room.py` | **CREATE** | **B7(c) — the resolver's BEHAVIOURAL tests** (deliverable 3 had NONE): omitted `room_id` resolves to the global room for **all three** tools; a **non-Ari** caller ⇒ refusal **AND no repository call**; an **Ari-not-a-member** ⇒ refused by the **existing** membership gate; an **explicit legacy `room_id`** ⇒ refusal. |
| `tests/unit/tools/fixtures/module_level_inputs_c_base.json` | MODIFY | ⚠️ **R10-1 — DECLARED (the 30th path).** **T4.3 INVALIDATES this fixture:** the three `room_id` inputs become OPTIONAL (nullable, `default=None`), so the fixture's `room` factory entry — which pins the room tool's **agent-visible** input schema — is stale the moment T4.3 lands ⇒ it must be **REGENERATED in the SAME COMMIT** as the schema change (the repo's own precedent: the fixture is regenerated from the schema dump, never hand-edited). The landed implementation regenerated exactly the **three** `room_id`-carrying verbs (`room_post` · `room_read` · `room_set_working_tags`) — each one's `room_id` type/description and its `required` list. The file is in the release diff, so an undeclared path reads as a **LEAK** in Phase 5's **G5.5** (AC5.7) ⇒ it must be **DECLARED**. |

---

## 3. Tasks — the EXACT code to write

### T4.1 — the B2 deletion is DISCHARGED in Phase 2 (S6) — this phase keeps the ROOT-IDENTITY invariants

**The deletion itself moved to Phase 2's T2.12** (the block is `daemon/services/joined_room_context.py:370-409`, re-derived at base `0f63e145d` — the plan's earlier `:372-409` started two lines late). The reason is **correctness coupling**: the B2 branch returns the FALSE name `member_name='owner'` because its probe is **instance-scoped, not role-scoped** — and that is only *correct* to delete once the room's owner is the **sentinel** (a different `instance_id`), i.e. once Phase 2's sentinel ownership lands. Shipping it a phase later would leave a window in which the false name is reachable.

**What THIS phase still owns (the root-identity invariants — the old T4.2):**

- a tree root is an **ordinary member** of the global room: its `member_name` is its **8-hex short id**, its `role` is `"child"`;
- **exactly ONE** membership row exists for that root's `instance_id`;
- the sentinel's own row (`member_name="system"`, `role="owner"`) is a **different** row and is never the root's;
- the hard-coded owner line is **GONE from the source** — the Phase-2 deletion is what makes it impossible, and **Phase 4's gate G4.1 asserts its absence** (the gate is the phase's evidence; the edit is Phase 2's).

**The false-'owner'-name proof (A-14.2) stays in this phase** — it is asserted against the final tree: no code path can return `'owner'` as a member's name, and the plan states the **CORRECT** reason (the probe is instance-scoped, not role-scoped ⇒ it could return the false name), not the withdrawn "dead code" one.


### T4.2 — roots join like everyone (short id, `role="child"`)

No new code: `short_id_member_name` (`joined_room_context.py:154-160`) already derives the 8→12→16 hex prefix, and `_join_member_sync` (`:480-505`) already hard-codes `role="child"`.

**The kept line (verbatim, the line that follows the deleted block):**

```python
    short_id = short_id_member_name(instance_id, existing_member_names)
```

**The invariant to assert:** the global room's roster contains, for a root that joined:
- exactly ONE membership row for that root's `instance_id`;
- `member_name` == the root's 8-hex short id;
- `role` == `"child"` (⇒ reclaimable — the leak the commission orders fixed);
- the sentinel's own row (`member_name="system"`, `role="owner"`) is a **different** row and is never the root's.

**Name-collision note:** the sentinel's member name is `"system"`; short ids are hexadecimal ⇒ `"system"` can never collide with a short id. The tier-4 suffix registry (`membership.py:215-230`) remains the last-resort backstop for two roots whose 16-char prefixes coincide.

### T4.3 — the three optional `room_id` inputs

**Path:** `daemon/tools/room.py`.

**The fixture this task invalidates (R10-1 — DECLARED as the 30th path):** `tests/unit/tools/fixtures/module_level_inputs_c_base.json`
pins the room tool's **agent-visible** input schema; the three `room_id` fields become OPTIONAL here ⇒ the fixture's
`room` factory entry is stale the moment this task lands ⇒ it must be **REGENERATED in the SAME COMMIT** as the schema
change (the repo's own precedent — the fixture is regenerated from the schema dump, never hand-edited). The landed
implementation regenerated exactly the **three** `room_id`-carrying verbs (`room_post` · `room_read` ·
`room_set_working_tags`). Because the file is in the release diff it must be **DECLARED** in **all three** copies of
the declared set — this plan set's `plan-overview.md` §2.3 (the table and the verbatim block), the ledger's
**XR-C-30** (byte-identical to the overview's block), and `phase5-plan.md` §3.5's `/tmp/declared_paths.txt` filter —
or Phase 5's **G5.5** reads it as an undeclared **LEAK**.

**3.3a — `RoomPostInput`.** ⚠️ **ANCHOR RE-DERIVED at base `0f63e145d`** (the leader's dispatch named it ~`:390`; the class is at `:392` and its `room_id` field at `:395`):

```python
class RoomPostInput(BaseModel):
```

The current field:

```python
    room_id: Annotated[
        str,
        Field(description="The chatroom UUID you are a member of."),
    ]
```

becomes:

```python
    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
```

**3.3b — `RoomReadInput`.** ⚠️ **ANCHOR RE-DERIVED at base `0f63e145d`** (the leader's dispatch named it ~`:429`; the class is at `:430` and its `room_id` field at `:433`):

```python
class RoomReadInput(BaseModel):
```

The current field:

```python
    room_id: Annotated[
        str,
        Field(description="The chatroom UUID you are a member of."),
    ]
```

becomes the **same** block as 3.3a:

```python
    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
```

**3.3c — `RoomSetWorkingTagsInput`.** ⚠️ **ANCHOR RE-DERIVED at base `0f63e145d`** (the leader's dispatch named it ~`:460`; the class is at `:462` and its `room_id` field at `:465`):

```python
class RoomSetWorkingTagsInput(BaseModel):
```

The current field:

```python
    room_id: Annotated[
        str,
        Field(description="A chatroom UUID where you have an ACTIVE membership."),
    ]
```

becomes:

```python
    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
```

⚠️ **The three blocks are byte-identical to each other** — one description string, three places. The ledger asserts the shape, not three different texts.

### T4.4 — the refusal token + the resolver

**3.4a — the token.** Beside the existing room tokens (`daemon/tools/room.py:144-169`):

```python
TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"
```

**3.4b — the resolver.** Module level in `daemon/tools/room.py` (beside `_gate`, `:240`):

```python
async def _resolve_default_room_id(
    room_id: str | None,
    caller_agent_id: str,
    room_service: Any,
) -> tuple[str | None, str | None]:
    """Resolve the OPTIONAL room_id (SYSTEM-LEVEL COMMISSION #2).

    Returns (resolved_room_id, refusal_text). A refusal WINS.

    An explicit room_id is returned byte-for-byte — today's behaviour,
    unchanged. An omitted room_id resolves to the caller's system Ari
    room for Ari callers only.

    The default is a CONVENIENCE, never a grant: the resolved id is
    handed to the UNCHANGED membership gate, which still refuses a
    non-member. The prior lane's contract — "room_id is an
    authorization witness" — is preserved: the default only
    substitutes a concrete id for an omitted one.
    """
    if room_id is not None:
        return room_id, None
    from daemon.services.joined_room_context import (
        ARI_ROOM_JOIN_AGENT_IDS,
        SYSTEM_ROOM_KIND_ARI,
    )
    if caller_agent_id not in ARI_ROOM_JOIN_AGENT_IDS:
        return None, (
            "the omitted room_id default is the system Ari room, which "
            "is available to Ari agents only — pass room_id explicitly"
        )
    room = await asyncio.to_thread(
        room_service._repo.find_active_system_room_by_kind,
        SYSTEM_ROOM_KIND_ARI,
    )
    # The lookup is the SCOPE-KEYED one (D-XR-15 / Phase 1's T1.8a): a
    # LEGACY per-tree ari_room room can never become the default.
    if room is None:
        return None, (
            "system room not materialized (it materializes on the first "
            "Ari spawn)"
        )
    return room.get("room_id"), None
```

**Refinement of the analysis's signature:** the analysis sketched a two-argument sync resolver; the resolution needs a **database read**, so the resolver takes the room service and is `async`, with the read inside `asyncio.to_thread` (event-loop discipline, constraint 4). The **refusal taxonomy is exactly as the analysis states it**:

| Caller + input | Resolution | Refusal |
|---|---|---|
| explicit `room_id` | returns it **byte-for-byte** | none |
| omitted, non-Ari | — | `default-room-not-available` + "the omitted room_id default is the system Ari room, which is available to Ari agents only — pass room_id explicitly" |
| omitted, Ari, no system room | — | `default-room-not-available` + "system room not materialized (it materializes on the first Ari spawn)" |
| omitted, Ari, system room exists, caller NOT a member | **SUCCEEDS** (a concrete id) | **none from the resolver** — the EXISTING membership gate refuses (`TOKEN_NOT_A_MEMBER` on post/tags; `RoomNotFoundError` → `room-not-found` on read) |
| omitted, Ari, only a **LEGACY** per-tree `ari_room` room exists | **REFUSES** (the scope-keyed lookup returns nothing) | `default-room-not-available` + "system room not materialized (it materializes on the first Ari spawn)" — a legacy room is **never** the default |

### T4.5 — wire the resolver into the three verbs

**Rule (D-XR-9): the resolution runs FIRST after `_gate`, BEFORE any repository call.**

**Insertion point (B7(b) — re-derived at base `0f63e145d`, PER VERB):** the bind + guard pair is **DIFFERENT in each verb** — MEASURED at base `0f63e145d`:

| verb | `def` | `room_service = _room_service(manager)` | `if room_service is None:` |
|---|---|---|---|
| `room_create` (**NOT** one of the three verbs) | `:540` | `:577` | `:578` |
| **`room_post`** | `:649` | **`:661`** | **`:662`** |
| **`room_read`** | `:938` | **`:950`** | **`:951`** |
| **`room_set_working_tags`** | `:1076` | **`:1090`** | **`:1091`** |

⇒ the resolver goes into **`room_post` (after `:662`), `room_read` (after `:951`) and `room_set_working_tags` (after `:1091`)** — in each case **after the `room_service is None` guard and before the first `room_service.` touch** in that verb's OWN body.

⚠️ **The earlier clause "NOT `:661`" was WRONG and is DELETED (REVISION 8a / F14):** `:661` **IS** `room_post`'s bind site and `:662` its guard; `:577`/`:578` belong to `room_create`. (The earlier text called `:661` "a SECOND verb's bind site" while simultaneously asserting the resolver was not there — the two statements contradicted each other.) **The NORMATIVE RULE is UNCHANGED** — "after the `room_service is None` guard, before the first `room_service.` touch, in each verb body" — and the per-verb anchors above are its EVIDENCE.

Placing the resolver "immediately after the `_gate` check" WITHOUT first binding `room_service` (i.e. before that verb's own bind line) leaves `room_service` UNBOUND ⇒ `NameError` at runtime. **G4.3 asserts this ordering PER VERB BODY** (the window is bounded by the verb's own body — F13).

**3.5a — `room_post` (def `:649`; the bind `:661`; the guard `:662`).** After the `_gate` check and after the `room_service is None` guard at `:662`, before the first `room_service.` touch in `room_post`'s own body:

```python
            resolved_room_id, default_refusal = await _resolve_default_room_id(
                room_id, caller_agent_id, room_service
            )
            if default_refusal is not None:
                return _refusal(
                    "room_post",
                    TOKEN_DEFAULT_ROOM_NOT_AVAILABLE,
                    default_refusal,
                )
            room_id = resolved_room_id
```

**3.5b — `room_read` (def `:938`; the bind `:950`; the guard `:951`).** The same shape, with `"room_read"` as the label.

**3.5c — `room_set_working_tags` (def `:1076`; the bind `:1090`; the guard `:1091`).** The same shape, with `"room_set_working_tags"` as the label.

**Three invariants the ledger asserts:**
1. the resolver call precedes every `room_service`/`repo` touch in each verb;
2. the **explicit** path's behaviour is unchanged (the resolver returns the id untouched);
3. a non-member Ari that omits `room_id` is refused by the **existing** membership gate — the resolver must NOT refuse it.

### T4.6 — the joined-room block carries the room id

**3.6a — the NamedTuple.** `daemon/services/joined_room_context.py:626-639` gains one field:

```python
class _JoinedRoomParts(NamedTuple):
    """The FOUR sections of one room's block, BEFORE the budget fit.

    Split out of the renderer so the JOINED builder can size the
    per-room budget across N rooms BEFORE any section is rendered (the
    section-aware fit needs the room count).
    """

    label: str
    own: str
    room_id: str
    guidelines: str
    roster_line: str
    digest_header: str
    digest_body: str
```

**3.6b — the derivation.** Inside `_joined_room_parts` (`:642`), beside `room_label` and `own_label` — the id is escaped exactly like every other block string (`:655-663` discipline):

```python
    room_id = escape_for_context_block(
        str(room.get("room_id") or "").replace("\n", " ")
    )
```

The `room` argument is already a parameter of `_joined_room_parts`, so **no signature change** is needed — the id is derived from the same payload the label comes from.

**3.6c — the construction** (`:728-735`) gains the field:

```python
    return _JoinedRoomParts(
        label=room_label,
        own=own_label,
        room_id=room_id,
        guidelines=ROOM_GUIDELINES_TEXT,
        roster_line=roster_line,
        digest_header=digest_header,
        digest_body=digest_body,
    )
```

**3.6d — the template** (`:800-806`) gains one line:

```python
    return (
        f'[TEAM ROOM] "{label}" — '
        f"your name in this room: {parts.own}\n"
        f"room id: {parts.room_id}\n"
        f"{parts.guidelines}\n"
        f"{parts.roster_line}\n"
        f"{parts.digest_header}\n"
        f"{digest_body}"
    )
```

**Budget impact:** +≈50 chars against `ROOM_BLOCK_MAX_CHARS = 4000` (`:78`) ⇒ **no cap change**; `ROOM_LABEL_MAX_CHARS = 384` untouched; the section-aware fit (`:903+`) absorbs the extra line.

### T4.7 — the test supersessions

**`tests/unit/tools/test_instance_auto_join.py`:**

- **`:150-160`** — the exact owner line + the "EXACTLY ONE membership row … it is the OWNER row" assertion. The **new** truth:

  ```python
      # SYSTEM-LEVEL COMMISSION #2: the tree root joins the GLOBAL room
      # like every other member — its 8-hex short id, role 'child'. The
      # room's owner row is the SENTINEL's, not the root's.
      assert result == (
          f"room join: room={rid} member_name='{expected_short_id}' "
          "(naming: tier 1 parent-provided)"
      ), result
      # EXACTLY ONE membership row for the root — a 'child' row.
  ```

  where `expected_short_id` is the root's 8-hex short id. ⚠️ The reviewer must check the re-pin asserts the **NEW truth** (exactly one row, the short-id name, `role == "child"`), not merely that it is green (R-XR-11).

⚠️ **R9-4 — THE PIN MUST MATCH THE UNCHANGED PRODUCER (verbatim):** `daemon/services/joined_room_context.py:463` (base `0f63e145d`) emits, unchanged by this plan set:

```python
        return f"room join: room={room_id} member_name='{final_name}' (naming: tier 1 parent-provided)"
```

⇒ the pinned assertion carries **the quotes around the member name** (`member_name='{expected_short_id}'`) **and** the ` (naming: tier 1 parent-provided)` **suffix** — the earlier pin (`member_name={expected_short_id}`, no quotes, no suffix) **contradicted the producer** and would be RED against an unchanged file. The **exactly-one-row** and **`role == "child"`** assertions are **kept unchanged** (they are the NEW truth; only the join-line FORMAT is corrected).
- **`:151`, `:400`** — the fixture builders that used the **tree-scoped** `room_repo.get_system_room("root-1", SYSTEM_ROOM_KIND_ARI, ARI_ROOM_NAME)` must switch to the **global** lookup, because the global room's `tree_root_id` is the sentinel, not `"root-1"`: (⚠️ REVISION 8a — `:329` is a **COMMENT** — *"``get_system_room`` — from the SEEDED markers by ``created_at``"* — NOT a fixture builder; it is removed from this list.)

  ```python
      rid = room_repo.find_active_system_room_by_kind(SYSTEM_ROOM_KIND_ARI)["room_id"]
  ```

- **`:653`** `test_helper_level_explicit_join_yields_a_room_join_line` and **`:742`** `test_explicit_join_yields_two_room_join_lines` — both assert the `'owner'` name inside the join line; they now assert the short id.

**`tests/unit/services/test_joined_room_context.py:95`** — `test_the_block_carries_the_own_name_the_roster_and_the_digest` gains the id line assertion:

```python
      assert "room id:" in block
      assert room_id in block
```

---

## 4. Verification steps

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room

# G4.1 — the B2 branch and the hard-coded owner line are GONE
grep -nE "member_name\s*=\s*['\"]owner['\"]" daemon/services/joined_room_context.py            # expect EMPTY
grep -n "_has_owner" daemon/services/joined_room_context.py                       # expect EMPTY
grep -n "instance_id == tree_root" daemon/services/joined_room_context.py          # expect EMPTY

# G4.2 — the three inputs carry the OPTIONAL room_id
#   (B6: assert on the `room_id` field ITSELF — a segment test is vacuous because
#   `tag: Annotated[str | None, Field(default=None, …)]` (room.py:455-460) makes
#   the segment print OPTIONAL: True while `room_id` stays a required `str`.)
python3 - <<'PY'
from daemon.tools.room import RoomPostInput, RoomReadInput, RoomSetWorkingTagsInput
for cls in (RoomPostInput, RoomReadInput, RoomSetWorkingTagsInput):
    f = cls.model_fields["room_id"]
    optional = (f.default is None) and (f.is_required() is False)
    print(f"{cls.__name__} room_id OPTIONAL:", optional, "| default=", f.default, "| required=", f.is_required())
PY
grep -n 'TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"' daemon/tools/room.py

# G4.3 — the resolver runs FIRST after _gate, before any repository touch
#   (B7(b): the resolver must appear AFTER the `room_service is None` guard and
#   BEFORE the FIRST `room_service.` attribute touch INSIDE THAT VERB'S OWN
#   BODY — placing it before the guard leaves `room_service` UNBOUND ⇒ NameError.)
#   ⚠️ REVISION 8a (F13) — the WINDOW IS NOW THE VERB'S OWN BODY, bounded by
#   the next same-indent `def`/`async def`/decorator. The old form took
#   EVERYTHING after `async def {fn}(` (`src.split(...,1)[1]`), so `.index()`
#   could match a LATER verb's `room_service.` site — the gate printed True
#   even when the resolver was REMOVED, placed BEFORE the guard, or placed
#   after the first service touch. The comparison is now against the FIRST
#   `room_service.` touch **in that body** (not the first one after the
#   resolver).
#   ⚠️ NEGATIVE CONTROL: the SAME predicate, run on a MUTATED body (the
#   resolver REMOVED, and then the resolver MOVED BEFORE the guard), MUST
#   print False — a gate that cannot go red proves nothing.
python3 - <<'PY'
import re
src = open('daemon/tools/room.py').read()

def verb_body(src, fn):
    """The body of `fn` — bounded by the NEXT same-indent `def`/`async def`/
    decorator, so a LATER verb's text can never satisfy a check scoped to
    THIS one."""
    m = re.search(rf'^(    )async def {fn}\(', src, re.M)
    if m is None:
        raise SystemExit(f'VERB NOT FOUND: {fn}')
    indent = m.group(1)
    rest = src[m.end():]
    nxt = re.search(rf'^{indent}(async def |def |@)', rest, re.M)
    return rest[:nxt.start()] if nxt else rest

def verdict(body):
    try:
        gate  = body.index("_gate(")
        guard = body.index("if room_service is None:", gate)
        res   = body.index("_resolve_default_room_id(", guard)
        svc   = body.index("room_service.")
    except ValueError:
        return False
    return guard < res < svc

def mutate_remove(body):
    """The resolver call is GONE."""
    return body.replace("await _resolve_default_room_id(",
                        "await _resolve_default_room_id_DISABLED(")

def mutate_move(body):
    """The resolver call is MOVED BEFORE the `room_service is None` guard."""
    b = mutate_remove(body)
    return b.replace(
        "if room_service is None:",
        "await _resolve_default_room_id(room_id, caller_agent_id, room_service)\n"
        "        if room_service is None:",
        1,
    )

for fn in ("room_post", "room_read", "room_set_working_tags"):
    body = verb_body(src, fn)
    print(f"{fn}: GUARD < RESOLVER < FIRST room_service TOUCH:", verdict(body))
    print(f"{fn}: NEGATIVE CONTROL (RESOLVER REMOVED) FLIPS:",
          verdict(mutate_remove(body)) is False)
    print(f"{fn}: NEGATIVE CONTROL (RESOLVER MOVED BEFORE THE GUARD) FLIPS:",
          verdict(mutate_move(body)) is False)
PY

# G4.4 — the block template carries the id line
#   ⚠️ C4 — the command below IS the ledger's XR-C-27 command, and it is the
#   **BRE** form (`grep -n '...'`), NOT a `-F` form. In a BRE `\\` matches ONE
#   literal backslash and `n` matches the letter ⇒ the pattern matches the
#   source's single `\n`. ⚠️ **REVISION 8a — the earlier explanation was WRONG
#   and is corrected here**: it claimed "the ledger's `-F` form (XR-C-27)
#   returns 0 on a CORRECT tree". The ledger never used a `-F` form for
#   XR-C-27 — it uses `-F` for **XR-C-28**, whose needles carry NO backslash and
#   are therefore `-F`-safe. A `-F` form of THIS needle WOULD be wrong (it
#   would demand TWO literal backslashes), but the ledger does not use one.
#   ⚠️ C4 / XR-C-28 — the counts are BY NAME, not file-wide: the base file already
#   carries 3 hits of 'room_id: str' (`:233`, `:482`, `:517`) and 4 hits of
#   'room_id=room_id,' (`:429`, `:443`, `:502`, `:563`) — a file-wide grep can
#   never be the discriminator.
grep -n 'f"room id: {parts.room_id}\\n"' daemon/services/joined_room_context.py   # expect 1
grep -n "room_id: str" daemon/services/joined_room_context.py                    # the NamedTuple field
grep -A 14 "class _JoinedRoomParts" daemon/services/joined_room_context.py | grep -c "room_id: str"   # expect 1 (the NamedTuple field, BY NAME)
#   C4 (a THIRD instance, found by re-executing the gate against the simulated
#   tree): the -A 20 window does NOT reach the construction - `def
#   _joined_room_parts` is at :642 and the `return _JoinedRoomParts(` call is
#   at :728 (86 lines later) => the window returned 0 on a CORRECT tree.
#   The AUTHORITATIVE window is the CONSTRUCTION itself:
grep -A 9 "return _JoinedRoomParts(" daemon/services/joined_room_context.py | grep -c "room_id=room_id,"   # expect 1 (the construction, BY NAME)
#   and the THREE INPUT CLASSES by FIELD (B6 — segment test is vacuous):
python3 - <<'PY'
from daemon.tools.room import RoomPostInput, RoomReadInput, RoomSetWorkingTagsInput
for cls in (RoomPostInput, RoomReadInput, RoomSetWorkingTagsInput):
    f = cls.model_fields["room_id"]
    print(cls.__name__, "ROOM_ID IS OPTIONAL:", (f.default is None) and (not f.is_required()))
PY

# G4.5 — the tool surface did NOT grow
python3 -m pytest tests/unit/tools/test_pok_gate_tool_unit.py -q -k "tool_names or known"   # KNOWN_TOOL_NAMES == 272, unmodified

# G4.6 — the phase's tests
#   R9-4: the auto-join join-line pins assert the UNCHANGED producer's format
#   (joined_room_context.py:463): f"room join: room={rid} member_name='{short_id}' (naming: tier 1 parent-provided)"
python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/services/test_joined_room_context.py tests/unit/tools/test_room_default_system_room.py -q

# G4.7 — the FALSE name is IMPOSSIBLE (A-14.2): no code path can return
#        member_name='owner' for a non-sentinel member
grep -nE "member_name\s*=\s*['\"]owner['\"]" daemon/services/joined_room_context.py   # expect EMPTY (the hard-coded owner line is gone)
grep -n "_has_owner" daemon/services/joined_room_context.py              # expect EMPTY (the instance-scoped probe is gone)
grep -n "instance_id == tree_root" daemon/services/joined_room_context.py # expect EMPTY

# G4.9 — the A-7 INVARIANT RE-CHECKED AT PHASE 4's BOUNDARY
#   ⚠️ REVISION 8a — Phase 1's A-7 invariant ("no SQLite test database may
#   hold TWO ACTIVE ari_room rows") was asserted ONLY at Phase 1's boundary
#   (G1.8), but Phase 4 MODIFIES the SAME test file's fixtures
#   (tests/unit/tools/test_instance_auto_join.py — the root-line pins AND the
#   two fixture builders). The invariant is therefore RE-CHECKED here: the
#   Phase-4 fixture edits must not create a SECOND ACTIVE ari_room row in any
#   test database (the model mirror's partial unique index enforces it at the
#   DB level ⇒ a violation ERRORS and the run goes red).
python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q
#   and the Phase-4 fixture builders now read the GLOBAL room (the scope-keyed
#   lookup), never a tree-scoped one:
grep -c 'find_active_system_room_by_kind' tests/unit/tools/test_instance_auto_join.py   # expect >= 2 (the two fixture builders)
grep -c 'get_system_room("root-1"' tests/unit/tools/test_instance_auto_join.py          # expect 0 (the tree-scoped builder is gone)

# G4.8 — the default resolver reads the SCOPE-KEYED lookup (D1)
grep -n "find_active_system_room_by_kind" daemon/tools/room.py   # expect >= 1
grep -n "find_active_system_room_by_kind" -A 20 daemon/repositories/room/repository.py | grep -c "SYSTEM_ROOM_TREE_SCOPE_ID"   # expect 2 (the scope key) — widened from -A 8 (brittle; the two literals land at offsets +7/+8 of the def)
```

---

## 5. Dependencies, rollback, test obligations

- **Depends on:** Phase 2 (strict).
- **Blocks:** Phase 5.
- **Rollback:** every change is code-only and reversible by reverting the commit. ⚠️ The `room id:` line is **additive to the agent-facing prompt surface** — reverting removes it (no persisted state). The optional `room_id` is a schema relaxation — reverting restores the required field (no persisted state).
- **Test obligations (this phase owns):**
  - a root joining the global room produces exactly one membership row, `member_name` == the 8-hex short id, `role == "child"`;
  - the hard-coded `'owner'` line is absent from the source, and **no** code path can return `'owner'` as a member's name (the false name is impossible, A-14.2);
  - an omitted `room_id` when only a **legacy** per-tree `ari_room` room exists is refused with `default-room-not-available` (the scope-keyed lookup ⇒ a legacy room is never the default);
  - the three inputs accept an omitted `room_id` and reject nothing else (the other fields' validation is unchanged);
  - a non-Ari caller with an omitted `room_id` receives `default-room-not-available` **and no repository call**;
  - an Ari caller with an omitted `room_id` and no system room receives `default-room-not-available` with the not-materialized message;
  - an Ari caller with an omitted `room_id` that is **not a member** is refused by the **existing** membership gate (the resolver succeeds);
  - the explicit path is byte-for-byte unchanged (a differential against the base);
  - the joined-room block carries `room id: <id>` and stays within `ROOM_BLOCK_MAX_CHARS = 4000`.
- **Test obligations (inherited, must stay green unmodified):** `tests/unit/tools/test_pok_gate_tool_unit.py:1009`; `tests/unit/tools/test_spawn_room_join.py:163-171` (the spawn param surface, not the room inputs); `tests/unit/services/test_joined_room_context.py:349/:297/:609`.
- **Phase-local risks (carried into the program risk table):** R-XR-5 (the default becomes an authorization bypass), R-XR-6 (the resolver runs after a repository call), R-XR-7 (the default leaks the global room's existence to a non-Ari), R-XR-11 (the re-pin is written too broadly), R-XR-12 (the block exceeds its cap).

---

## 6. Acceptance criteria

| ID | Criterion |
|----|-----------|
| **AC4.1** | The B2 branch is gone from `daemon/services/joined_room_context.py`; the strings `member_name='owner'`, `_has_owner` and `instance_id == tree_root` do **not** appear in the file. |
| **AC4.2** | A root that joins the global room has exactly one membership row whose `member_name` is its 8-hex short id and whose `role` is `"child"`; the sentinel's `"system"` owner row is a separate row. |
| **AC4.3** | `RoomPostInput`, `RoomReadInput` and `RoomSetWorkingTagsInput` all declare `room_id` as `str \| None` with `default=None`. |
| **AC4.4** | `_resolve_default_room_id` exists and implements the four-row taxonomy of §3.4b exactly, including the token `default-room-not-available` and both refusal messages. |
| **AC4.5** | In all three verbs the resolver call sits **after** `_gate`, **after** the `if room_service is None:` guard, and **before** the FIRST `room_service.` attribute touch **inside that verb's OWN body** — asserted structurally by **G4.3**, whose window is the verb's body bounded by the next same-indent `def`/`async def`/decorator (so a LATER verb's touch can never satisfy it), and whose two negative controls (the resolver REMOVED, the resolver MOVED BEFORE the guard) both flip the predicate to `False`. |
| **AC4.6** | An omitted `room_id` from a **non-member** Ari is refused by the **existing** membership gate, not by the resolver. |
| **AC4.7** | The explicit `room_id` path is byte-for-byte identical to the base for all three verbs (differential test). |
| **AC4.8** | The joined-room block contains `room id: <room_id>` and its total length stays ≤ `ROOM_BLOCK_MAX_CHARS = 4000`. |
| **AC4.9** | `KNOWN_TOOL_NAMES == 272` is green with **zero** modification to `tests/unit/tools/test_pok_gate_tool_unit.py:1009` — the tool surface did not grow. |
| **AC4.10** | The re-pinned auto-join tests assert the NEW truth (one row, short-id name, `role == "child"`) — not merely that they are green. ⚠️ **R9-4 — the join line is asserted in the UNCHANGED PRODUCER'S FORMAT:** `joined_room_context.py:463` emits `f"room join: room={room_id} member_name='{final_name}' (naming: tier 1 parent-provided)"` ⇒ the pinned assertion carries the **quotes** around the member name **and** the ` (naming: tier 1 parent-provided)` **suffix**; a pin missing either is RED against an unchanged producer. |
| **AC4.11** | **The false `'owner'` name is impossible:** the B2 branch is gone (no `member_name='owner'`, no `_has_owner`, no `instance_id == tree_root` in the file) **and** the plan states the CORRECT reason (the probe is instance-scoped, not role-scoped ⇒ it could return the false name), not the withdrawn "dead code" one. |
| **AC4.12** | The default-room resolver resolves through the **scope-keyed** lookup: a legacy per-tree `ari_room` room is never returned as the default; the refusal text is the existing "system room not materialized" one. |

---

## 7. Gates

| ID | Gate | Passes when |
|----|------|--------------|
| **G4.1** | The B2 branch is gone | G4.1's three greps are **EMPTY** |
| **G4.2** | The three optional inputs + the token | G4.2 prints `OPTIONAL: True` three times; the token line is present |
| **G4.3** | The resolver's placement, PER VERB BODY | §4's G4.3 block prints, for each of `room_post` / `room_read` / `room_set_working_tags`: `GUARD < RESOLVER < FIRST room_service TOUCH: True` **and** both negative controls (`RESOLVER REMOVED` FLIPS / `RESOLVER MOVED BEFORE THE GUARD` FLIPS) print `True`. ⚠️ **F13 — the window is the verb's OWN body** (bounded by the next same-indent `def`/`async def`/decorator) and the comparison is against the FIRST `room_service.` touch **in that body**; the old `src.split(f"async def {fn}(",1)[1]` window could match a LATER verb's site and printed `True` even with the resolver removed |
| **G4.4** | The block carries the id | §4's G4.4 block passes: the ledger's XR-C-27 command — the **BRE** form `grep -n 'f"room id: {parts.room_id}\\n"'` — finds **exactly one** `room id:` line (⚠️ REVISION 8a: the earlier text wrongly described XR-C-27 as a `-F` form and said the `-F` form returns 0; the ledger uses `-F` for **XR-C-28** only, whose needles carry no backslash — C4/XR-C-27); the NamedTuple field is counted **BY NAME** (`grep -A 14 "class _JoinedRoomParts" ... \| grep -c "room_id: str"` == **1**); the construction is counted **BY NAME** (`grep -A 9 "return _JoinedRoomParts(" ... \| grep -c "room_id=room_id,"` == **1** — the `-A 20` window on the DEF does NOT reach it — C4); and the three optional input classes are asserted by name |
| **G4.5** | The tool surface is unchanged | G4.5 passes with the pin file unmodified |
| **G4.6** | The phase's tests | the auto-join + joined-room-context tests pass — with the join-line pins in the **producer's format** (`member_name='{short_id}' (naming: tier 1 parent-provided)`, R9-4) |
| **G4.7** | The false name is impossible | G4.7's three greps are **EMPTY** |
| **G4.8** | The default resolves through the scope-keyed lookup | G4.8's greps pass and the legacy-room refusal test passes |
| **G4.9** | The **A-7 invariant RE-CHECKED at Phase 4's boundary** | §4's G4.9 block: the two A-7 re-pinned test files pass (a second ACTIVE `ari_room` row would raise at the DB level and go red), `grep -c 'find_active_system_room_by_kind' tests/unit/tools/test_instance_auto_join.py` >= **2** (the two fixture builders now read the GLOBAL room), and `grep -c 'get_system_room("root-1"' ...` == **0** (the tree-scoped builder is gone) — the Phase-4 fixture edits must not create a second ACTIVE `ari_room` row |
