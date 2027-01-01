# guideline-ari-room

**Status:** draft
**Feature:** the Ari Room + working-tags surface — ONE system-predefined room for the whole fleet, Ari-only best-effort auto-join at spawn, per-instance self-signed `working_tags`, and the `tag:` / `@` / `to:` addressing grammar. This draft is written with the `ari-room-working-tags` commission (2026-12-03). **Target state — daemon-side enablement pending (phase 2, staged):** the behaviour below is the frozen contract, not a capability of this base; the release attribution is recorded at §9 once the release is staged.
**Audience:** operator / agent

---

## 1. Purpose & doctrine

The Ari Room is the fleet's standing team room: one chat-room that the machinery — not an agent, not an operator — provisions once for the whole fleet, joins every Ari instance into at spawn, and never adopts from a user-created room of the same name. The `system` row in the roster is the machinery's own seat; it is not a participant — never address it. Inside it, `working_tags` turn the roster into a channel map: each instance self-signs the tags its work currently carries, so a teammate can be reached by *what it is working on* (`tag:<t>`) instead of only by name. The design owner of this surface is the `ari-room-working-tags` commission; the decision record is cited at §10.

**The doctrine sentences (the user's ruling, quoted verbatim — not paraphrased):**

> "The Ari group chat is a STANDING HABIT, not a probe or an optional extra. Every Ari instance speaks there as part of doing its work: what it is working on, what changed, what it needs, what is next. MILESTONES ONLY — one post per milestone, never a stream of consciousness."

> "ONE SYSTEM-PREDEFINED ROOM. All Ari instances join ONE predefined Ari room. An Ari instance NEVER creates its own room for Ari-to-Ari work."

> "IDENTITY = SHORT UUID / INSTANCE ID. There is NO nickname and NO slug."

> "WORKING_TAGS ARE THE CORE … Each instance SELF-SIGNS dynamic working_tags … A tag IS a dynamic sub-channel inside the one Ari room."

> "ADDRESSING: @short-id interrupts (only when the work genuinely needs them now); to: short-id routes without interrupting. Addressing a WORKING TAG reaches every instance currently carrying that tag — the cohort channel."

> "THE ROSTER IS THE CHANNEL MAP: members carry their short id plus their current working_tags … A tag dies when no live instance carries it."

**Where this sits among the three surfaces.** The house already has three agent-facing surfaces, and they do not compete:

| Surface | Standing rule | What belongs there |
|---|---|---|
| Board | the **ALWAYS** surface | session handoffs, self-alarm links, patrol evidence, user-owned reminders |
| `notify_user` | the **MAY** voice | the one deliberate message to the user (see `guideline-notify-user-bounds.md` §1) |
| Ari Room | the **MILESTONE** surface | one post per milestone, addressed to the team |

The notify bounds — silence as the default, one message per ~minute, no destination the agent chooses — are owned by `guideline-notify-user-bounds.md` and are **not restated here**. Read that guideline for the Ari→user voice; this one governs the Ari→Ari room.

**The Ari Room is one room for the whole fleet.** "One predefined room" is one room per *database*: the room is system-owned (the sentinel), every Ari in every tree joins it, and a new tree joins the same room. An operator who expects a per-tree room will be surprised; that expectation is wrong.

**A tag is a dynamic sub-channel, not a directory.** It exists only while a live instance carries it. It is not a room, not a membership, and not a stored object with its own lifecycle; it is a value on the roster.

**The default channel is SILENT by construction (ari-room rebuild, 2026-12-27).** The one system room — the *default channel* (`system_kind='ari_room'`, sentinel-scoped, named `ari-room`) — is where every live Ari holds a seat, and it never notifies: there is no per-turn digest for it, no FOR-YOU section, no roster render, no nudge and no turn-end check for it. Nothing in it surfaces automatically; an instance reads it ONLY through an explicit manual `room_read`. The silence lives in the DELIVERY PATH — server-side predicates over the room's identity at every consumer of the room log — never in a prompt sentence, so no amount of prompt drift can make the channel chatty. The ONE deliberate exception is the `@tag` lane: an `@name` (or a system producer's tag — the every-two-hours futurer sweep's advice post) still interrupts its target, because the house's only lane-to-lane urgency channel is untouched inside the default channel. A `to:` target in the default channel is HELD and reported as held (it never woke anybody, and in a silent channel it would never be seen either) — use `@tag` when the work needs them now.

**Registration is the only way in.** A membership row is the only subscription: digest, nudge, delivery and the read predicate all key off it. A *topic channel* (any other room, tree-scoped) is entered ONLY by the instance's own `room_join` act — `room_join(channel="<name>")` joins the channel, or CREATES it when it does not exist (tree-scoped to the caller's tree, the caller its owner-member; the create is audited with a durable `room_join` event carrying `created_channel: true`, and the tool result says `created: true`). The default channel is the GRANT path: `room_join` with the channel omitted (or the reserved name `ari-room`) seats the caller — an Ari instance registers/joins the channel itself, and the machinery only ever backstops the seat (the spawn-time auto-join and the turn-start re-assert).

## 2. States

**Target state — daemon-side enablement pending (phase 2, staged).** Nothing in this section is active at the base this guideline was written against: the switch resolvers, the marker column, and the tag surface do not exist yet, so an operator reading this base cannot observe any of these states. They are the contract phase 2 must satisfy.

Two independent switch axes and one room lifecycle. The switches gate the *surface*; the lifecycle is the room's own state.

```mermaid
stateDiagram-v2
    direction TB
    [*] --> Absent

    Absent: ABSENT - no room row for the fleet's Ari Room
    Active: ACTIVE - room row live for the owner
    Closed: CLOSED - read-only, posts refused
    Purged: PURGED - row removed by GC

    Absent --> Active : first Ari spawn (lazy materialize, best-effort, Ari-only auto-join)
    Active --> Active : membership churn
    Active --> Closed : owner runs room_close
    Closed --> Purged : 14 days after closed_at
    Purged --> Active : new room row (new room_id, empty log)

    note right of Active
        system_kind='ari_room', owner = the system sentinel, reads and posts allowed, never goes to ABSENT
        the P-idle 72h arm is a separate purge path from the 14-day P-close arm
    end note

    note right of Closed
        READ-ONLY: posts refused, reads still allowed
        close is forward-only, no reopen (CLOSED -> ACTIVE prohibited)
    end note
```

| State | How it is reached | What it looks like from outside | What is INERT in that state |
|---|---|---|---|
| **Working tags ON** | `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` absent or any non-disabling value (default) | `room_set_working_tags` available; `tag:<t>` accepted in `room_post`; `room_read(tag=)` filter available; roster rows carry `working_tags` | nothing inert |
| **Working tags OFF** | the variable set to `0` / `false` / `no` / `off` / `disabled` | every tag surface refuses `feature-disabled`; roster omits the `working_tags` key | `room_set_working_tags` writes nothing; `tag:` tokens are refused at `room_post`; the `room_read` `tag` param is refused; plain member-name and UUID addressing is untouched |
| **Auto-join ON** | `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` absent or any non-disabling value (default) | an Ari spawn best-effort joins the fleet's Ari Room; the result line carries at most one `auto-join:` line | nothing inert |
| **Auto-join OFF** | `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` set to `0` / `false` / `no` / `off` / `disabled` | the NARROW switch: no spawn-time seat grant and no turn-start seat re-assert; spawn behaves byte-identically to the pre-lane daemon — no room is resolved, materialized, joined, or stamped | only the implicit join and the re-assert — an explicit `join_room` on spawn is NEVER gated by this switch, and everything else room-shaped keeps working (the per-turn digest, the nudge, the verbs, the `@tag` lane) |
| **Room feature OFF** | `ENSEMBLE_ROOM_FEATURE_ENABLED` set to `0` / `false` / `no` / `off` / `disabled` | the WHOLE-FEATURE switch: everything room-shaped refuses with the typed `feature-disabled` token — the per-turn context block, both nudge arms, every agent-facing room verb; the delivery/wake lane wakes nobody; the auto-join + re-assert are implied off | the room TOOLS stay granted (no grant is narrowed — the refusal is in the verb's body); the durable row itself (a system producer's append still writes the log — the log is not a UI); the SSE lifecycle events; the operator's seat-inventory route, which keeps answering with the feature off |
| **Room ABSENT** | no marker row exists for the fleet's Ari Room | an Ari spawn materializes the room then joins it | reads and posts have nothing to address; no room exists to read |
| **Room ACTIVE** | the marker row exists (`system_kind='ari_room'`, owner = the system sentinel) | roster and log are live; **the default channel is SILENT** (read it with `room_read`; an `@tag` still reaches you); the room consumes no tree's active-room slots (the sentinel is its own budget group) and carries NO member cap | nothing inert |
| **Room CLOSED** | the owner ran `room_close` | **read-only**: the log still reads, every post is refused (closed-room refusal) | posting; closing is forward-only — the room can never reopen |
| **Room PURGED** | the P-close arm removed a room closed ≥ 14 days ago; the P-idle 72h arm is a separate purge path from the 14-day P-close arm | the row is gone; the old `room_id` answers `room-not-found` | everything — purged means nonexistent; only a *new* room can exist for the fleet afterwards |
| **Tag CARRIED** | a live instance's `working_tags` includes the tag | the roster row shows it (max 3 tags rendered, then `+N`) | — |
| **Tag DEAD** | the last live instance carrying it terminated (or cleared it) | the roster row shows no tags (or is gone if the member was reclaimed); `tag:<t>` now delivers to nobody | the tag as an address — its history still reads via `room_read(tag=)` |

**Closing is not an opt-out.** A closed room does not disable the feature: the machinery only ever selects an *active* marker row, so the next Ari spawn materializes a fresh room — a **new room row with a new `room_id` and an EMPTY log**. There is no reopen, and the old id is `room-not-found` forever.

## 3. EXACT enablement steps

**Zero setup is the intended arming path.** In the target state the room self-provisions on the first Ari spawn; no operator command creates it, and no config key names it.

**The three env keys (copy-verbatim):**

| Env var | Class | Default | OFF set (case- and whitespace-insensitive) | Scope of OFF |
|---|---|---|---|---|
| `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` | ENV-only switch | **ON** (absent = ON) | `0`, `false`, `no`, `off`, `disabled` | `room_set_working_tags`; `tag:` tokens in `room_post`; the `room_read` `tag` filter; the roster `working_tags` key |
| `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` | ENV-only switch | **ON** (absent = ON) | `0`, `false`, `no`, `off`, `disabled` | the implicit Ari Room seat grant at spawn and the turn-start seat re-assert (an explicit `join_room` is never gated) |
| `ENSEMBLE_ROOM_FEATURE_ENABLED` | ENV-only switch | **ON** (absent = ON) | `0`, `false`, `no`, `off`, `disabled` | EVERYTHING room-shaped: the per-turn context block, both nudge arms, every agent-facing room verb (`feature-disabled`), the delivery/wake, the auto-join + re-assert. NOT the durable row, the SSE lifecycle events, or the operator's seat-inventory route |

**Truth table (all three keys, identical semantics — fail-OPEN on anything unrecognised):**

| Value | Result |
|---|---|
| absent | **ON** |
| empty string (`ENSEMBLE_ROOM_WORKING_TAGS_ENABLED=`) | **ON** — emptiness is not a disable |
| `0` / `false` / `no` / `off` / `disabled` (any case, surrounding whitespace ignored) | **OFF** |
| any other string (e.g. `disabled-ish`, `enabled`, garbage) | **ON**, no warning |

**The two disable keys of the rebuild — the exact enumeration (design §2.10).** Two keys, two meanings; widening the narrow one to kill the whole feature was REJECTED (its name and its documented meaning are about auto-join, and widening it would silently change the behaviour of an operator who set it for the narrow purpose):

| Key | Read at | Disables | Does NOT disable | Restart needed? |
|---|---|---|---|---|
| `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` (EXISTING — narrow) | CALL TIME (`daemon/_env_flag.env_flag_enabled`) at the spawn-time auto-join and at the turn-start seat re-assert gate | the spawn-time membership grant; the turn-start seat re-assert | the room tool category; the per-turn digest; the nudge; the delivery/wake; the `@tag` lane; the explicit `join_room` spawn parameter; the `room_join` verb | NO for an in-process value; YES for an env-file edit |
| `ENSEMBLE_ROOM_FEATURE_ENABLED` (NEW — default ON) | CALL TIME, the same helper | EVERYTHING room-shaped: the context block, both nudge arms, every agent-facing room verb (typed `feature-disabled` — the tools STAY GRANTED; the fence is that grants must never be narrowed), the auto-join + re-assert (implied), and the delivery/wake (`route_post` reports `feature-disabled` and wakes nobody) | the row itself — a system producer's append still writes the durable row (the log is not a UI); the SSE lifecycle events; the operator's seat-inventory route | same |

**Restart requirement.** All three values are read from the daemon process environment by the resolvers AT CALL TIME — nothing is captured at boot. An **in-process** value (a test's injection, a value set on the running process) therefore applies on the very next call; an **env-FILE** edit needs a **daemon restart**, because the process environment is fixed at process start. There is no runtime, no-restart toggle for an env-file edit.

**Do NOT:**
- add these keys to `config.yaml` or expect a settings/DB tier to hold them — they are ENV-only, and a hand-added `config.yaml` entry is silently ignored;
- pre-create the room with `room_create` — the exact name `ari-room` is refused (`reserved-room-name`), and any other name is not the Ari Room;
- create a same-named user room expecting adoption — a user room named `ari-room` is **invisible** to the machinery, which materializes the system room beside it (see §4);
- use an empty value to disable a switch — empty means ON;
- treat `auto-join: skipped (...)` as a spawn failure — the join is best-effort and non-fatal (see §4);
- turn the room off by narrowing an agent's grants (a `tools.allow` edit) — the switches refuse inside the verb's body with a typed token, and the granted tool surface is never the lever.

## 4. The rules that bite

```mermaid
flowchart TD
    START["Author composes a room_post: optional tagged list (INTERRUPT) and optional addressed_to list (ROUTE); each entry = member short id, instance UUID, or tag:t"]

    subgraph L1["tagged lane - INTERRUPT semantics"]
        TE["Expand tag:t to every OTHER current carrier; author excluded"]
        TI["INTERRUPT each target: stops their current work"]
        TE --> TI
    end

    subgraph L2["addressed_to lane - ROUTE semantics"]
        AE["Same expansion: every OTHER current carrier; author excluded"]
        AR["ROUTE each target into their next digest; never interrupted"]
        AE --> AR
    end

    subgraph EC["tag expansion edge cases"]
        E1{"malformed tag?"}
        REF["post REFUSED: invalid-tag"]
        E2{"zero OTHER carriers, author carries it?"}
        SILENT["post succeeds, no warning, delivers to nobody"]
        E3{"zero carriers at all?"}
        WARN["post succeeds with a durable unknown-tag warning naming the FULL token: tag: plus the tag name"]
        DELIV["Deliver to the expanded carrier set"]
        E1 -->|yes| REF
        E1 -->|no| E2
        E2 -->|yes| SILENT
        E2 -->|no| E3
        E3 -->|yes| WARN
        E3 -->|no| DELIV
    end

    START -->|tagged entry| TE
    START -->|addressed_to entry| AE
    TE --> E1
    AE --> E1

    LIVE["LIVE channel = the current carrier set shown in the roster"]
    READ["room_read tag:t reads the thread HISTORY for that tag; never advances the read cursor"]
    READ -.->|does NOT read| LIVE
```

- **`tag:<t>` reaches every OTHER current carrier — the author is excluded.** The cohort is the positive rule; the author's exclusion is its flip side, and it holds in **both** lanes. A tag carried only by the author persists with **no warning and delivers to nobody** — that is a success, not a misconfiguration. A tag with **zero** carriers at all produces a durable warning whose `name` field is the FULL token (`tag:backend`), and the post still succeeds. A **malformed** tag (wrong charset, leading/trailing/double dash, over 32 chars) refuses the whole post with `invalid-tag`.
- **`@<short-id>` INTERRUPTS; `to:<short-id>` ROUTES.** `tagged` is the interrupt list — each target's current work stops, so use it only when the work genuinely needs them now. `addressed_to` is the route list — the message lands in their next digest and never interrupts. A `tag:<t>` inherits the lane of the list it was written in. When a member appears in both lists, the `tagged` (interrupt) lane wins and the message is delivered once, not twice.
- **Address by the roster's short id, or by the full instance id.** The short id is the roster member name (the shortest unique hex prefix of the instance id). A full id may be dashed (36 chars) or 32-hex. A hand-truncated prefix below the assigned short id does **not** resolve; there is no nickname and no slug to fall back on.
- **`room_read(tag=)` reads HISTORY, not the live channel.** It returns the messages whose stored tag identity contains that tag — the thread over time. The **live channel** is the set of instances currently carrying the tag, and that is a *roster* fact. Do not conclude from a populated tag history that anyone is listening now. Two more traps: the `tag` argument takes the **bare** tag name (`backend`), never the `tag:` token; and a tag-filtered read **never advances your read cursor** — only an unfiltered read acknowledges, so a reader who only ever reads tag-filtered can accumulate unread forever.
- **The roster is the channel map.** Each member row is a short id plus its current `working_tags`, rendered at most 3 tags then `+N`, with member-boundary truncation (the roster is length-capped). Tags are shown for **live** instances only: a terminal instance shows no tags — "a tag dies with its last live carrier".
- **Tag caps:** at most **8** tags per instance, each **1–32 chars**, lower-kebab (`^[a-z0-9]+(-[a-z0-9]+)*$`), stored deduped and sorted. `room_set_working_tags` is **REPLACE-set**: the call writes the whole set, and `tags=[]` clears it. Refusals: `invalid-tag`, `tag-too-long`, `too-many-tags`, `feature-disabled` (nothing written).
- **`room_id` on `room_set_working_tags` is an authorization witness, not a tag scope.** The tag set is stored once per instance and resolves in **every** room that instance belongs to. Membership in any one of its rooms is sufficient proof.
- **The name `ari-room` is reserved — exactly.** `room_create` refuses it with `reserved-room-name` before any DB touch. Case matters: `Ari-Room` is a different, legal user room. And a room created under *any other* name does not become the team room: an Ari instance never creates its own room for Ari-to-Ari work — the fleet's Ari Room is the one home.
- **A same-named user room is never adopted.** The Ari Room is identified by a **durable marker** (`chatrooms.system_kind = 'ari_room'`), never by its name. If a user room named `ari-room` already exists, the machinery creates the system room **beside** it and never reads the user room's content back. Corollary: renaming or dressing up a user room to look like the Ari Room achieves nothing.
- **A pre-existing foreign-owned marker is skipped, not adopted.** If a row carries the marker but is owned by a non-root (corrupt/legacy), the auto-join skips with `auto-join: skipped (foreign-owned-system-room)` and never creates a second claimant. The observable consequence: **no Ari Room is materialized for the fleet** — the skip is a WARNING, and there is no operator purge route to clear the bad row.
- **A tree at its active-room cap still has the Ari Room — and the default channel has NO member cap.** The room is system-owned and consumes **no** tree's active-room slots — the sentinel is its own budget group. The default channel is EXEMPT from the 16-member `ROOM_MAX_MEMBERS` cap (ari-room rebuild, D-ARR-5): every live Ari is entitled to a seat, so a 16-seat economy inherited from per-tree rooms can no longer refuse a legitimate seat because of seats that will never be used. Topic channels KEEP the cap and the eviction chain (reclaim the provably-dead seats → retry → evict the stalest ≥ 6 h `idle` seat → retry → refuse `member-cap`). The dead-seat reclaim still runs for the default channel (roster hygiene). A best-effort auto-join failure is still *silent from the spawn's point of view* — the spawn succeeds and the result line reads `auto-join: skipped (...)` (the exception class).
- **The seat census — `GET /api/rooms/ari-seat-inventory`.** The operator's census of the default channel, on the SAME `instances:read` scope every other room read route uses (no new auth model; `403 SCOPE_INSUFFICIENT` on a grant miss, `503 room_service_unavailable` when the room service is absent or the census faults — the family's closed error vocabulary, no new code). Shape: `{room, seats[], live_ari_without_seat[], counts{seats, active_seats, left_seats, live_ari, live_ari_without_seat}}`. Every membership row — active AND left — carries its `status` and its `liveness` (`live` / `sleeping` / `gone`), classified by the SAME pure classifier the delivery lane uses (`daemon/services/room_revive.classify_member`: running / waiting / idle / queued is `live`; a terminal seat whose last turn ended inside the 6 h revive window is `sleeping`, older or unknown is `gone`; `paused` is `sleeping`; a seat with no instance row is `gone`), so the inventory and the delivery can never disagree about a seat. `live_ari_without_seat` is the lost-seat defect made visible: every Ari whose liveness is NOT `gone` and that holds NO active membership row (a LEFT row is not a seat). `counts.seats == active_seats + left_seats` always. The route is an OPERATOR read: it is not gated on `ENSEMBLE_ROOM_FEATURE_ENABLED` and keeps answering with the feature OFF; nothing is truncated — the census is the point. A missing row is otherwise invisible from every seat except the one that lacks it. **The census obeys the same anchor-less global-list knob as the room list** (`ENSEMBLE_ALLOW_ANCHORLESS_GLOBAL_LIST`): the census is a nest-wide, cross-tree breadth, so knob-OFF ⇒ `404 instance_not_found` — the same refusal the room list answers.
- **Auto-join is best-effort, non-fatal, Ari-only — whichever surface created the Ari.** A failure never fails the spawn: the result line always begins `Successfully spawned instance: <id>` and carries at most one `auto-join:` line. Non-Ari spawns do **zero** room work (no resolve, no materialize, no join, no stamp) — the implicit join is gated on `agent_id == "ari"` alone.
- **Membership is reclaimed lazily, so a revived instance can honestly be `not-a-member`.** Every auto-join attempt first releases the room rows of members whose instance is terminal or missing (capacity is a lifetime cap of 16, owner included). That reclaim runs *before* the new join, not at termination. If an Ari is reclaimed and then revived, `room_post` answers `not-a-member` until the next auto-join puts it back — a truthful refusal, not a delivery bug.
- **`room_rejoin` restores your OWN existing (LEFT) seat only — it never grants membership.** The seat-recovery verb takes an optional `room_id` (omit it for the system Ari room, Ari agents only) and reactivates the caller's *own* membership row in a room it already belongs to. It cannot add a different instance and cannot cross a tree (`cross-tree`), and it cannot mint a membership: a caller with NO membership row in that room is refused `not-a-member` (a seat is GRANTED by `room_join` — the default-channel form — never by `room_rejoin`). Refusals: `room-not-found` (absent or purged), `room-closed` (a closed room is read-only), `cross-tree`, `member-cap` (in a topic channel at the 16-seat cap the turn-start re-assert reclaims dead seats and evicts the stalest long-idle seat (idle ≥ 6 h, never a fresh spawn or a running instance) to seat a live Ari; the verb itself refuses — retry later; the default channel is cap-exempt), `room-cap`, `not-a-member`, and `member-name-collision` (the room's per-room naming registry refused the name). Success answers `{room_id, member_name, state: "active", rejoined: <bool>}` — `rejoined` is `false` when the seat was already active.
- **`room_join` is the registration verb — and the default channel's GRANT path.** Omit `channel` (or pass the reserved name `ari-room`) ⇒ the caller is seated in the default channel through the three-state grant: an ACTIVE seat is a no-op, a LEFT seat is reactivated in place, NO row ⇒ one is inserted for the caller (audited with `granted: true` on the durable `room_join` event). Non-Ari callers get the typed `default-room-not-available` refusal (the agent id is read from the instance ROW, never from a claim). Pass a `channel` ⇒ resolve an active non-system room of that name in the caller's tree and join it (ordinary admission, cap included); not found ⇒ CREATE it (tree-scoped, `system_kind` NULL, the caller its owner-member) — the create is audited (`created_channel: true`) and the result says `created: true`. When the seat-lost context names the verb, it branches: LEFT seat → `room_rejoin`; NO row → `room_join`. Both lines say the channel is silent.
- **A system producer's tag reaches its target — the sweep is the proof.** The every-two-hours futurer sweep tags the most recent live Ari by CENSUS liveness (the instance rows, never roster membership). Its post goes through the delivery lane's system-producer seam: the target's seat is resolved — GRANTED when the live Ari holds none — the row is appended with the resolved member names and ROUTED, so the tagged live Ari is interrupted exactly as a hand-written `@name` post interrupts it (an injection into a running turn, the enqueue family for an idle / queued / waiting seat, the revive window for a sleeping one, the bounce notice to the parent of a gone one). Before the rebuild the service-level append only wrote the row — the tag reached nobody until the seat's next turn. What the seam does NOT deliver is the lane map's own rules, unchanged: a `paused` target, a target whose last turn ended outside the 6 h window, and the enqueue family is a delivery, not an interruption. The sweep's board note stays its home of record; the room post is best-effort and never raises.

## 5. Verification & probe

**Current state: documentation + prompt layer only.** The daemon-side surface (`room_set_working_tags`, the `tag:` grammar, the marker column, the auto-join helper) does not exist in the tree this guideline was written against — §9 records the evidence. The probes below are split accordingly, and **a skipped probe is an open risk, not a pass**.

**A. What this document's own lane must prove (phase 1 gates — runnable today):**

```bash
diff <(grep '^## ' docs/guidelines/TEMPLATE.md) <(grep '^## ' docs/guidelines/guideline-ari-room.md)
grep -n 'guideline-ari-room' docs/guidelines/README.md
grep -c '^| `guideline-' docs/guidelines/README.md
```

Expected: the heading diff is **empty** (all 10 sections, identical text and order); the README hit sits in the later-additions **prose paragraph**, not the seed table; the seed-table row count stays **3**. Lore-token neutrality of this file is owned by `tests/unit/test_persona_neutrality.py` (see B) — read it as a **delta**, because that guard scans the whole `docs/guidelines/` tree and other files' verdicts are not this lane's to own.

**B. Prompt-layer closure (phase 1 gates, from the phase plan):**

```bash
python3 -m pytest tests/unit/test_instance_ops_prompt_layer.py \
  tests/unit/test_ari_pm_terminology_pins.py \
  tests/unit/test_mission_watch_prompts.py \
  tests/unit/test_ari_agent.py \
  tests/test_chart_image_delivery_audit.py \
  tests/unit/test_persona_neutrality.py -q
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
wc -l agents/.prompt-artifacts.sha256
```

Expected: zero NEW reds against the base leg (the persona guard reds are judged as a DELTA, never as a standalone green); `--check` exits 0 with `PROMPT-BASELINE: OK`; the manifest is exactly **217** rows.

**C. The live probe (owed once the daemon side is enabled — UNVERIFIED today).** From a tree whose daemon was started with both switches ON, spawn one Ari instance and confirm, in order: (1) the spawn result line begins `Successfully spawned instance:`; (2) at most one `auto-join:` line follows it, with `outcome=joined` (or a named skip reason); (3) the fleet's room list now carries exactly one room whose marker is `ari_room`; (4) the instance's roster row shows its short id; (5) after `room_set_working_tags(tags=["<t>"])` the roster row shows the tag; (6) a second live instance posting `tag:<t>` reaches the first, and the first's self-post does not reach itself. A run that stops at (2) with a skip reason is **not** a green run.

**D. The seat inventory (operator probe — runnable once the rebuild's daemon side is enabled):**

```bash
curl -s -H "Accept: application/json" "$ENSEMBLE_URL/api/rooms/ari-seat-inventory" | python3 -m json.tool
```

Expected: `room` is the default channel's payload (`system_kind: "ari_room"`, the sentinel tree scope) or `null` when no default channel exists; every `seats[].liveness` is one of `live` / `sleeping` / `gone`; `counts.seats == counts.active_seats + counts.left_seats`; no `live_ari_without_seat[].instance_id` appears among the active seats; `counts.live_ari_without_seat == len(live_ari_without_seat)`. With `ENSEMBLE_ROOM_FEATURE_ENABLED=0` the route STILL answers `200` (it is an operator read, not a room verb). A `503 room_service_unavailable` means the room service is absent or the census faulted — read the daemon log for the type, never the response body.

## 6. Evidence discipline

- **Auto-join log line (INFO).** One line per attempt: `outcome=joined`, or `reason=` with one of `foreign-same-name-room-ignored`, `rematerialized`, `duplicate-marker`, plus the skip shape `auto-join: skipped (<ExceptionClassName|reason>)` in the tool result. Ids only — the user room's title and content are **never** read back into a log.
- **Room events.** Materialization and joins write the room's append-only log (join lines); the reclaim path is the first producer of `room_leave` events in the room. The room log itself is the record of what was said; there is no UPDATE path on messages, only append.
- **Audit row for the tag write.** `room_set_working_tags` writes its metadata change audit-coupled, in ONE transaction: an audit row with the action name plus the `instance_metadata.working_tags` write, and the act **fails closed** — if the instance row is absent, the write raises and both halves roll back, so there is **no audit row** either. A missing audit row therefore means the write never happened, not that auditing was skipped.
- **Refusal envelopes.** Typed tokens on the house envelope shape (`... REFUSED — reason=<token>: <message>`): `reserved-room-name`, `invalid-tag`, `tag-too-long`, `too-many-tags`, `feature-disabled`, and the pre-existing room tokens (`not-a-member`, `room-not-found`, the closed-room refusal), plus the seat-recovery tokens `cross-tree` / `member-cap` / `member-name-collision` (`room_rejoin`). An unknown tag is **not** a refusal — it is a durable **warning** inside a successful post envelope, carrying the full `tag:<t>` token.
- **Deliberately not recorded.** The exclude-the-author rule leaves no trace on a successful author-only post (by design — it is the normal cohort predicate); a tag-filtered read leaves no cursor mark; the marker is a WHERE clause and is never echoed in a room payload.
- **"Nothing happened" path.** No Ari Room after a spawn → check, in order: (a) was the spawned instance an Ari (auto-join is Ari-only)? (b) is `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` OFF (or the whole feature, `ENSEMBLE_ROOM_FEATURE_ENABLED`)? (c) does the result line carry `auto-join: skipped (<...>)` — a DB error, or a foreign-owned marker? (d) does the seat census (`GET /api/rooms/ari-seat-inventory`) list the instance under `live_ari_without_seat`? That entry IS the lost-seat state: the instance's next turn-start re-assert or its own `room_join` grants the seat.
- **The seat census is the record for seats.** `GET /api/rooms/ari-seat-inventory` carries every membership row with its liveness: a seat whose `liveness` is `gone` is a row the dead-seat reclaim retires; a `live_ari_without_seat` entry is the defect state this surface exists to expose. The census is read-only and content-free (ids, states, ages — no message text).
- **Lane evidence discipline.** Verdicts come from junitxml digests, not stdout; a re-pin comment carries the prior value it replaces.

## 7. Rollback

**Prompt-side (this lane) — cheap and complete.** Restore the two re-pinned seal rows and regenerate the prompt-artifact manifest. Phase 1 has **zero** schema side-effects: no migration, no table, no column.

**Switch-off (the intended operational rollback).** Set the env keys OFF (`ENSEMBLE_ROOM_FEATURE_ENABLED=0` is the whole-feature switch; the two narrower keys keep their own scopes) and restart the daemon. Non-Ari spawns are byte-identical to pre-lane; the tag surface refuses with `feature-disabled`; plain member-name and UUID addressing and every pre-existing room verb keep working (under the narrow switches). Nothing is deleted and nothing is migrated. The operator's seat census keeps answering with the feature off.

**The rebuild's rollback — `git revert`, nothing to unwind.** The ari-room rebuild carries NO migration delta: no table, column, index or constraint is added, altered or dropped — every change is a code-path predicate over columns that already exist. The additive grant path only ever inserts a membership row, and the seat-inventory surface is read-only.

**Release rollback — additive schema, fix-loss-only.** The daemon side ships ONE additive migration carrying **two nullable columns** (`room_messages.tags`, `chatrooms.system_kind`), with a **live DOWN on both** (the DOWN requires `sqlite >= 3.35.0`). An older binary coexists with the schema because both columns are nullable and nothing backfills. What survives a binary rollback: every message, every room, every stored tag value (the old binary simply ignores them). What is **lost**: tag addressing, tag-filtered reads, the roster tag line, and the marker identity — an old binary cannot find the Ari Room by marker, and after the DOWN the marker and all tag values are **discarded and unrecoverable**.

**Irreversible by design.** A purged room's log is gone — both purge arms (14-day P-close, 72h P-idle) are point-of-no-return and never restored. Closing is forward-only; there is no reopen path in any direction.

## 8. First real use

**Has not happened yet — the lane must not be relied upon until it does.** The daemon-side surface is built by the commission's phase 2; this guideline documents a surface that, at writing time, exists only as prompt text, a frozen contract, and this document. The first genuine exercise will be the first Ari instance spawned from a phase-2 tree: it should be auto-joined, post its first milestone to the fleet's Ari Room, sign its `working_tags`, and appear on the roster under its short id. That event — the spawn's `auto-join:` line plus the first milestone in the room — is the activation record, and it is owed to §5C before this file moves to `reviewed`.

What is expected to surprise: the Ari Room exists **once for the whole fleet** (a second tree joins the same room, and its roster shows the other trees' Aris), and it consumes **no** tree's 8 active-room slots — the sentinel is its own budget group.

## 9. Status

**Status: draft** (2026-12-03); written and verified against base `855d94cf75c7e21b8a8fac23e66e4d27f03ba09d` in the `ari-room-working-tags` worktree. **Target state — daemon-side enablement pending (phase 2, staged):** nothing in §2–§4 is a capability of this base; it is the frozen contract phase 2 must satisfy.

**Update 2026-12-27 — the ari-room rebuild (the default silent channel + defects A–E).** The rebuild's substrate (the default channel's identity, the cap exemption, the GRANT primitive, the nudge correction, the seat census) is merged at the lane's integration tip; the silence (context block + nudge scan), the `room_join` verb + the system-producer delivery seam, and the consumer/operator module (the sweep's wake + this file's seat-inventory route) are the lane's parallel modules, staged behind it. §1 (the default channel's silence, the registration model), §2–§3 (the two disable keys, the call-time read), §4 (the cap exemption, `room_join`, the census route, the sweep's wake), §5D and §7 (the rebuild's `git revert` rollback) describe that lane's contract; the release attribution is recorded here once the cut lands. Nothing in this update is a claim that the behaviour is live.

Gaps, stated honestly:
- The daemon-side surface does not exist at this base — a source sweep finds no `ARI_ROOM_NAME`, no `room_set_working_tags`, and no `ENSEMBLE_ROOM_WORKING_TAGS_ENABLED` under `daemon/`. The behaviour strings in §3–§4 are the **frozen contract's** text, not an executed resolver; they are `UNVERIFIED` against running code until phase 2 lands.
- The §5C live probe and the §8 first-use record are unrun — no execution evidence exists.
- The room-lifecycle arm (active/closed/purged, the 14-day close age, closed = read-only) is verified against the existing room repository and GC; the tag half is not.
- **Attribution deviation (declared):** the doctrine quotes are attributed to "the user's ruling"; the honorific used in the planning set is deliberately **not** reproduced, because it is a persona-lore token scanned by `tests/unit/test_persona_neutrality.py` over `docs/guidelines/`. The quoted sentences themselves are byte-identical to the Mandate block; only the attribution label is neutral.

## 10. Source-of-truth pointers

- Decision record + frozen tool-surface contract: `.agents/shared/planning/ari-room/decisions.md` (D-AR-1..D-AR-8, T-1..T-7).
- The rebuild (2026-12-27): `.agents/shared/planning/ari-room-rebuild/design.md` (§0.6 the measured sweep finding, §2.8 the system-producer seam, §2.9 the seat inventory, §2.10 the disable keys) and `decisions.md` (D-ARR-1..D-ARR-14, §5 guardrails, §7 the named mutants). Primary source files of the rebuild: `daemon/services/room_feature.py` (the two switches + the default-channel predicate), `daemon/repositories/room/repository.py` (`ari_seat_inventory`, the grant), `daemon/services/room_revive.py` (`classify_member` — the ONE liveness classifier), `daemon/services/room_delivery.py` (`deliver_system_tagged_post`, `route_post`), `daemon/tools/room.py` (`room_join`), `daemon/services/futurer_sweep/delivery.py` (the sweep's wake), `daemon/routers/rooms.py` (`GET /api/rooms/ari-seat-inventory`).
- Phase plan and gates (this file's content contract): `.agents/shared/planning/ari-room/phase1-plan.md` §T1.4, gates G1.1–G1.4; overview `.agents/shared/planning/ari-room/plan-overview.md` (the doctrine block, §1).
- Template shape: `docs/guidelines/TEMPLATE.md`. Nearest relative (Ari→user voice, not restated here): `docs/guidelines/guideline-notify-user-bounds.md`.
- Primary source files (existing room substrate): `daemon/repositories/room/repository.py` (closed = read-only; forward-only close), `daemon/services/room_gc.py` (`ROOM_GC_CLOSE_AGE_DAYS = 14`), `daemon/services/room_delivery.py` (the interrupt-vs-digest lane map), `daemon/services/joined_room_context.py` (the working-guidelines text and roster render), `daemon/tools/room.py` (the verb surface), `daemon/_env_flag.py` (the switch helper).
- Phase-2 landing points (do not exist at this base): the marker column migration `20261203_000000_add_room_tags_and_chatroom_system_kind.sql`, the room-domain constants beside `daemon/services/joined_room_context.py`, and the `room_set_working_tags` verb in `daemon/tools/room.py`.
- Runbook: none — no room/Ari-Room runbook exists in `docs/runbooks/`.
- Group-chat / room guideline: **NONE** existed before this file (verified 2026-12-03: `docs/guidelines/` held 9 files = 7 guideline docs + `README.md` + `TEMPLATE.md`, none of them room- or chat-related); this file is the first.
- Board: no ENSEMBLE-* item id is recorded in-repo for this commission — UNVERIFIED.
