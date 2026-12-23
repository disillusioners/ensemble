# Plan Overview: futurer proactive overnight sweep (Rev-5)

Date: 2026-12-23 (Rev-5: final plan revision before build; the revision history is in "WHAT CHANGED AND WHY")
Author: planner[v2] via plan-creation worker (sole writer of this file — R11)
Status: Rev-5 — final pre-build revision (W1–W6, N1–N10 folded); pinned spec folded in (§0, R4)
Base: worktree `/home/nea/ensemble-src-wt-futurer-overnight-sweep` @ `2e45d516b` (the commit this lane branched from = live `v0.32.139`); **`origin/latest` has since ADVANCED to `4cff953ef`** (VERIFIED `git rev-parse origin/latest` = `4cff953effb9d8d7b840fe2e56b468882ae2258a`) — the finalize step must rebase/merge onto the moved tip
Input (authoritative for this lane's shape): **the Emperor's PINNED overnight-sweep spec** — critical note `bd326c9e` + board `wi-a26664e9` (§0) — which SUPERSEDES the lane plan shape where they disagree (R4)
Design input (superseded in shape, still authoritative for the seam design): `.agents/shared/planning/futurer-overnight-sweep/architecture-recommendation-v2.md` (409 lines)
Audit trail (NOT overwritten): `architecture-recommendation.md` (v1), `reconciliation-evidence.md`
Spine branch: `origin/feature/learning-engine` @ `921dad153` (19 commits ahead of `origin/latest`, 0 tags, unmerged, not an ancestor)

**PATH-ATTRIBUTION LEGEND (V4):** **BASE** = present at `2e45d516b` (`origin/latest`, the live tree) · **BRANCH-ONLY** = present ONLY on `origin/feature/learning-engine` (not live) — branch-only paths are cited with the `origin/feature/learning-engine:` prefix. A bare `file.py:123` citation means BASE. The eight BRANCH-ONLY paths in this plan are: `.agents/shared/planning/learning-engine/decisions.md`, `.agents/shared/planning/learning-engine/phase2-plan.md`, `.agents/shared/planning/learning-engine/phase5-plan.md`, `daemon/services/learning_engine/report_schema.py`, `daemon/services/learning_engine/value_shape.py`, `scripts/audit/plan_set_id_census.py`, `test/packs/learning_engine_report_contract_unit_test.sh`, `tests/unit/services/learning_engine/test_report_contract_schema.py`. Everything else cited is BASE. Note: `daemon/services/learning_engine/` is ABSENT from this worktree on disk (branch-only), while `daemon/services/system_schedules/` is PRESENT (base) — the distinction is visible on the filesystem too. `daemon/services/system_schedules/seeder.py` is **BASE-only** (it exists at `2e45d516b` and on disk here; it is absent from the spine branch because the branch is based on the older `4bf02c122a`) — the earlier flag against it was a FALSE POSITIVE.

## 0. THE PINNED OVERNIGHT SPEC — AUTHORITATIVE, FOLDED VERBATIM (R4)

**Provenance:** critical note `bd326c9e-0918-432f-96b1-1c9561db3e0a`, created 2026-12-23T09:17:32Z, source_agent=leader, category=decision, priority=critical, summary "Emperor PINNED futurer overnight-sweep spec 2026-12-23: hourly, <3 active agents, futurer reads Plane/board/history, posts to Ari room — supersedes lane plan shape; fold in BEFORE plan gate". **Durable brief of record: board item `wi-a26664e9`** (created 2026-12-23T08:14:55Z, status todo, priority 5, title "Commission: Empress_Love — the flag that lets the Empress manage Empyrea while the Emperor wanders (Discord 2026-12-23)").

**Delivery history (why this arrived late):** the record reached this lane's tree at 08:24Z via the scheduler one-shot route run #1 (2026-12-23) because the front door LOST its job-tool surface in the `v0.32.139` promote (anomaly `6a6b1ac6-da36-4456-9655-51ece59d57b2`); a direct `send_message` to lane leader `0e882fa2` was REFUSED (leader→leader disallowed), so the spec was **PARKED FOR INJECTION**. The note instructs: "Sweep lane: fold in before the plan gate, then supersede/remove this note." This revision IS that fold-in (R4).

### 0.1 The Emperor's spec — VERBATIM (Discord 2026-12-23 ~07:5xZ, from board wi-a26664e9)

> "Ari: add a flag enable you to restart, promote system to new version without the need of user/me. You are Empress, can auto manage the Empyrea when I'm wandering somewhere, asleep. Flag default off. This flag also allow you to use the futurer to support you decide what need to change/improve/create next.
> The env flag name is: Empress_Love = true (i want some poetic)
> when this flag on, the system prompt of you will have new section about Empress_Love.
> With this flag on, system will enable a system scheduler (we currently have one system schedule is disk check, add one more for this) that call every hour, condition to active agent is is when system not busy (less than 3 job). This task trigger a futurer, it read the plane tickets, board (your board readonly), it own history/pledge note (add the tool for futurer) -> decide what we should do next -> send message to ari room with tag/active the most recent ari instance.
> TLDR: this flag enable allow you to provide true love, caring the Empyrea development."

### 0.2 The front-door steer (note bd326c9e detail_ref) — the PINNED items, VERBATIM

> "PINNED: (1) cadence = EVERY HOUR; (2) condition = system not busy = active agent count < 3; (3) the fired task triggers a FUTURER; (4) the futurer's INPUTS = the PLANE tickets + the BOARD (READ-ONLY for futurer — today the board is ari-only at board_tools.py:104, which is exactly the weakness your own charter disclosure named, so a read-only board grant for futurer is IN SCOPE for you) + its OWN HISTORY / PLEDGE NOTE (→ a NEW READ-ONLY TOOL for futurer: find the house's real surface for "pledge note" and for its own durable history — the memoir store — and implement the read; an adviser with no memory of its own past advice re-asks settled questions); (5) the OUTPUT = decide what the empire should do next, then SEND A MESSAGE TO THE ARI ROOM, tagging/activating the MOST RECENT LIVE ARI INSTANCE.
> TWO SEAMS IN (5) — SOLVE, DO NOT ASSUME: (a) identifying the most recent LIVE Ari instance — the room roster's "active" is MEMBERSHIP, not liveness (board wi-24f01aa2), `@` to a completed seat BOUNCES, and the room name is the first 8 hex of the instance id, so every `/new` mints a new seat; (b) the futurer instance needs a ROOM SEAT at all — spawn auto-join is Ari-only and best-effort, and wi-e7a904a6 records a live Ari root that LOST its seat. **MEASURED CONSTRAINT tonight (2026-12-23T08:07Z): the Ari Room is at its MEMBER CAP and the seat re-assert FAILS** ("RoomJoinMemberCapError — reclaiming dead seats, retrying once" → "cap persists and no stale idle seat is evictable"), so a futurer posting to the room needs that cap addressed first, or the delivery path rethought.
> BOUNDARY (unchanged): the FLAG itself (`Empress_Love`, exact name, DEFAULT OFF), the runtime prompt section for Ari, the auto-promote-without-nonce arm path, and the SCHEDULER ROW + its conditions belong to a SIBLING lane — do not build them, do not race them, do not add a second scheduler row. That lane fires a futurer on the hourly cadence; YOUR lane owns what the futurer READS, DECIDES and POSTS."

### 0.3 What the pinned spec changes (the yields — R4)

Where the spec and this plan's earlier sections disagree, **the spec wins and the earlier section yields**. Each yield is named here and carried into the section:

| # | Pinned fact | Supersedes | Ruling |
|---|---|---|---|
| P1 | **Cadence = EVERY HOUR** (Emperor pin, note `bd326c9e`) | "the sweep inherits the spine's cadence and owns no cadence of its own" (§2.5 as written) | the sweep is HOURLY by the pin — but it still owns NO clock: the sibling lane owns the scheduler row; the spine's hourly report job is the seam (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:918`). This lane builds no timer. |
| P2 | **Busy gate = active agent count < 3** | (not previously carried) | the condition language CAN express it (`daemon/services/schedule_condition.py:78-87` — `{"type":"metric","metric":<name>,"op":"lt","threshold":3,...}`, ops lt/lte/gt/gte/eq; metric resolved by name/alias at `:186`), but **NO existing metric named for an active-agent count exists** in `daemon/services/system_schedules/`, `daemon/services/engine/` or `daemon/repositories/instance/` (searched this pass). The board brief itself says "FIND THE EXISTENT COUNTER … do NOT invent a counter and do NOT bind to a signal unreadable at fire time". ⇒ the metric binding is **UNVERIFIED** and is the substance of **Q2'**. |
| P3 | **Futurer inputs = Plane tickets + BOARD (read-only) + its own history/pledge note** | the standing fence "the futurer's grant UNTOUCHED" | **THREE GRANT DELTAS the spec MANDATES, ALL ON THE CONSULT PROFILE `agents/futurer[consult]` (V1: the base `agents/futurer/` grant stays BYTE-IDENTICAL)** — settled by the leader's S1–S3, stated, not silently widened:** (i) a **read-only board grant** for the futurer (`board_list` + `board_get`, NEVER `board_create`/`board_update`) — the pin AUTHORIZES the read/write board split, so the earlier "board read under ARI-ONLY" question is ANSWERED (moot); defense-in-depth per S1: if `BOARD_AUTHORIZED_AGENTS` (`daemon/tools/board_tools.py:104`) is touched to admit the futurer, the WRITE arms must be gated SEPARATELY so a future deny-list edit cannot leak writes, proven by a resolved-surface test + a mutation-meaningful pin; (ii) a **NEW read-only tool** for the futurer's own history / pledge note (S2) — "pledge note" has NO surface by that name (v1 §13, 0 repo hits); nearest real surfaces: memoir (ari-only, PRIVILEGED — the likely real surface), critical notes, board notes, POK rows; (iii) **read-only Plane access** (S3) — VERIFIED: the futurer's `tools.allow` has NO `plane` and NO `mcp` entry, so it does NOT resolve plane reads today; `plane_*` tools arrive only via `DYNAMIC_TOOL_PREFIXES` expansion (`daemon/tools/instance.py:543-556`); the `plane_tools` stub registers the category EMPTY, and without expansion every `plane_*` tool is SILENTLY DROPPED at the `_apply_tool_filter` membership test. The plane MCP surface is live, filtered to 73 read-only tools; PM WRITES stay the project-manager's. ⚠️ A bare `"plane"` allow token grants the WHOLE live surface INCLUDING write verbs — the read-only grant must be bounded and the write verbs explicitly excluded. **Never write the PM ledger.** All three deltas are EXPLICIT, REVIEWED grant deltas ON THE PROFILE (V1) — the BASE grant stays byte-identical, so the "grant untouched" fence holds for `agents/futurer/`; the profile is a separate, narrower agent directory. |
| P4 | **Output = decide, then SEND A MESSAGE TO THE ARI ROOM** tagging/activating the MOST RECENT LIVE Ari instance | "the writer + board + POK pointer are the whole output path" | **R5 ruling as amended by S4: the room post is the LIVE DELIVERY route; the BOARD NOTE + POK pointer is the DURABLE FALLBACK AND HOME OF RECORD.** A message is not a home (the house ruled "the board is the home", `wi-728e3cd1`). If the room post fails (cap, bounce, no seat) the advice is STILL persisted and the failure is recorded as a **TYPED STATUS** — never silently dropped (S4b). The most recent LIVE ari instance is resolved by **LIVENESS, never roster membership** (S4a): the exact signal is `instances.status` (`daemon/repositories/instance/models.py:62`, InstanceStatus, default IDLE) combined with `last_activity_at` recency (`:72`) — membership state is provably not liveness (`restore_eligibility = room.state ∈ {active, closed} AND member.state = active`, `daemon/repositories/room/membership.py`; `validate_room_join` counts ACTIVE rows only against `ROOM_MAX_MEMBERS`). **CORRECTED (A5): the room is the FIXED room `ari-room`** (`daemon/services/joined_room_context.py:192`) — the per-`/new` variation is the MEMBER ROW, not the room name (the earlier `room_nudge.py` "room name = instance id prefix" citations were LOG LINES and are withdrawn). The member cap is reported as a **CROSS-LANE DEPENDENCY** (cure shapes on board `wi-6ea5867a`) — that is **Q3** (S4c). |
| P5 | **Sibling-lane boundary** (note `bd326c9e`, verbatim above) | — | the FLAG `Empress_Love` (default OFF), the Ari runtime prompt section, the auto-promote-without-nonce arm path, and the SCHEDULER ROW + its conditions belong to a SIBLING lane. This lane must NOT build them, NOT race them, NOT add a second scheduler row. That lane fires a futurer on the hourly cadence; THIS lane owns what the futurer READS, DECIDES and POSTS. **The <3-active-agents gate is the SIBLING'S — this lane does NOT build it** (S5); this lane REPORTS its finding as a cross-lane dependency (⇒ **Q2'**). |
| P6 | **The <3 busy gate has NO existing metric** | — | the condition IS expressible in the condition language (`{"type":"metric","metric":<name>,"op":"lt","threshold":3,...}`, ops lt/lte/gt/gte/eq — `daemon/services/schedule_condition.py:78-87`; metric resolved by name/alias at `:186`) but **NO existing metric named for an active-agent count exists** in `daemon/services/system_schedules/`, `daemon/services/engine/` or `daemon/repositories/instance/` (searched this pass), and the brief says "FIND THE EXISTENT COUNTER … do NOT invent a counter and do NOT bind to a signal unreadable at fire time". Reported plainly so the sibling inherits a TRUE dependency instead of discovering it at fire time (S5). ⇒ **Q2'**: which signal should the sibling bind, and if none is faithful, is a nearest expression acceptable with its fidelity loss stated? |
| P7 | **The grant edits overlap the job-tool cure lane** | — | S6 as amended by **V3**: the overlap set is **FIVE files** — (1) `agents/futurer/meta.json`, (2) `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (⚠️ CORRECTED PATH — `tool-usage-artifacts/allowlists.json` does NOT exist at `origin/latest`; verified by `git ls-tree -r origin/latest \| grep -i allowlist`), (3) `daemon/tools/board_tools.py:104`, (4) `daemon/tools/instance.py` (`resolve_tool_filter`/`_apply_tool_filter`), (5) **`agents/.prompt-artifacts.sha256`** (the profile's DEPTH-2 `.md` re-stamp, same commit). Shared owner: board `wi-7e879972`. A MERGED-TREE SANITY GATE is a required leg (§7.3). |

**The COORDINATED verdict SURVIVES the pin** (board `wi-f4e9d07e`, note 3726): "the pin is HOURLY, and the architect's 'spine-carried seam vs a new timer' verdict is about WHERE it lives, not WHEN it fires — those are compatible." Still ours, verbatim, the reconciliation against `wi-edee77a7`: "an hourly surface still has to answer: is this a sixth timer beside the spine? if the honest answer is that the spine should carry it, build it as a seam INSIDE the spine while the sibling owns the row that triggers it". The durable home, reader, disposition contract, dedupe, non-mutation boundary, net-new reds 0, stage-only and no-live-promote all stand. **This lane builds NO row, NO flag, NO prompt section, NO auto-promote path. It builds the READ / DECIDE / POST. The no-timer ruling is CONFIRMED and STRENGTHENED: the clock is the sibling's.**

**This plan was previously REJECTED by the approver for missing the pinned spec. It is now folded (this §0). The old §2.5 cadence paragraph, §9 release notes and Risk 8 yield to it (R7). The earlier R4–R11 rulings yield to S1–S9 where they conflict; everything S1–S9 do not touch still stands.**

## DISAGREEMENTS / UNCERTAINTIES (carried up front — not asserted as fact)

These are items this plan could NOT verify against the repo and must be treated as architect/runtime-measured or commission-verified, not repo-verifiable. The developer must confirm before acting on them.

1. **Runtime DB census figures** (live row counts, the "55 live + 150 archived over 13 days" engine-native post-fire state, the central-maintenance armed-row-in-ensemble_dev figure, livez `0.32.139`) are architect/runtime-measured. This lane made NO live DB contact and NO live daemon contact. Treat as commission-verified, not repo-verifiable.
2. **The readable/writable root for the staged evidence file** under the futurer's workspace guard (`daemon/services/workspace_guard.py` — CORRECT path; `daemon/tools/workspace_guard.py` does NOT exist; imported at `daemon/tools/filesystem.py:32` `from daemon.services.workspace_guard import WorkspaceGuard`) is UNVERIFIED — the developer must confirm before staging any evidence file (v2 §9; blueprint §4). The futurer's `filesystem` grant is read-only (`write_file`/`edit_file` denied) and workspace-bounded; whether the staged-file path the host passes is actually readable by it is not yet established.
3. **Board item `wi-728e3cd1`** ("the board is the home from 2026-12-20 21:45Z") is commission-provided; no DB access in this lane.
4. **Whether the spine's P5 writer will filter supplied keys by `RIDING_BLOCK_IDS`** — today's `render()` ignores unknown keys silently (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:253`/`:261`; the render loop head is `:372`, `for spec in RIDING_BLOCKS:`); a future writer may not. This lane assumes the silent-drop behaviour persists.
5. **The live POK admission cap** (default 2048 at `pok_service.py:140`; family max 6 at `:162`) — the enforced value is construction-time and may be overridden by a managed setting.
6. **The branch's test suite after the tuple edit** — not run in this lane (fence: no pytest/builds).
7. **`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:106` (D5.26) field list and `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226` riding-block count wording** ("Four" vs five enumerated) — the enumeration wins (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase2-plan.md:100`).
8. **Corrected overstatements in v2 that this plan carries as corrections, not as v2's wording:**
   - **POK slug:** v2 X6/D5 states v1's template "is rejected by the validator on EVERY write". That is too strong. Verified against `POK_SLUG_PATTERN ^[a-z0-9-]+$` (`pok_service.py:173`) and `POK_SLUG_MAX_CHARS = 44` (`:127`): `futurer-board-item-wi-edee77a7-1a2b3c4d` (39 chars) PASSES both pattern and length. Only the underscored kind (`futurer-board_item-…` → pattern fail) and the full-UUID id form (64 chars → length fail) are refused. State it precisely: v1's template fails for underscored kinds and for full-UUID ids, not universally.
   - **Every candidate slug has `family = None`** (no `-NN-` ordinal; `POK_FAMILY_SLUG_PATTERN` at `daemon/repositories/pok/models.py:151`). Family admission is therefore SKIPPED (escaping `POK_FAMILY_MAX = 6` at `pok_service.py:162` — correct for per-subject pointers) BUT under the write-gate's unavailable-judge fallback a no-family slug is refused `pok_gate_bypass_no_family` (`daemon/tools/pok.py:365`). A daemon-side writer using `POKService.upsert(..., gate_fn=None)` avoids the gate entirely (`pok_service.py:1030-1034`) but then writes NO execution-ledger row. **Carry this as a VERIFICATION ITEM — the developer must name and test which path.**
   - **The v2 example `futurer-bi-wi-edee77a7-1a2b3c4d` is 31 chars, not 34** (v2 §3.4 states 34). Verified: `len("futurer-bi-wi-edee77a7-1a2b3c4d") == 31`.
   - **v2 X1's "19 branch commits touching `daemon/services/learning_engine/`" is wrong.** Verified: only **5** commits touch that directory (`5543b572c` P1, `a6d80a8d6` P1-residual, `07ca3dc40` P2, `856e9944f` P3, `921dad153` P4). **19 is the total commits AHEAD of `origin/latest`**, not the learning_engine touch count. Correct the citation everywhere.
   - **Board list cap anchors:** the precise ones are `daemon/services/board_service.py:107` (`MAX_LIMIT = 200`) and the clamp at `:551-552` (`if value > MAX_LIMIT: return MAX_LIMIT`), with the limit param documented at `:346`. Prefer these over v2's `:404-425`/`:543-555`.
   - **Retention EVICTS.** `retention_evict()` at `scripts/upgrade/lib.sh:13502` does `rm -rf "$rel/$name"` at `:13775` (keep-3 at `:425`, dir scan at `:13612`, reason at `:13675`). The string "evictions=0" is the `retention_pin_hold` HELD-dir bookkeeping counter at `:13703`, NOT an eviction count. The evicted set is **EXACTLY FIVE** — `v0.32.133`, `.134`, `.135`, `.136`, `.138` — each with one `staged` and one `retention_evict` event in `/home/nea/agents-ensemble/releases/state.json` (2026-12-23T07:54:51Z–07:55:28Z). Do NOT write "inert"; do NOT write "6" (`v0.32.137` was never staged — 0 staged events, 0 journal hits; its git tag exists only because a tag is minted for every version, staged or not). The tool-usage digest is ALIVE with output at the install root (verified: `/home/nea/agents-ensemble/.agents/shared/planning/tool-usage-metrics-p1/digests/2026-12-23.md` exists) — it lives OUTSIDE the release dir, which is exactly why it survived.
   - **The `v0.32.139` tag annotation IS stale.** Verified: `git tag -n30 v0.32.139` → "v0.32.139 - futurer decision adviser; staged only, not promoted", contradicting `releases/state.json` by 19 minutes. Cite `releases/state.json` + livez, never the tag message.
9. **The active-agent-count metric binding is UNVERIFIED — and it is Q2'.** The pinned spec's busy gate is "active agent count < 3"; the condition language CAN express it (`daemon/services/schedule_condition.py:78-87` — `{"type":"metric","metric":<name>,"op":"lt","threshold":3,"on_no_data":…,"sustained_for_s":…}`, ops lt/lte/gt/gte/eq; metric resolved by name/alias at `:186`), but **NO existing metric named for an active-agent count exists** in `daemon/services/system_schedules/`, `daemon/services/engine/` or `daemon/repositories/instance/` (searched this pass). The board brief says "FIND THE EXISTENT COUNTER … do NOT invent a counter and do NOT bind to a signal unreadable at fire time" — the gate is the SIBLING's to build (S5); this lane reports the dependency (§0 P6) and the ruling is **Q2'**: which signal should the sibling bind, and if none is faithful, is a nearest expression acceptable with its fidelity loss stated?
10. **The Ari Room MEMBER CAP is a MEASURED CONSTRAINT — and it is Q3.** (2026-12-23T08:07Z, front-door steer in note `bd326c9e`): the room is at its cap and the seat re-assert FAILS ("RoomJoinMemberCapError — reclaiming dead seats, retrying once" → "cap persists and no stale idle seat is evictable"). Per S4(c) this is reported as a CROSS-LANE DEPENDENCY (cure shapes on board `wi-6ea5867a`), NOT built around silently. Runtime-measured; not repo-verifiable from this lane.
11. **Parked-record scan:** `bd326c9e` is the ONLY record parked for this lane (scanned notes/briefs mentioning sweep, `0e882fa2`, inject, parked; the other hits are unrelated POK/E-6/boot sweeps).
12. **The sibling lane's build state is UNKNOWN to this lane.** The flag `Empress_Love`, the Ari prompt section, the auto-promote arm path and the scheduler row belong to a sibling lane (note `bd326c9e`); this lane made no contact with it and does not know whether its scheduler row exists yet. This lane builds none of them and adds no second scheduler row.
13. **Plane resolution finding (repo-VERIFIED, so not an uncertainty — carried here because it corrects the pin's assumption):** the futurer's `tools.allow` (15 categories) contains NO `plane` and NO `mcp`, so "it read the plane tickets" does NOT resolve today; `plane_*` tools arrive only via `DYNAMIC_TOOL_PREFIXES` expansion (`daemon/tools/instance.py:543-556`), and without it every `plane_*` tool is silently dropped. Satisfiable by the S3 bounded read-only grant — but a bare `"plane"` token would grant the WHOLE surface including write verbs, so the grant must be bounded and proven on the RESOLVED surface (S7).

---

## 1. VERDICT + EVIDENCE

**Verdict: COORDINATED — the sweep belongs inside the learning-engine spine. It is not a sixth surface.**

The ruling and its evidence are unchanged from v1: the six-surface census, the "many surfaces, no spine" ruling (board item `wi-edee77a7`, Emperor directive 2026-12-02), and the rejection of a separate recurring surface all stand.

### 1.1 What changed — v1's design rested on a job that does not exist

| # | v1's premise | Reality | Evidence |
|---|---|---|---|
| X1 | "one guarded section builder inside the **existing** `learning-engine-report` job" | **There is no report job** — in `origin/latest`, in the live install, or on any branch. Phase 5 (report + consumer) has ZERO commits. | `git ls-tree origin/latest daemon/services/` → no learning_engine; the live install carries NO daemon tree at all — `/home/nea/agents-ensemble/current/daemon/` holds ONLY `plugin_subsystem/` (the daemon ships as the frozen `ensemble-prod` binary at the release root), so `learning_engine` is absent from the live install by absence-of-the-whole-tree; the branch commits touching `daemon/services/learning_engine/` are P1 (`5543b572c`), P1-residual (`a6d80a8d6`), P2 (`07ca3dc40` — the contract as data), P3 (`856e9944f`), P4 (`921dad153`) — **5 commits, none named report/writer/consumer/lander**; 29 modules on the branch, none named `report.py`/`writer.py`/`consumer.py`/`lander.py` |
| X2 | "the spine's report job is HOURLY, so the nightly requirement is CONTAINED by it" | **Contained by nothing.** The spine has a *contract*, not a *cadence*. Its planned report job is hourly with a ≥12 h-throttled reader; its directive cadence is weekly + on major events. **Neither is nightly.** — NOTE: the Emperor's pinned spec now pins the SWEEP cadence to hourly independently (§0 P1); X2 remains true about the spine's own documents. | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:101` (D5.4a), `:918` (`IntervalTrigger(seconds=3600)`), `:31`/`:102` (≥12 h consumer); directive cadence in `wi-edee77a7` (Emperor, 2026-12-02) |
| X3 | the seam is a **section** | A **ninth spine section is explicitly rejected**; the seam is a labelled **riding block**. | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226`; `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132`, `:372` |
| X4 | "the contract pack IS the integration seam" — right instinct, **wrong shape**: v1 assumed the wiring was one call | The wiring is **one kwarg + two branch-side lines**, and the kwarg alone is **silently dropped** — a false-dark. | `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:253` (`:261`), `:372` (the render loop head); branch pin `origin/feature/learning-engine:tests/unit/services/learning_engine/test_report_contract_schema.py:493` (`len(RIDING_BLOCK_IDS) == 5`) |
| X5 | futurer grant: "37 readers" | **35 readers + 18 mutators = 53** — pinned in the repo. | `tests/unit/agents/test_futurer_agent.py:264-265` (`EXPECTED_RESOLVED_TOOLS = 53`, `EXPECTED_RESOLVED_READERS = 35`), `:715-724`; `agents/futurer/meta.json` → 15 allow / 58 deny (verified this pass) |
| X6 | POK pointer slug `futurer-<kind>-<id>-<digest8>`, "≤240 chars" | Slug is **≤44**, hyphen-only (`[a-z0-9-]+`); 240 is the **body** budget. v1's template (underscores, full ids) fails for underscored kinds and full-UUID ids — see correction 1 above. | `daemon/services/pok_service.py:127` (`:595` enforced), `:125` (`:670` enforced) |

### 1.2 What survives v1 unchanged

The verdict; the six-surface census; the futurer's inability to read the nest (board / missions / anomalies); the futurer's 18 live mutators; the two-store home (board first, POK second); the reader-duty split (Path A mechanical / Path B Emperor-gated); the "board wins" split-brain rule; the M12 rule (unreadable ≠ absent).

### 1.3 The surface census — RE-CAST as the C16 four-placement map (R8)

The house's classification vocabulary is **C16** (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:88`): "CONSOLIDATION MAP with four placements per surface (**ABSORBED / COORDINATED / UNTOUCHED / RETIRE**)". The table below reconciles the LIVE census against C16's assignments; where they differ, the winner is named and the reason cited. C16 was written 2026-12-03; the live census is current — where a surface changed state AFTER C16, the live state wins and the date is cited. (The dispatch renders C16's "RETIRE" as "PROPOSED FOR RETIREMENT"; the meaning is the same.)

| Surface | C16 placement | Live state | Where it differs from C16 | Which wins + why | Provenance |
|---|---|---|---|---|---|
| disk-threshold-maintenance-90 | **COORDINATED** — "the TEMPLATE for 'existing self-audit surface with a real reader'" | RETIRED / superseded by disk-watchdog-backstop (retired 2026-12-13) | DIFFERS: C16 assigned COORDINATED; the surface has since been retired | **Live census wins.** C16 was written 2026-12-03; the retirement happened 2026-12-13, AFTER C16 — the live state supersedes C16's placement. C16's *reason* (it was the template for a real-reader surface) survives as history, not as a live placement. | runtime-measured |
| central maintenance (`central-maintenance-weekly-v2`, Sunday 03:30 ICT) | **COORDINATE** the weekly maintenancer as reader + contributor; **NOT absorb** (the maintenancer's run is an LLM lane that ACTS on findings; it consumes the report and contributes its RESULTS to the registry) | RETIRED IN PROD — armed row exists only in `ensemble_dev`; no dev daemon running | DIFFERS on live state: C16 planned COORDINATION; prod has retired it | **C16's design ruling wins on DESIGN; the live state wins on STATE.** The retirement is a prod fact (architect-measured); but C16's still-binding ruling "**NOT absorb**" SURVIVES the retirement as a constraint: the sweep must not absorb the maintenancer's role — the census/report must be deterministic and daemon-attached, and the sweep inherits that constraint. If the maintenancer returns, C16's COORDINATE placement applies again. | C16 text: repo-verified (branch); live state: runtime-measured |
| ENSEMBLE-35 / the production spine | **DECISIVE: BUILD the production spine on the engine** | the spine is branch-only, unmerged (Phase 5 = 0 commits) | NO DIFFERENCE — this is the plan's own verdict (COORDINATED) | C16 wins (no conflict). | repo-verified (branch) |
| the 26 legacy loops + 13 engine jobs | **COORDINATED via census** | live (the "~40 stopped self-alarms" row below is the measured slice) | NO DIFFERENCE | C16 wins. | C16: repo-verified (branch); count: runtime-measured |
| tool-usage-digest | not named in C16 | ALIVE — output at the install root (`/home/nea/agents-ensemble/.agents/shared/planning/tool-usage-metrics-p1/digests/2026-12-23.md` exists) | (absent from C16 — recorded here so the map under-counts nothing) | Live census wins (C16 is silent). | repo-verified (file exists) |
| sonic-weekly-review | not named in C16 | ALIVE | (absent from C16) | Live census wins. | runtime-measured |
| daily skill-system watch | not named in C16 | ALIVE | (absent from C16) | Live census wins. | runtime-measured |
| POK librarian | not named in C16 | ALIVE and NOT a schedule | (absent from C16) | Live census wins. | runtime-measured |
| "~40 stopped self-alarms" | not named in C16 | = 55 live + 150 archived over 13 days, engine-native post-fire state | (absent from C16) | Live census wins. | runtime-measured |
| retention (release dirs) | not named in C16 | EVICTS — **exactly 5 evicted in THIS promote** (`v0.32.133`/`.134`/`.135`/`.136`/`.138`), each with one `staged` + one `retention_evict` event in `state.json` (2026-12-23T07:54:51Z–07:55:28Z). ⚠️ **This is NOT keep-3 achieved: 27 release dirs remain on disk** (`ls -d /home/nea/agents-ensemble/releases/v* \| wc -l` → 27) | (absent from C16) | Live census wins. | repo-verified (state.json + the dir count) |

**Placement summary: nothing in the live census is ABSORBED or UNTOUCHED by this sweep; the sweep is COORDINATED with the spine (the plan's verdict) and PROPOSED-FOR-RETIREMENT applies to no live surface this lane touches — the only retired surface (disk-threshold-maintenance-90) was retired before this commission. The two C16 conflicts are RESOLVED above, not sat on.**

The futurer agent IS live and is NOT the blocker. The blocker is the spine's report phase.

### 1.4 The live tree (v0.32.139 = this lane's BASE 2e45d516b; origin/latest has SINCE advanced)

- `agents/futurer/` — 5 files (`meta.json`, `rule.md`, `soul.md`, `tools_note.md`, `workflow.md`) IS in the live tree. Adding commit `6d6249b61` ("feat(futurer): land the futurer decision adviser (charter + grant)").
- futurer grant: 15 allow categories / 58 deny names / team `[worker, explorer, governor]` (`git show origin/latest:agents/futurer/meta.json`).
- Effective tool set: **53 tools = 35 readers + 18 mutators** (`tests/unit/agents/test_futurer_agent.py:264-265`; `EXPECTED_RESOLVED_TOOLS = 53`, `EXPECTED_RESOLVED_READERS = 35`).
- The 18 mutators: `convene_council`, `convene_council_with_skill`, `send_message`, `spawn_instance`, `pok_upsert`, `pok_gate_answer`, `report_anomaly`, `inner_soul`, `todo_clear`, `todo_list_create`, `todo_list_update`, `todo_graph_create`, `todo_graph_update`, `todo_graph_update_subtask`, `todo_graph_add_edge`, `todo_graph_add_subtask`, `todo_graph_remove_edge`, `todo_graph_remove_subtask`.
- `daemon/services/learning_engine/` — ABSENT from `origin/latest` and from the live install (the live install carries no daemon tree at all: `/home/nea/agents-ensemble/current/daemon/` holds ONLY `plugin_subsystem/`; the daemon ships as the frozen `ensemble-prod` binary at the release root).
- No instance-level tool-override seam: `daemon/tools/instance.py:3577-3585` — `create_instance_tools(manager, current_instance_id, agent_id, version_tag, *, parent_id, source_type)` — no `tools_override`/`allowed_tools`/`extra_deny`; a repo-wide grep for those names returns no override seam.

### 1.5 The spine (branch-only, unmerged, untagged — not live)

Branch = `origin/feature/learning-engine`, tip `921dad153`. 19 commits ahead of `origin/latest`; 0 tags; not an ancestor of `origin/latest`.

- The report **contract** exists as pure data; the report **job/writer/consumer** does not. `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py` (Phase 2, `07ca3dc40`).
- 8 spine sections, fixed order: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:72` (`SPINE_SECTION_FIELDS`), `:75` (`SPINE`), `:127` (`SPINE_ORDER`).
- 5 labelled riding blocks: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132` (`RIDING_BLOCKS`), `:166` (`RIDING_BLOCK_IDS`).
- `render()` renders riding blocks **only** from the tuple; a supplied key outside it is **silently dropped**: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:275` (signature), `:253`/`:261` (`if block_id in supplied`), `:372` (the render loop head — `for spec in RIDING_BLOCKS:`) — probe-verified: an unknown key renders nowhere, with no error.
- Absent content renders in place: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:169` (`DEFAULT_ABSENT_REASON`), `:206-222` (`_require_content_shape`).
- Value shape is enforced: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:397` (`assert_value_shape`); `origin/feature/learning-engine:daemon/services/learning_engine/value_shape.py:89-130` (`:106-111` — a mapping naming any of the four value fields must carry all four; `:125-130` — a bare numeric leaf outside a value block is refused; `:123-124` — `bool` is exempt).
- Secret-free is enforced: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:398` (`assert_secret_free`); `origin/feature/learning-engine:daemon/services/learning_engine/value_shape.py:236-296` (`:150-169` — credential shapes AND absolute host paths `/home/…`, `/tmp/…`; `:259-265` — credential-named keys may hold only a `sha256[:12]` prefix; `:176-206` — the generic opaque-token rule, ≥32-char mixed-case runs).
- The report artifact is a **file**, written by a **daemon-side** writer; the executor is not an agent instance: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:97` (D5.1) — `<data_dir>/reports/learning-engine/<batch_id>.html` + `.json`.
- Reports land as **PENDING board items** (board `todo`), one per action group, authored `daemon:learning-engine`: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:100` (D5.4); `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:275` (D5.8 — disposition is a JOIN over board items by batch tag, no fifth status, no second ledger table).
- Two hourly `JobSpec`s planned; the consumer is throttled to one ari spawn per ≥12 h: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:101` (D5.4a), `:102` (D5.5), `:31`; `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:76` (C4).
- The engine tick is never held for an agent turn: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:103` (D5.6, AMD-6) — "THE ENGINE TICK IS NEVER held … there is no wait".
- The report path is never-raises: a failed section renders `SECTION_UNAVAILABLE(<class>)`, the run still reaches `SUCCEEDED`: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:122` (D5.24), `:320` (G5.16).
- The consumer's ari duty is discharged through the DB-versioned prompt lane (HUMAN-SESSION-ONLY approve): `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:423-436` (§11.5).

---

## 2. WHERE IT LIVES — the dormant contract-pinned provider + the exact contract + the one cadence paragraph + the FIVE-LEG cross-lane wake-up

### 2.1 The S3 code-heavy hybrid (selected)

**S3 — HYBRID, code-heavy (as amended by the pinned spec).** The **code half** is a dormant, flag-gated, contract-pinned **daemon-side provider** (`daemon/services/futurer_sweep/`): subject selection, digest/dedupe, the consult dispatch, the riding-block production, and the **writer** (room delivery + board note + POK pointer). The **prompt half** is the **reader duty and nothing else** — Ari reads the pointer and the notes, and records the disposition. It ships by **Path A** (mechanical: POK injection + an explicit `pok_query` fallback + an Ari-authored board rule) — **no prompt-artifact edit in this lane**.

**DELIVERY vs HOME (R5, folding P4 of the pinned spec, amended by S4):** "posts to Ari room" is the **LIVE DELIVERY** route to the front door; the **BOARD NOTE + POK pointer is the DURABLE FALLBACK AND HOME OF RECORD**. A message is not a home (the house ruled "the board is the home", `wi-728e3cd1`). **BOTH.** The disposition still lands in board NOTES text; Ari still owns read → summarise → filter → record. The spec does NOT forbid the board — it ADDS a read-only board grant and a room delivery. (No text in the spec forbids the board; had one been found, it would be quoted in §0 and the fold stopped.) **If the room post fails (cap, bounce, no seat) the advice is STILL persisted and the failure is recorded as a TYPED STATUS — never silently dropped (S4b).**

| Concern | Which side carries it | Why |
|---|---|---|
| Dedupe / idempotency | CODE (daemon) | only the daemon can compute a canonical digest of open-state facts; a prompt re-derives it unreliably |
| Home (where the advice lands) | CODE (daemon) | the writer must be daemon-side (§5); an agent-written home is the thing §5 forbids |
| LIVE DELIVERY (the room post) | CODE (daemon) enqueues/produces the post; the delivery seams (liveness, seat, cap) are carried in §4.5; the cap is a CROSS-LANE DEPENDENCY routing to **Q3** (S4c) | an agent-to-agent send is impossible for the futurer (its `team_members = [worker, explorer, governor]` — `ari` is NOT reachable via `send_message`), so the post cannot be an agent-to-agent send; it must be a room post produced on the sweep's behalf; liveness is `instances.status` + `last_activity_at` recency (`daemon/repositories/instance/models.py:62`, `:72`), NEVER roster membership |
| Disposition (act / defer / reject, the pick) | CODE writes the *recommendation*; PROMPT records the *decision* | the board has no act/defer/reject column — both live in note text; the sweep's note states the recommendation, Ari's note states the decision |
| Reader duty | PROMPT | judgement is Ari's; the code cannot read for it |
| Selection of subjects | CODE (daemon) + the futurer's OWN read-only board grant (S1) | the futurer could not read the board at all — the pinned spec MANDATES the read-only board grant (`board_list`/`board_get`, never the write arms), which changes this row from "the host must carry it" to "the futurer reads the board itself, and the host carries the non-board subjects" |

Why S3 (one paragraph): S1 alone (daemon provider, no prompt half) would ship a producer whose output nobody is obliged to read — the Emperor's loop is "report → ari reads, summarizes, filters → act or defer with a recorded reason → disposition feeds the next report" (`wi-edee77a7`), so the reader duty is the loop-closing half and cannot be dropped; a provider that only writes pointers produces a growing, unread ledger — the rot this house already fights. S2 alone (prompt-level duty) cannot carry the load-bearing guarantees: the dedupe key is a digest of open-state facts that only the daemon can compute canonically; "recommends only" would be *conventional*, not structural, because the futurer's static grant leaves 18 mutators live (including `pok_upsert`, `pok_gate_answer`, `spawn_instance`, `send_message`, `convene_council*`); and the subject selection must be read-only and daemon-side, because the futurer **cannot read** the board (`BOARD_AUTHORIZED_AGENTS = {"ari"}`, `daemon/tools/board_tools.py:104`), missions, or anomalies (it holds `nest-report` = write `report_anomaly`; `nest-report-read` is privileged — `daemon/tools/_tool_registry.py:1575-1588`), so a prompt-level duty would either widen a binding grant or re-implement subject selection inside an LLM's head. S3 keeps every guarantee where a machine can enforce it (selection, digest, idempotency, writes) and keeps only judgement where judgement belongs (Ari), while buying the reader duty without touching a DB-versioned prompt artifact (Path B is Emperor-gated).

Rejected: S2 pure prompt-level duty (§2.2; plus Path B needs the Emperor's human-session approval); S1 pure daemon provider with no reader half (§2.2); a sixth timer / a new recurring surface (the commission and `wi-edee77a7`); v1's "inside the existing learning-engine-report job" (the job does not exist in any tree); a ninth spine section (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226`); feeding `proposed_actions[]` (D5.26 binds that array to an action/disposition contract — advice is not an action); a new disposition table / a new ledger (C6 — disposition is a JOIN, not a table); letting the futurer write anything (`pok_upsert` is effective for it today, and `spawn_instance` → `worker` is live).

### 2.2 The seam shape — a PROVIDER-NEUTRAL, STRING-KEYED REGISTRY (A6 / T4)

**CORRECTION (A6): `build_riding_blocks` DOES NOT EXIST** — VERIFIED 0 hits on `origin/latest` AND 0 hits on the spine branch (`git grep build_riding_blocks origin/feature/learning-engine -- '*.py'` → empty). The earlier text called it "the live-tree registry the spine calls" and showed a **spine-branch writer importing a live-tree module** — a hard cross-branch import that resolves only after merge, and it contradicted "the spine must not know which providers exist". Both are withdrawn.

**T4 ruling (as completed by W1/A1) — the seam is a PROVIDER-NEUTRAL, STRING-KEYED REGISTRY, and the registry HAS A HOME:**

```python
# daemon/services/futurer_sweep/registry.py  (LIVE TREE, this lane's module)
_MODULE_REGISTRY: dict[str, Callable[..., Any]] = {}

def register_riding_block(block_id: str, builder: Callable[..., Any]) -> None:
    """IDEMPOTENT: re-registering the same id with a byte-identical builder is a
    NO-OP; a DIFFERENT builder for the same id RAISES."""
    prior = _MODULE_REGISTRY.get(block_id)
    if prior is None:
        _MODULE_REGISTRY[block_id] = builder
        return
    if prior is builder or getattr(prior, "__code__", None) == getattr(builder, "__code__", None):
        return                      # same id + same builder -> NO-OP
    raise ValueError("riding block %r is already registered with a DIFFERENT builder" % block_id)

def get_riding_block(block_id: str) -> Callable[..., Any] | None:
    return _MODULE_REGISTRY.get(block_id)   # None when absent
```

* **HOME:** `daemon/services/futurer_sweep/registry.py` in the **LIVE TREE**. VERIFIED: `register_riding_block` has **0 hits on `origin/latest` AND 0 on the spine branch** (`git grep register_riding_block`), and there is **no provider-loading step** to hook into (0 hits for `entry_points`/`importlib.metadata`/`pkg_resources` in `daemon/`) — so the registry must be a module this lane BUILDS, not one it assumes.
* **OWNING LANE:** **this lane owns the registry module + the provider; the SPINE lane owns the CALL SITE.** The spine's report phase imports the REGISTRY MODULE (a live-tree module it possesses after merge) and calls `get_riding_block("futurer-sweep")` **AT RENDER TIME**.
* **IMPORT DIRECTION (one way):** the SPINE never imports the provider, at module load or ever. The PROVIDER **REGISTERS ITSELF** by id when its OWN module is imported (`register_riding_block(BLOCK_ID, build_sweep_block)`). The spine calls the registry by STRING id — it never names, imports or knows a provider.
* **ORDERING DEPENDENCY (explicit):** the lookup is **LATE-BOUND** (`get_riding_block(...)` is called at render time, not at import time), which makes the **PRE-MERGE WINDOW SAFE**: before the spine lands nothing calls it; after merge the call resolves. (The W1 correction: the earlier "late-binding" note covered only the provider-registered-AFTER-registry order; the render-time lookup covers the REAL order, provider-first.)
* **WHAT THIS BUYS:** a later provider is a REGISTRATION, not a call-site rewrite; the spine's writer stays provider-agnostic; and no cross-branch import exists at any point.

### 2.3 The provider's signature, inputs, outputs

```python
# daemon/services/futurer_sweep/provider.py
BLOCK_ID = "futurer-sweep"

def build_sweep_block(ctx: SweepContext) -> Mapping[str, Any]:
    """The CONTENT for riding block `futurer-sweep`. NEVER RAISES."""
```

`SweepContext` (inputs): `project_id: str` · `batch_id: str` (the spine's batch id) · `timestamp: str` (ISO — stamped into every value block) · `report_route: str` (**relative** route only, e.g. `/views/reports/learning-engine/<batch>.json` — an absolute path is refused by the secret-free rule) · `armed: bool` (the flag; default OFF) · `subjects: Sequence[Subject] | None` (when `None`, the provider selects them itself — daemon-side, read-only, §4).

Output (a **mapping** — a bare string is refused by `_require_content_shape`, `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:206-222`):

```text
{
  "state": "ADVISED" | "ADVISED-PARTIAL" | "PENDING" | "STALE" | "SUPPRESSED" | "UNARMED" | "UNAVAILABLE",
  "advisory_count": {value, method, coverage, timestamp},   # a VALUE BLOCK
  "pending_count":  {value, method, coverage, timestamp},
  "provider_failure_count": {value, method, coverage, timestamp},
  "consult_liveness_count": {value, method, coverage, timestamp},
  "subjects": [
    { "subject": {"kind": "board-item", "id": "wi-edee77a7"},
      "digest": "<full 64-hex>",                            # string, not a number
      "advice": {"near_future":"<string>","far_future":"<string>","quick_win":"<string>",
                 "urgent":"<string>","can_delay":"<string>","advantages_and_tradeoffs":"<string>",
                 "pick":"act|defer|reject","confidence":"<string>"},
      "home": {"board_item": "wi-edee77a7", "pok_slug": "futurer-bi-wi-edee77a7"},
      "recommendation": "act" | "defer" | "reject" }        # the futurer's PICK
  ],
  "source": {"branch": "origin/feature/learning-engine", "sha": "921dad153…"}
}
```

**VALUE-SHAPE RULE (the trap this plan's own sample walked into):** EVERY advice field is a **STRING** (or a VALUE BLOCK) — never a bare number. `origin/feature/learning-engine:daemon/services/learning_engine/value_shape.py:123-131` raises `ValueShapeError` on a bare numeric leaf outside a value block ("every numeric field is rendered as (value, method, coverage, timestamp)"), so a numeric `confidence` (e.g. `0.72`) is refused AT RENDER — which would contradict "never raises". **`confidence` is therefore a STRING token** (e.g. `"0.72"`), `pick` is a string enum, the digests are strings, and every count is a VALUE BLOCK carrying all four of `{value, method, coverage, timestamp}` (`origin/feature/learning-engine:daemon/services/learning_engine/value_shape.py:89-130`; `:106-111` — a mapping naming any of those four must carry ALL FOUR). The provider's conformance test asserts this on a produced block.

The eight-part order is the futurer's own contract — Near future · Far future · Quick win · Urgent · Can delay · Advantages and tradeoffs · The pick · Confidence (`agents/futurer/soul.md:33-44`; corroborated at `reconciliation-evidence.md:141`).

### 2.4 Failure behaviour — never raises, and never lies

| Condition | Behaviour | Anchor |
|---|---|---|
| provider raises anywhere | the caller wraps it; the block renders `UNMEASURABLE("the futurer sweep could not produce advice for this batch")` | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:122` (D5.24 — the report path is NEVER-RAISES), `:320` (G5.16) |
| **a riding-block failure has NO counted surface** | `report_sections_failed` is SECTION-scoped and **ABSENT from the branch's `daemon/`** (VERIFIED: 0 hits in `git grep report_sections_failed origin/feature/learning-engine -- 'daemon/*'`) — so the spine cannot count a riding-block failure. ⇒ the provider carries its OWN **provider-side failure counter**, surfaced IN the block as `provider_failure_count` (a VALUE BLOCK) — the count the spine cannot see | branch grep (0 hits) |
| the provider's own counters | `consult_liveness_count` + `pending_count` are surfaced the same way (see §5.3) so a stalled consult is visible rather than silent | T2/rot-path |
| flag OFF (dormant default) | `UNMEASURABLE("the futurer sweep is not armed")` — **and no side effect at all** | §7 |
| `futurer` absent from the running release (rollback to `v0.32.131`, unregistered agent) | `UNMEASURABLE("the futurer agent is not present in this release")` + a **counted** skip. **No import-time lookup of `agents/futurer`** — the probe is at call time | v1 §4 (retained) |
| a board/POK **read** fails | **never** mint "no change": emit the named unknown `DISPOSITION_UNREADABLE(joins_or_overflow)` | M12 — `daemon/services/system_schedules/seeder.py:138`, `:168` |
| board open items exceed the list cap | the dedupe scan is **incomplete** (`board_list` caps at 200, no offset — `daemon/services/board_service.py:107` `MAX_LIMIT = 200`, clamp at `:551-552`) → emit the same named unknown, never "all complete" | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:78` (C6 limits) |

**THE TOKEN IS NEW (VERIFIED):** `DISPOSITION_UNREADABLE` has **0 hits** in the repo. The house's existing token is `SCAN_UNREADABLE` (`daemon/services/system_schedules/seeder.py:55`, `:138`, `:168`) — the sweep's token is a NEW name in the same M12 family, to be introduced by this lane. **AND the spine REFUSES a bare string:** `_require_content_shape` (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:200-216`) accepts a string content ONLY if it is EXACTLY `UNMEASURABLE(<reason>)` — so the provider NEVER emits the bare token as block content; it emits `UNMEASURABLE("DISPOSITION_UNREADABLE(joins_or_overflow)")` (the token names the reason INSIDE the accepted form) or a mapping whose fields carry the reason.

### 2.5 The ONE CADENCE PARAGRAPH (exactly one, with evidence — CORRECTED per R7 + pinned P1)

The sweep is **HOURLY by the Emperor's pin** (note `bd326c9e` / board `wi-a26664e9`, 2026-12-23: "PINNED: (1) cadence = EVERY HOUR") — not "inherits whatever the spine does". But it still owns **NO clock**: the provider registers no `JobSpec`, no `source_configs` row and no timer, and the **SCHEDULER ROW + its conditions belong to a SIBLING lane** (the pinned boundary, §0 P5) — this lane must NOT build them, NOT race them, NOT add a second scheduler row; the sibling lane fires a futurer on the hourly cadence, and this lane owns what the futurer READS, DECIDES and POSTS. The spine's hourly report job is the seam (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:918`, `IntervalTrigger(seconds=3600)`; D5.4a at `:101`) — the same interval the pin names, so the seam and the pin agree on HOURLY; the sweep runs exactly when that hourly host runs, and not otherwise — and the spine's report does not exist yet (Phase 5 has zero commits on any branch; `daemon/services/learning_engine/` is absent from `origin/latest` and from the live install), so **today the sweep does not run at all — the requirement is DEFERRED, NOT MET (N4: the sweep does not fire from this lane; the requirement is DEFERRED to the host, not met. This SUPERSEDES the earlier R7 "MET BY AN HOURLY SWEEP WHOSE HOST PHASE IS ABSENT" phrasing).** For the record: the spine's directive cadence ("weekly or based on major events", `wi-edee77a7`, 2026-12-02) and its ≥12 h-throttled reader (`:31`, `:102` D5.5; `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:76` C4) are throttles on the spine's CONSUMER, not on the sweep's cadence — the pin overrides both as far as this lane is concerned. Narrowed claim (R7): the house's sleep window is 23:00–07:00 ICT and **no LIVE recurring surface fires between 00:00 and 05:00 local TODAY** (`reconciliation-evidence.md:110-116`) — a claim that becomes FALSE the moment the spine's hourly job (or the sibling lane's scheduler row) lands, which is exactly the point: an hourly host WILL fire in the overnight window, and this lane makes no further claim about the window beyond that. This design adds no sixth timer, no new schedule; the old cadence question is MOOT (the pin is hourly and the seam is hourly — nothing further to ask), and the only open gate question is the missing metric, **Q2'**.

### 2.6 The FIVE-LEG cross-lane wake-up (a HANDOFF this lane does NOT perform) — CORRECTED per A1

The wiring is NOT one line. An unknown `riding_block_content` key is DISCARDED WITH NO ERROR (probe-verified: `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:253` the `_riding_block_content` helper, `:261` `if block_id in supplied`, and the render loop head `:372` which iterates `RIDING_BLOCKS` ONLY — so a supplied key not in `RIDING_BLOCKS` is never read, silently).

**The branch-side handoff is FIVE legs, not three (L5 OPTIONAL/defensive, W6) — and the six-block bump turns THREE branch files RED (L2, L3, and L4 on BOTH its files).** VERIFIED: `origin/feature/learning-engine:test/packs/learning_engine_report_contract_unit_test.sh:742` pins the literal line `^DEV_G2_4_RIDING_BLOCKS: 5$` and **FAILS** on any other count (its own note: "D2.1 said 'Four further blocks RIDE' while enumerating FIVE; RULED 2026-12-03 — matches the implementation (five ride; the enumeration wins)").

| # | Leg | Where (branch `origin/feature/learning-engine`) | Owning lane | Red on the six-block bump? |
|---|---|---|---|---|
| **L1** | `RIDING_BLOCKS` entry `{"id": "futurer-sweep", "title": "the futurer sweep", "source": "futurer-sweep lane", "owner": "futurer-sweep lane"}` | `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132` (`RIDING_BLOCK_IDS` derives at `:166`) | SPINE lane | — (this is the change that MAKES it six) |
| **L2** | contract test tuple bump `assert len(rs.RIDING_BLOCK_IDS) == 5` → `== 6` (the disjointness assertion at `:492` stays) | `origin/feature/learning-engine:tests/unit/services/learning_engine/test_report_contract_schema.py:493` | SPINE lane | **YES** |
| **L3** | the pack's as-implemented count pin `^DEV_G2_4_RIDING_BLOCKS: 5$` → `6` | `origin/feature/learning-engine:test/packs/learning_engine_report_contract_unit_test.sh:742` | SPINE lane | **YES** |
| **L4** | the planning-doc enumeration: `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase2-plan.md:100` (D2.1 — reads "Five further blocks RIDE", the count corrected to the enumeration, ruled 2026-12-03) **and** `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226` (D2.1 + D5.22, the SAME decision under TWO ids — still reads "Four further blocks RIDE") | both files, branch-only | SPINE lane | **YES** (both files) |
| **L5** | the census registration | `origin/feature/learning-engine:scripts/audit/plan_set_id_census.py` (BRANCH-ONLY — absent from the live tree) | SPINE lane | **OPTIONAL / DEFENSIVE** — the census is a DECISION-ID census (`ID_RE` :43, `EXPECTED_COUNTS` :47 with values at :49, `DECLARED_FUSED_LINES` :51), so a wording-only D2.1 edit changes no ID count and does NOT go red. Register the new block's id only if the census's expected counts need it; otherwise the registration is defensive |

**Plus the P5 writer kwarg** — `riding_block_content=` at its `render(...)` call (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:275`/`:283`). **The P5 writer does not exist yet** (Phase 5 = 0 commits), so this is a SEQUENCE STEP, not an executable leg today.

**Plus L6 — THIS LANE's leg, sequenced LAST:** after the spine merges and L1–L5 land, retire the live-tree pack (`contract_pack.py`) — delete it, import the real module, flip M1 to assert equality (§7.1 M1). Until then the pack exists precisely because the real module is not on the live tree.

**SEQUENCE (the order the legs are executable in — A1's "leg 3 is not executable in the stated order"):** a branch-side writer CANNOT import a live-tree module, so: **(1)** this lane's provider lands in the live tree DORMANT (registered by id, T4; nothing renders yet) → **(2)** the spine's branch merges → **(3)** L1–L5 land on the spine's branch → **(4)** the P5 writer exists and passes the kwarg → **(5)** the provider's registration is LIVE and the block renders → **(6)** this lane retires the pack (L6). **This lane performs step 1 and step 6 only; steps 2–5 are the spine lane's.**

---

## 3. THE DEPENDENCY, PLAINLY

The sweep's far side does not exist. The futurer is live, present and readable; the seam's far side does not exist yet — which is precisely why the seam must be dormant, flag-gated and contract-pinned until it does.

**The blocker is the SPINE'S REPORT PHASE, not the futurer.**

- `v0.32.139` was PROMOTED `2026-12-23T07:54:27Z` (`releases/state.json` → `current=v0.32.139`, `previous=v0.32.131`; the `staged` entry at `07:36:16Z` precedes it; `verify_elapsed_s=80s`). The tag annotation is stale ("staged only, not promoted") — cite `releases/state.json` + livez, never the tag message.
- The futurer agent IS in the live tree (5 files, commit `6d6249b61`).
- The spine is NOT in the live tree (`daemon/services/learning_engine/` absent from `origin/latest`; the live install carries no daemon tree at all — `/home/nea/agents-ensemble/current/daemon/` holds ONLY `plugin_subsystem/`, the daemon ships as the frozen `ensemble-prod` binary at the release root).
- The spine branch: 19 commits ahead of `origin/latest`, tip `921dad153`, no tags, not an ancestor of `origin/latest`.
- livez: `version 0.32.139` (commission-verified; this lane made no live contact).

---

## 4. HOME + READER + DISPOSITION CONTRACT

### 4.1 Home — board first, POK pointer second (lifecycle per R9)

| Store | Carrier | Constraints (verified) |
|---|---|---|
| BOARD (primary, DURABLE HOME OF RECORD) | one **note** per `(subject, digest)`, appended to the **subject's own board item** | notes are **append-only**, FK **NO ACTION**, no delete path (`daemon/models/board.py:49-54`, `:301-331`, `:357` — tags immutable); `board_service.update_item` supports a note **WITHOUT** a status change (`status: str | None = None`, `note: str | None = None` — `daemon/services/board_service.py:219-230`), so the writer's no-status-change rule is implementable on the public API; `_append_note` (`:594`) is the ONLY note-mutation path; **no length cap** on a note (only the title, 512). ⚠️ **SIDE EFFECT (VERIFIED):** the note INSERT is stamped in the **SAME transaction as the item UPDATE** (`board_service.py:219-246` — "The note INSERT is stamped inside the SAME transaction as the item UPDATE (the audit-event contract)"), so **appending a sweep note BUMPS the subject item's `updated_at`** — a sweep note **re-orders the subject item in the default listing**. That is an accepted, disclosed side effect of the home-of-record choice; the sweep never touches `status`. |
| POK (index, second marker) | **ONE pointer row per (kind, subject) — a STABLE slug with NO digest in the slug** (R9): e.g. `futurer-bi-wi-edee77a7`; the FULL 64-hex digest is carried in the **BODY**; on digest change the SAME slug is **SUPERSEDED** (not re-minted) | slug `[a-z0-9-]+` ≤44 (`pok_service.py:127`/`:595`); body ≤240 escaped, single paragraph, fence-free (`:125`/`:670`, `:297`) — the 240-char body must carry the digest + the pointer text; same slug + same content = **no-op echo**; changed content = **supersede of that SAME slug** (the supersede path: `pok_service.py:526` the `intentional_supersede` parameter, `:646-654` the carries guard, `:694-697` "requires an ACTIVE row to fold from"; the lossless-fold guard messages at `:257`/`:266`); admission is **refuse-never-evict** (`:140` cap 2048, `:162` family max 6) |

The board is one global namespace (`board_items` / `board_notes` / `board_item_tags`); the house ruling that the board is the home from 2026-12-20 21:45Z is board item `wi-728e3cd1` (commission-provided; not verifiable from the repo — see DISAGREEMENTS).

**V3 SHARPENING — the ARI-ONLY gate is TOOL-LAYER ONLY, so the board question is POLICY, not a blocker.** VERIFIED: every authority check is `_is_board_authorized(caller_agent_id)` inside the four TOOL bodies (`daemon/tools/board_tools.py:293`, `:352`, `:409`, `:468`); **`BoardService` itself has NO agent-authority check** — so the **daemon-side write path is NOT mechanically blocked** by the ARI-ONLY ruling. The sweep's daemon-side writer and reader therefore do not need a code-level bypass; they are governed by POLICY, and the policy question (which agent may operate the board) is the Emperor's, not a mechanical obstacle. The pin's read-only grant for the futurer is what makes the READ side policy-legal (S1).

### 4.2 Where the disposition lands — note text

The board's status vocabulary is `todo | in_progress | blocked | done` (`daemon/models/board.py:101-118`); **there is no act/defer/reject column anywhere**. So:

- the **sweep's writer** appends a note whose text carries the *recommendation* **and the machine-parseable eight-part serialization (T2, §4.6)**: `futurer-sweep · recommendation: act|defer|reject (RECOMMENDED — not executed) · digest: <full> · batch: <batch_id>` followed by the fenced `futurer-advice-v1` block;
- ⚠️ **the append BUMPS the subject item's `updated_at`** (same transaction as the item UPDATE — `board_service.py:219-246`), so the sweep note **re-orders the subject item in the default listing** — a disclosed side effect, never a status change;
- the sweep **does not change status** — it does not act;
- **Ari's** reader duty records the *decision* in its own note on the same item (board authority: `BOARD_AUTHORIZED_AGENTS = {"ari"}`, `daemon/tools/board_tools.py:104`).

For subjects that are **not** board items (missions, anomalies, open questions), the note lands on a **sweep-owned board item** authored `daemon:futurer-sweep` — the daemon-writes-the-board precedent: `daemon/services/decision/overlay.py:123` (`BOARD_AUTHOR = "ensemble-daemon"`), write at `:1080`; `daemon/services/pok_librarian.py:1197` (`daemon:pok-librarian`); `daemon/repositories/source/maintenance_seed.py:158` (`daemon:central-maintenance`); `daemon/services/anomaly_service.py:1091-1140`.

### 4.3 The writer's interface — daemon-side, never the futurer

```python
# daemon/services/futurer_sweep/writer.py
class SweepWriter(Protocol):
    def write_advisory(self, subject: Subject, advice: Advice, *,
                       digest: str, batch_id: str, timestamp: str) -> WriteReceipt: ...

@dataclass
class WriteReceipt:
    board_item_id: str
    board_note_ref: dict     # {ts, author_instance, text} — NOT an id (see below)
    pok_slug: str
    pok_outcome: str        # created | superseded | noop | refused | fold_refused
    superseded: bool = False
```

**`board_note_id` IS UNOBTAINABLE — the field is DROPPED (VERIFIED).** `BoardService._append_note` returns `{"ts": ..., "author_instance": ..., "text": ...}` — **NO id** (`daemon/services/board_service.py:594-620`; the return payload at `:623-627`). The receipt therefore carries `board_note_ref` (the returned payload) instead. If a note id is ever needed, that is a **service extension** to `BoardService` — a separate, explicitly scoped change, NOT assumed here.

**Write order: BOARD FIRST, POK SECOND.** The two stores are not one transaction, so the order is the split-brain rule: a failed POK write leaves a board note that the next pass re-links; a failed board write leaves no orphan pointer. **The board wins** — its note timeline is the authoritative disposition; the POK row is the index, **superseded on the next pass that observes a closed disposition** (one STABLE slug per (kind, subject), superseded in place per R9 — no orphan slugs accumulate). **N2 RESOLUTION (stated): the closure case IS a write** (the pointer is superseded to a `closed` body); the "suppress = no write" rule is scoped to an OPEN subject with an unchanged digest. Without that scoping the pointer would dangle forever, which is the tension N2 names.

**What the writer may write — the complete allow-list:**
1. one board **note** per `(subject, digest)` on the subject's item or the sweep anchor item (via `update_item(note=…)` with `status=None` — a note WITHOUT a status change, `daemon/services/board_service.py:219-230`);
2. one POK **pointer** row per `(kind, subject)` — the STABLE slug, superseded in place on digest change (R9) — **with a NON-EMPTY `carries` list (A2, see below)**;
3. **create the sweep anchor item ONCE** (idempotent create-or-reuse, authored `daemon:futurer-sweep`) — required because non-board subjects have no board item of their own to carry the note; without this the anchor's creation would be an unlisted third write kind.

**What it may not write:** board **status** (the sweep does not act) · any board item other than the sweep anchor · the project ledger (`project_history_add` is denied to the futurer and is the ledger the sweep must never touch) · any new table or migration · `releases/<v>/` (the retention defect that deleted the tool-usage digest — v1 §5) · `.agents/` files · any credential store.

### 4.3.1 The POK fold — A2: with a stable slug, EVERY re-advice is a supersede, and a supersede is REFUSED without `carries`

**A2 (VERIFIED):** `daemon/services/pok_service.py:644-654` — `intentional_supersede=True` **REQUIRES a non-empty `carries` list of non-blank strings**, else `POKError("pok_fold_carries_required", …)`. With R9's STABLE slug, a changed digest yields the SAME slug → changed content → supersede → **REFUSED without `carries`**. So the writer's supersede path is DEAD CODE on the normal path unless the carries strategy is specified. It is specified here:

* **The POK body is a POINTER with a FIXED field set (one line, `key=value` pairs, ≤240 escaped):** `kind=<kind> subject=<id> digest=<full 64-hex> batch=<batch_id> at=<timestamp> pick=<act|defer|reject> advice=<one-line condensation>`.
* **The CARRIED clauses (the identity clauses that MUST survive byte-for-byte into the successor body):** `kind=<kind>` and `subject=<id>` — and nothing else. Everything else (digest, batch, timestamp, pick, advice) is the part that CHANGED, and is the successor's own content.
* **HOW THE WRITER PROVES THE FOLD IS LOSSLESS:** before the write, the writer computes `carries = [f"{k}={v}" for k in ("kind","subject")]` **from the PRIOR row's body** (not from the new one), asserts each carried clause appears **byte-for-byte** in the NEW body it is about to write, and passes `carries=carries` with `intentional_supersede=True`. The store's deterministic carries guard refuses lossy folds (typed `pok_fold_*` codes; fails closed on grown/shrunk/rewritten targets — landed on `origin/latest` at merge `a6488abd7`).
* **IF THE FOLD IS REFUSED** (`pok_fold_carries_required` or any `pok_fold_*`): the writer does NOT retry blindly and does NOT silently drop. It records a **typed status `POK_FOLD_REFUSED`** on the board note, leaves the prior POK row untouched (no delete path exists — supersede-only), and the board note remains the authoritative home. The board note is ALWAYS written first, so a refused fold never loses the advice.

### 4.4 The reader duty — Path A ships; Path B is the Emperor's

**Path A — mechanical, no approval required — this lane ships it:**
1. The POK pointer, injected by `daemon/services/pok_ari_seam.py:104` (`maybe_inject_ari_pok_block`) — ⚠️ **dispatch-gated, not turn-gated**: it fires once per `(instance, project)`, so a pointer written while Ari is idle is **not** injected into her next turn unless she dispatches to that project. ⇒ the reader duty must carry an explicit `pok_query` fallback (`futurer-*` slugs) — v1's "strongest available mechanism" claim is weaker than stated, and this lane states the stronger claim *with* the fallback.
2. The board notes — the advice sits on the subject's own item, where Ari already looks; the `futurer-sweep` anchor item carries the non-board subjects.
3. An Ari-authored board rule item — Ari holds full board authority today, so **Ari** (not this lane) writes the standing rule: on a spine report arrival, read the `futurer-*` pointers and the sweep notes, weigh the picks, record the decision as a note on the same item.
   * **ACCOUNTABLE OWNER + DEADLINE (was missing — now named):** the standing-rule item is created by **ARI**, by **the first spine report that lands** (i.e. the first batch after the spine's report phase ships) — the sweep's writer records a `READER_RULE_PENDING` typed status on the anchor item until that item exists, so the gap is visible rather than silent. The sweep lane's obligation is to MAKE the rule's text available (it is specified in §4.4 and in the anchor item's body); the act of creating it is Ari's.
   * **SUCCESS CRITERION (was missing — now stated):** "a reader can answer 'what did the sweep advise, and what was decided' from the board alone, without the POK row and without the room" — verifiable as: the subject item's note timeline contains a `futurer-advice-v1` block and (once Ari has ruled) a decision note.
4. **B3 — the reconciliation decision must be RECORDED on the board item of record:** the COORDINATED verdict is to be recorded as a **board NOTE on `wi-edee77a7`** (the reconciliation item), so the decision is visible where the reconciliation lives. **This lane cannot verify that note's presence** (no DB access; the board is ari-gated at the TOOL layer) — it is carried as a VERIFICATION ITEM with the owner named: **ARI** (the only agent with board authority) or the daemon-side writer under the V3 policy reading. Until it exists, this plan's §0 is the only record of the verdict.

**Path B — prompt-artifact — the Emperor's decision, not this lane's.** `POST /api/prompts/versions` → `submit` → HUMAN-SESSION-ONLY approve → select by tag: `daemon/routers/prompts.py:803` (create), `:702` (submit), `:618` (approve), `:830` (select); `_require_human_lane` in `daemon/services/prompt_version_service.py:1226-1289` — a bearer token gets 403 `HUMBLE_LANE_REQUIRED`/`HUMAN_LANE_REQUIRED`. Runtime prompt writes are refused at two `daemon/tools/filesystem.py` sites (`write_file` ~`:2269-2272`, `edit_file` ~`:2765-2772`) by `daemon/tools/prompt_artifacts.py:265` (`check_write`); the baseline `agents/.prompt-artifacts.sha256` (DEPTH-2 `.md` only) is re-stamped by `scripts/protection/generate_prompt_artifact_baseline.py` in the same commit. Not shipped by this lane. The spine's own consumer duty takes the same route (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:423-436`).

### 4.6 T2 — THE READ-BACK CHANNEL: the eight parts ride the BOARD NOTE (no new table)

**THE GAP (A3):** stage 2 persists only an unstructured board note + a ≤240-char POK body; the job row carries only `result_summary` (`daemon/repositories/job_queue/models.py:264`); **new tables are forbidden**. So the BLOCK cannot reconstruct the eight parts §2.3 promises — it degenerates to counts + pointers ("renders zero not one").

**T2 ruling — the eight parts ride a MACHINE-PARSEABLE SERIALIZATION inside the APPEND-ONLY BOARD NOTE.** The block renders **counts + pointers**; the READER consumes the eight parts **from the note**. NO new table, NO new store.

**THE NOTE FORMAT (exact):** a human header line, then a fenced block, then a closed fence:

````text
futurer-sweep · recommendation: act|defer|reject (RECOMMENDED — not executed) · digest: <full 64-hex> · batch: <batch_id>
```futurer-advice-v1
kind=board-item
subject=wi-edee77a7
digest=<full 64-hex>
batch=<batch_id>
at=<ISO timestamp>
near_future=<string>
far_future=<string>
quick_win=<string>
urgent=<string>
can_delay=<string>
advantages_and_tradeoffs=<string>
pick=act|defer|reject
confidence=<string token>
```
````

**THE FIELDS, IN FIXED ORDER (the serializer's contract):** `kind`, `subject`, `digest`, `batch`, `at`, then the EIGHT advice parts in the futurer's own order (`near_future`, `far_future`, `quick_win`, `urgent`, `can_delay`, `advantages_and_tradeoffs`, `pick`, `confidence`) — 15 keys, always, always in that order.

**THE SERIALIZATION RULES (so a reader can parse it back deterministically):** one `key=value` per line; the value is a single line with **no raw newline** (any newline in a value is escaped as `\n`); the value never contains the delimiter `=` at position 0 of the key (the key is everything before the FIRST `=`); the fence header is exactly ` ```futurer-advice-v1 ` and the terminator is a line containing exactly ` ``` `; the values are escaped so the fence cannot be closed early.

**HOW A READER PARSES IT BACK:** find the line whose content is exactly ` ```futurer-advice-v1 `; take the lines after it until the first line that is exactly ` ``` `; split each on the FIRST `=`; require exactly 15 keys, each appearing ONCE, in the fixed order; unescape each value (`\n` → newline). **Any deviation (missing key, duplicate key, out-of-order key, unterminated fence, a second fence) ⇒ the reader treats the advice as UNPARSEABLE** and says so — it never guesses a part. The block's `advisory_count` counts only notes that PARSED, so a malformed note is visible as a count gap rather than silently absorbed.

### 4.5 The LIVE DELIVERY route — "posts to Ari room" (pinned P4; the seams are carried, not assumed)

The pinned spec's output step: "decide what we should do next → send message to ari room with tag/active the most recent ari instance". This is the LIVE DELIVERY route (R5); the board note remains the durable home. The verified seams the spec itself says to SOLVE, not assume:

| Seam | Verified fact | Consequence |
|---|---|---|
| room identity | **CORRECTED (A5): the room name is the CONSTANT `ARI_ROOM_NAME = "ari-room"`** (`daemon/services/joined_room_context.py:192`; the constant block at `:190-194`). The previously cited `daemon/services/room_nudge.py:271-275` are **LOG LINES inside `_log.warning(...)`** — `str(instance_id)[:8]` there is a LOG PREFIX, not the room-name source. **There is ONE fixed Ari room**; what changes per `/new` is the **MEMBER ROW** (one member row per Ari instance, named by the shortest free hex prefix — `short_id_member_name`, `daemon/services/joined_room_context.py`), NOT the room name. | the post targets the ONE room `ari-room`; the **recipient** is resolved by LIVENESS (§4.5a) and then addressed by its member name — a fixed room, a moving recipient. The earlier "every `/new` mints a new seat ⇒ a new room" premise was WRONG and is withdrawn (see §0 P4) |
| roster "active" | the roster's "active" is MEMBERSHIP, not liveness (board `wi-24f01aa2`) | a member row does not mean a live instance; `@`-mentioning a completed seat BOUNCES — liveness must be probed separately from membership |
| seat existence | spawn auto-join is Ari-only and best-effort, NEVER raises (`daemon/services/joined_room_context.py:949` `resolve_auto_join_enabled`, `:968` `auto_join_best_effort`); `wi-e7a904a6` records a live Ari root that LOST its seat | the futurer instance cannot rely on auto-join having given it a seat; a seat check/re-assert is required before any post |
| member cap | `ROOM_MAX_MEMBERS` gates on ACTIVE membership rows, owner included (`daemon/repositories/room/__init__.py:35`, `:87`; `daemon/repositories/room/membership.py:11` — LEFT rows are free, excluded from the count); **MEASURED CONSTRAINT 2026-12-23T08:07Z: the Ari Room is at its MEMBER CAP and the seat re-assert FAILS** ("RoomJoinMemberCapError — reclaiming dead seats, retrying once" → "cap persists and no stale idle seat is evictable") | a futurer posting to the room needs the cap addressed FIRST, or the delivery path rethought — a delivery-path redesign is IN SCOPE for this lane if the cap blocks it (the spec says so: "needs that cap addressed first, or the delivery path rethought") |
| agent-to-agent reach | the futurer's `team_members = [worker, explorer, governor]` — `ari` is NOT reachable via `send_message` | the room post CANNOT be an agent-to-agent send; it must be produced on the sweep's behalf (daemon-side or a room write the futurer's grant carries) — resolved by design per R5/S4b: the post is produced daemon-side, and the board-note route is the durable fallback |

⇒ **S4 requirements (the delivery route is RESILIENT, not naive):**
- **(a) Liveness, never membership:** resolve the most recent LIVE ari instance by the EXACT verified signal — `instances.status` (`daemon/repositories/instance/models.py:62`, InstanceStatus, default IDLE) combined with `last_activity_at` recency (`:72`) — NOT room membership. Membership state is provably not liveness: `restore_eligibility` is the two-conjunct rule `room.state ∈ {active, closed} AND member.state = active` (`daemon/repositories/room/membership.py`), and `validate_room_join` counts ACTIVE rows only against `ROOM_MAX_MEMBERS`. The roster is entirely ari seats (`wi-6ea5867a`); `@` to a completed seat BOUNCES.
- **(b) Typed failure, never silent drop:** the room post is the LIVE delivery route; the BOARD NOTE + POK pointer is the DURABLE FALLBACK AND HOME OF RECORD. If the room post fails (cap, bounce, no seat) the advice is STILL persisted and the failure is recorded as a TYPED STATUS — never silently dropped.
- **(c) The member cap is a CROSS-LANE DEPENDENCY** (cure shapes on board `wi-6ea5867a`), reported rather than built around silently — that is **Q3**. The gate and its metric are the SIBLING's (S5) — that is **Q2'**. The board-note route works today and is built first; the room route is the delivery upgrade the pin asks for.

---

## 5. DEDUPE

### 5.1 The dedupe / idempotency key — confirmed, and improved

v1's key: `project_id + subject-kind + subject-id + sha256(sorted open-state facts)[0:8]`. The shape is right; the resolution is wrong and the storage is incomplete.

```
subject_key = project_id + "|" + subject_kind + "|" + subject_id
digest      = sha256(canonical_json(subject_open_state_facts))     # FULL 64-hex
```

| # | Improvement over v1 | Why it matters |
|---|---|---|
| D1 | **Canonical serialisation**: sorted keys, sorted lists, **no volatile fields** (`updated_at`, run ids, timestamps) | otherwise every tick re-digests and the sweep re-raises forever |
| D2 | **Lookup on the FULL digest**; the 8-char prefix is **display/slug only** | 32 bits is too weak as a lookup key over a growing corpus; v1 used the prefix AS the key |
| D3 | the **kind is inside the key** | the four subject kinds (`board-item` / `mission` / `lane` / `anomaly` — see §5.2) live in different namespaces and can collide |
| D4 | the marker is persisted in **both** stores: the **board note** (append-only, durable, survives any POK eviction) **and** the POK pointer — **ONE STABLE slug per (kind, subject), NO digest in the slug** (R9); the FULL 64-hex digest lives in the **BODY**, and on digest change the SAME slug is **SUPERSEDED in place** — which means EVERY re-advice is a supersede, and a supersede is **REFUSED without a non-empty `carries`** (`pok_service.py:644-654` → `pok_fold_carries_required`). The carries strategy is specified in §4.3.1 | the digest-in-slug form (`futurer-bi-…-1a2b3c4d`, v2 §3.4) minted a NEW slug on every digest change — an orphan-slug accumulator; the stable-slug form kills the orphan problem and makes "superseded on the next pass that observes a closed disposition" coherent (one row per subject, ever) — but it makes the fold path load-bearing, so the fold must be carried losslessly |
| D5 | the **POK slug must satisfy the validator**: `[a-z0-9-]+`, **≤44 chars** (`daemon/services/pok_service.py:127`, enforced `:595`). The body is **≤240** escaped (`:125`, enforced `:670`) — the 240-char body now carries the FULL 64-hex digest plus the pointer text, so the body is the digest carrier (R9) | the v1 template (`futurer-<subject-kind>-<subject-id>-<digest8>`, underscores + full UUIDs) fails for underscored kinds and full-UUID ids — see DISAGREEMENTS correction 1 |

**Slug form (R9 — STABLE per (kind, subject), short kind codes, hyphenated, ≤44, NO digest):** `futurer-bi-wi-edee77a7` (22 chars) · kinds `bi` board-item, `mi` mission, `ln` lane, `an` anomaly (and `oq` open-question **when the DEFERRED surface is confirmed**, §5.2). The digest lives in the BODY; the slug never changes for a given (kind, subject). (v2's digest-in-slug form `futurer-bi-wi-edee77a7-1a2b3c4d` is **superseded by R9**.)

**The four cases (v1 §7.2 retained, with D2/D4 applied):**

| case | condition | behaviour |
|---|---|---|
| suppress | marker present **and** its FULL digest == current digest **and the subject is still OPEN** | **no write at all** |
| never re-raise | digest unchanged **and** a disposition is recorded | suppress |
| **closure** (N2, the tension RESOLVED) | the subject is CLOSED (a terminal status) | **the pointer IS superseded** (a closure note on the board + the SAME stable POK slug superseded to a `closed` body) — closure is NOT the suppress case: "suppress = no write" applies only to an OPEN subject, so the pointer cannot dangle |
| supersede | digest **changed** | new advice; **the SAME stable slug is superseded** (`intentional_supersede=True` **+ a non-empty `carries`** — §4.3.1; without `carries` the store REFUSES with `pok_fold_carries_required`); no new slug, no orphan; the memo carries the delta since last; a refused fold becomes the typed status `POK_FOLD_REFUSED` — the board note still holds the advice |
| M12 | a read **fails** | **never** mint "no change" — emit a named unknown |

### 5.3 The ROT PATH — the two counters that keep a stalled sweep visible

**THE ROT PATH (this plan's own argument, applied to its own design):** a consult enqueued and **never lands** ⇒ the provider stays registered and the block reports **ZERO FOREVER**, and the sweep's pointers accumulate unread between reports. Two counters close the hole, both surfaced IN the block (VALUE BLOCKS):

| counter | definition | what it exposes |
|---|---|---|
| `consult_liveness_count` | `consults_landed_in_batch` ÷ `consults_enqueued_in_batch` for the batch | a consult that never landed — the liveness of the consult itself, not of the advice |
| `pending_count` | the number of subjects whose advice is ENQUEUED but not yet LANDED | "advice pending", i.e. not "no advice" |

**THE STALENESS BOUND (so pending cannot become permanent):** a pending consult older than **one spine report interval** (the hourly tick — `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:918`) flips the subject's state to **STALE** in the block and the provider records a typed status `CONSULT_STALLED` on the anchor item. `state` therefore distinguishes: `ADVISED` (advice landed), `ADVISED-PARTIAL` (some subjects advised, some unavailable/unreadable), `PENDING` (advice enqueued, not yet landed), `STALE` (consult older than one interval), `SUPPRESSED` (digest unchanged), `UNARMED`, `UNAVAILABLE`.

**THE READER'S DISAMBIGUATION (the rot argument, applied to the reader):** the reader must be able to tell "**no new advice**" from "**advice not yet read**". The block's `state` + `pending_count` + `consult_liveness_count` give exactly that: `ADVISED` + `pending_count = 0` = no new advice; `PENDING`/`STALE` with a non-zero `pending_count` = advice exists but is not yet READ. The POK injection is **DISPATCH-GATED** (`daemon/services/pok_ari_seam.py:104`), so a pointer written while Ari is idle is not injected into her next turn — the board note (always written first) plus the explicit `pok_query` fallback (§4.4) is the channel that does not depend on a dispatch.

### 5.2 Subject selection — daemon-side, read-only

**Constraint (verified — as settled/amended by the pinned spec + leader rulings S1–S3):** the futurer holds the **write** category `nest-report` (`report_anomaly`), **not** `nest-report-read` (privileged — `daemon/tools/_tool_registry.py:1575-1588`); `board` is not granted and is privileged with `BOARD_AUTHORIZED_AGENTS = {"ari"}` (`daemon/tools/board_tools.py:104`, `_tool_registry.py:619-641`); missions are not granted; **Plane is not granted either** (the `tools.allow` has NO `plane`/`mcp` — so plane reads do NOT resolve today; see DISAGREEMENTS 13). **THREE GRANT DELTAS are now SETTLED IN SCOPE** — ALL on the CONSULT PROFILE `agents/futurer[consult]`, never on the base (V1: the base grant is byte-identical; the "grant untouched" fence therefore holds LITERALLY for `agents/futurer/`, and the profile is a separate, narrower agent directory):

1. **READ-ONLY BOARD (S1, settled):** the futurer gets `board_list` + `board_get` and NEVER `board_create`/`board_update`. Mechanism is the developer's, but it MUST be defense-in-depth: if `BOARD_AUTHORIZED_AGENTS` (`daemon/tools/board_tools.py:104`) is touched to admit the futurer, the WRITE arms must be gated SEPARATELY so a future deny-list edit cannot leak writes. Prove it with a test that the futurer's RESOLVED surface contains `board_list`/`board_get` and does NOT contain `board_create`/`board_update`, PLUS a mutation-meaningful pin.
2. **HISTORY/PLEDGE-NOTE READ (S2, settled, NEW tool):** a READ-ONLY tool over the futurer's own durable history / pledge note — find the house's real surface (the memoir store is the candidate) and implement the read. A READ: no write path, no curation, no deletion. "Pledge note" has NO surface by that name (v1 §13, 0 repo hits); nearest real surfaces: memoir (ari-only, PRIVILEGED), critical notes, board notes, POK rows.
3. **BOUNDED PLANE READS (S3, settled):** add READ-ONLY plane access (the plane MCP surface is live, filtered to 73 read-only tools; PM WRITES stay the project-manager's). ⚠️ A bare `"plane"` allow token grants the WHOLE live surface INCLUDING write verbs — the read-only grant must be bounded and the write verbs explicitly excluded, and the resolved surface must be proven (S7). **Never write the PM ledger.**

Subject-selection interface (daemon-side, service-level reads, no agent, no tool call):

```text
Subject = {
  "kind":    "board-item" | "mission" | "lane" | "anomaly" | "open-question" (DEFERRED — see the table),
  "id":      "<stable id>",
  "title":   "<one line>",
  "facts":   {<the subject's OWN open-state facts — canonical, sorted, no volatile fields>},
  "digest":  "<full 64-hex sha256 of facts>",
  "priority": <int>,
  "readers": ["<the reader tools the futurer holds that can corroborate this subject>"]
}
```

**THE SUBJECT SOURCES — NAMED (the kinds with no named source are gone):**

| kind | short code | daemon-side source (read-only) | eligibility |
|---|---|---|---|
| `board-item` | `bi` | `board_items` rows (`daemon/models/board.py:217`) via `BoardService` | status ∈ `todo \| in_progress \| blocked` (non-terminal) |
| `mission` | `mi` | `job_queue_items` (`daemon/repositories/job_queue/models.py:272`) + `task` rows (`daemon/repositories/task/models.py:171`) | a queued/active mission row |
| `anomaly` | `an` | `anomaly_reports` (`daemon/repositories/anomaly/models.py:145`) + `anomaly_clusters` (`:283`) | an open (unresolved) anomaly |
| `lane` | `ln` | the shared-meta-KV **live-lane registry** (`daemon/repositories/shared_meta_kv/`) — the `wt.active.*` records the daemon already keeps per active lane | a lane record whose `state` is `active` |
| `open-question` | `oq` | **DEFERRED — no source is claimed today.** CANDIDATE SURFACE (to be CONFIRMED by the developer before enabling, never invented): board items carrying a question tag/marker, or the room's `task_proposal` rows | **disabled until the developer CONFIRMS that surface is real** |

**`open-question` is DEFERRED, not silently dropped** (the judgement call, confirmed): it has **no CONFIRMED daemon-side source today** (no table, no service), so a subject of that kind would have been invented by the developer. It is marked DEFERRED in the table above with its CANDIDATE SURFACE named, and it is **enabled only after the developer CONFIRMS that surface is real**. The POK short-kind codes are `bi`/`mi`/`ln`/`an` today (and `oq` when enabled). The Emperor's "open work" reading is thus narrowed **visibly, not silently**.

**THE BOUNDS (fixed, so the developer does not invent the numbers the value-shape contract grades):** **N = 12 subjects per batch** (top-12 by priority, ties broken by `kind` then `id` for determinism); **M = 1200 chars per subject** (the `facts` map serialized canonically; a subject exceeding M is TRUNCATED to its highest-priority facts and the truncation is recorded in the subject's `facts` under `truncated: true` — the digest is computed on the TRUNCATED facts, so the digest is stable); the consult envelope stays ≤4000 chars (`_TASK_CONTEXT_MAX_CHARS`, `daemon/tools/instance.py:130`), so at most the top subjects fit in the message and the remainder ride the staged file.

**THE `coverage` / `method` SEMANTICS (defined, not invented):** in every VALUE BLOCK, `value` = the counted quantity; `method` = a FIXED string naming how it was counted, drawn from a closed vocabulary — `"board_list_non_terminal"`, `"job_queue_open_missions"`, `"anomaly_open_reports"`, `"shared_meta_active_lanes"`, `"selected_subjects_over_eligible"`, `"consults_enqueued_in_batch"`, `"consults_landed_in_batch"`, `"provider_failures_in_batch"`; `coverage` = the fraction of the eligible population actually represented (`selected ÷ eligible`, rounded to 2 decimals, carried as a STRING inside the value block); `timestamp` = the batch timestamp. **When the denominator is unknown** (a capped scan, an unreadable source) the coverage is NOT a guess: the block renders `UNMEASURABLE(<reason>)` with the reason naming the cap — a fabricated number is the false-dark this plan exists to prevent.

Selection is **bounded** (≤N subjects; ≤M chars per subject) and **prioritised** — the sweep's job is to select, the futurer's job is to advise. Reads come from existing services (board service, job queue, anomalies, project future/history) — **read-only**; the provider holds no board-write, no ledger-write and no release-dir handle.

Evidence-bundle interface (the only channel of nest state to the futurer):

| Channel | Bound | Note |
|---|---|---|
| the consult job's **message** | ≤4000 chars (`_TASK_CONTEXT_MAX_CHARS`, `daemon/tools/instance.py:130`) — per-subject facts, top-N only, plus the digest list | the envelope is a **pointer**, not the evidence |
| a **staged file** with the full fact set | path passed in the message | the blueprint's rule: a large artifact cannot be relayed verbatim — stage it and pass the PATH. The futurer's `filesystem` grant is read-only (`write_file`/`edit_file` denied) and workspace-bounded (`daemon/services/workspace_guard.py` — the canonical implementation, imported at `daemon/tools/filesystem.py:32`; `daemon/tools/workspace_guard.py` does NOT exist) — **the writable-and-readable root for the staged file is UNVERIFIED** (see DISAGREEMENTS 2) |

The bundle must be **secret-free** by construction (no credentials, no absolute host paths) — the report's secret-free rule applies to the artifact, and the bundle is the artifact's input.

---

## 6. NON-MUTATION BOUNDARY + FENCES (G2/G3/G4) + THE POK RESIDUAL

**The problem:** the futurer's static grant leaves 18 mutators effective, and `spawn_instance` → `worker` (`bash`/`write_file`/`edit_file`) plus `convene_council` → `worker` are live laundering paths. The v1's own finding stands: "recommends only is currently convention, not structure".

### 6.1 R1 — G1 IS DECLINED (do NOT add the persisted per-instance tools-override primitive)

`create_instance_tools` (`daemon/tools/instance.py:3577-3585`) takes **no** tools override; its signature is `(manager, current_instance_id, agent_id, version_tag, *, parent_id, source_type)`. A tools override persisted on the instance row is a NEW PRIVILEGE PRIMITIVE in core — any caller able to set it could grant tools to any agent — and the commission's fence is "no new privileged category / the grant stays exactly as staged". **This lane must NOT widen the grant and must NOT add the override primitive. Do NOT describe G1 as built.**

**T1 — THE VERSIONED-AGENT SEAM, EVALUATED FIRST AND PREFERRED (this replaces the "G3 is weakened" answer).** The seam was never evaluated in earlier revisions; it is VERIFIED REAL:

| Fact | Citation |
|---|---|
| a directory named `developer[v2]` is parsed as base `developer` + tag `v2` | `daemon/registry.py:44-48` — `_TAG_PATTERN = re.compile(r'^([^\[\]]+)\[([A-Za-z0-9_-]+)\]$')` |
| `get_version(agent_id, version_tag)` resolves the composite key `"{agent_id}[{version_tag}]"`; resolution order: tagged composite → base → lexicographically smallest tagged | `daemon/registry.py:1315-1330` |
| `agent_tag` is an enqueue PARAMETER, resolved via `registry.get_version(agent_id, agent_tag) or registry.get_resolved(agent_id)`, and PERSISTED for retry-time recovery | `daemon/services/job_queue_service.py:1477`, `:1512`, `:1569-1574`, `:1637` (`agent_tag=agent_tag,  # F1: persist for retry-time recovery`) |
| a versioned instance row carries `agent_tag`, and its tools are built from `registry.get_version(agent_id, version_tag)` | `daemon/tools/instance.py:391-395` |
| ⚠️ **the silent base fallback**: `if meta is None: meta = registry.get_resolved(agent_id)` | `daemon/tools/instance.py:396-397` — a profile that fails to resolve silently yields the BASE grant |

⇒ **`agents/futurer[consult]/meta.json` + `agent_tag="consult"` threading delivers a PER-INSTANCE NARROWED GRANT with NO new core primitive and NO edit to `agents/futurer/` itself.** The "grant UNTOUCHED" fence holds LITERALLY: the base grant is not edited; a SECOND, narrower profile is added and the consult job is enqueued with `agent_tag="consult"`.

**THE COST, stated honestly:** the profile is DEPTH-2 — it must carry its own `.md` artifacts, so the prompt-artifact baseline is re-stamped in the SAME commit (`agents/.prompt-artifacts.sha256` via `scripts/protection/generate_prompt_artifact_baseline.py`). If the profile carried only `meta.json`, the loader's `.md` inheritance would have to be trusted — which the `instance.py:396-397` fallback shows is not safe. The profile therefore ships its own artifacts, and the baseline is re-stamped with them.

**T5 — PROOF OBLIGATION (why the profile must be proven on the RESOLVED surface):** a versioned meta that SILENTLY fails to resolve falls back to the BASE grant (`instance.py:396-397`) — **the opposite of the intent**. So the consult profile MUST be proven on the **RESOLVED surface of a REAL spawned instance against the STAGED tree** (§7.4), asserting: the consult instance resolves to the PROFILE's allow-list, the delegation tools (`spawn_instance`, `send_message`, `convene_council*`) are ABSENT, and the profile's own readers are PRESENT. A declaration-only check is not evidence.

**FALLBACK (stated, so the choice is not hidden):** if the profile seam fails — the loader's `.md`/meta inheritance proves ambiguous, or the resolved surface cannot be shown to be the profile's — then the plan falls back to **G2 + G4** with the delegation residual stated plainly (§6.4), and the reason for the fallback is recorded at the time it is taken. **G1 stays DECLINED either way.**

The sweep's recommendation-only property is therefore carried by:
- **G2** — the daemon-side writer is the only writer of sweep outputs (§4.3). **STRUCTURAL.**
- **G3** — no delegation tools in the consult. **Now STRUCTURAL via T1** (the consult turn's profile carries no delegation tool at all) — strictly better than auditing for it, and it closes the delegation gap that the extended audit (T3) can only DETECT.
- **G4** — post-turn audit asserting zero new rows in mutating tables (§6.3, extended per T3).

### 6.2 The four guards

| # | Guard | Enforcement point | Status |
|---|---|---|---|
| G1 | The consult turn holds ZERO mutators — the turn's tool set is the futurer's 35 readers only, every mutator denied by construction | requires a new seam: `create_instance_tools` takes no tools override; the filter is agent-identity-bound (`_apply_tool_filter`, `:8255`; `resolve_tool_filter`, `:471`). An optional `tools_override` (allow/deny) merged into `_apply_tool_filter`, persisted on the instance row so restore/revive honour it | **DECLINED (R1)** — do not build |
| G2 | The write step is daemon-side. The turn returns data; the writer persists (§4.3) | the consult dispatcher + `SweepWriter` | TO BUILD |
| G3 | No delegated write. With `spawn_instance` / `send_message` / `convene_council*` absent from the consult turn's profile, there is no path to a mutator-bearing agent at all (worker grants `bash`, `write_file`, `edit_file`; the governor's team includes `worker`) | the T1 consult profile (`agents/futurer[consult]/meta.json` + `agent_tag` threading) — NOT a new core primitive | **ACHIEVED via T1** (structural) — the base grant is untouched; the consult profile simply has no delegation tools. If T1 fails, G3 falls back to the residual in §6.4 |
| G4 | Audited, not asserted. Each consult records the hash of its resolved tool registry; after the turn, an audit asserts zero new rows in every mutating table — `anomaly_reports`, `project_operating_knowledge`, `pok_write_gate_ledger`, `job_queue_items`, `board_items`/`board_notes`, `instance_todo_graphs` — inside the turn window | the consult record + the audit | TO BUILD |

### 6.3 The BOUNDARY OF WHAT IS PROVEN (retitled — the old title claimed a proof this section never delivered)

**What is STRUCTURAL:** the sweep's OWN writes. The daemon-side writer is the only writer of sweep outputs (G2); its allow-list is three write kinds (§4.3); the POK pointer is a single stable row per subject.

**What is CONVENTIONAL (not structural):** the futurer's OWN TURN — until **Q1** lands (a base-grant deny edit) **or until T1 lands** (the consult profile, whose absence of delegation tools closes the delegation gap structurally). Stated plainly, not as a proof.

**The audit (G4) DETECTS, it cannot UNDO:** if a residual write appears, the advice is discarded and a `SWEEP_ADVICE_REJECTED` note is written — but **a residual POK row SURVIVES** (there is **no delete path** in the POK store — supersede-only) and stays **index-visible**, mistakable for a sweep pointer. The audit therefore bounds the DAMAGE, not the residue.

**No import-time agent lookup** — the capability probe is at call time (an agent may be absent after a rollback).

### 6.4 The POK residual — REAL, must be stated plainly

`pok_upsert` is NOT in the futurer's deny list, so the consult CAN still write to POK. Closing that needs a GRANT NARROWING (deny `pok_upsert`/`pok_gate_answer` + `spawn_instance`/`send_message` to the futurer) which is the EMPEROR'S CALL, NOT this lane's. This lane must NOT widen the grant and must NOT add the override primitive. This is the residual the plan must state plainly, not bury.

### 6.5 The POK slug / gate verification item (developer must name and test)

Because every candidate slug has `family = None` (no `-NN-` ordinal), the gate's deterministic fallback classifies the write by family — and **the refusal is POSTURE-CONDITIONAL (VERIFIED):** `read_gate_switches` (`daemon/tools/pok.py:278-305`) reads two DB-backed switches that **BOTH default OFF at build**, and a DEGRADED read (no engine, missing table, a settings service that cannot start) also reads as OFF — "the fail-open direction is the SHADOW direction, and shadow never refuses a write". ⇒ in the **default SHADOW posture the no-family write is ADMITTED** (the `pok_gate_bypass_no_family` typed refusal fires only in the ENFORCE posture, `daemon/tools/pok.py:365`). A daemon-side writer using `POKService.upsert(..., gate_fn=None)` avoids the gate entirely (`pok_service.py:1030-1034`) but then writes NO execution-ledger row. The developer must name and test which path the writer takes AND in which posture it assumes — this is a VERIFICATION ITEM, not an assumption.

### 6.6 T3 — THE EXTENDED AUDIT (every named table) + the file-surface residual

**THE GAP (A4):** with G1 declined (and, before T1, G3 weakened), `spawn_instance`/`send_message`/`convene_council*` stay live — and the audit list omitted every delegation surface the futurer can still reach. ⇒ the audit is extended to **EVERY named mutating table**:

| surface | table(s) |
|---|---|
| the original six | `anomaly_reports`, `project_operating_knowledge`, `pok_write_gate_ledger`, `job_queue_items`, `board_items`/`board_notes`, `instance_todo_graphs` |
| **delegation** | `instances` + `instance_hierarchy`, `message_queue` + `message_metadata`, `chatrooms` + `room_messages`, `task`, `bash_spawn_registry` (+ `bash_spawn_path_hints`), `report_injections` |
| **the rest** | `anomaly_clusters`, `board_item_tags`, `job_locks`, `dead_letter_items`, `chatroom_members`, `project_operating_knowledge_embeddings` |

**THE FILE SURFACES ARE NOT COVERED BY A ROW COUNT — ACCEPTED RESIDUAL (stated plainly):** `inner_soul`'s persona artifacts (files) and the RAG/KB store are **not rows this audit can count**. A row count can never see a file write. This is an **ACCEPTED RESIDUAL**, named rather than papered over.

**IF T1 LANDS, THE DELEGATION GAP CLOSES STRUCTURALLY — strictly better than auditing it:** the consult turn's profile carries **no delegation tool at all**, so there is no delegation surface to audit *from the consult turn*. The audit then covers what the profile still permits (the reader-only reads and the daemon-side writes). The audit remains as defence in depth, not as the primary control.

---

## 7. THE CONTRACT PACK + TESTS

### 7.1 The anti-dead-code measure

The house's recurring failure is "a live thing made to look dead by an operator surface"; a dormant provider is the inverse shape — it can (a) render nothing silently, (b) rot against a moving branch contract, or (c) be mistaken for armed. Four measures:

**M1 — the contract test that pins the seam (fails LOUD, never skips) — REWRITTEN (A1/IMPORTANT).** `daemon/services/futurer_sweep/contract_pack.py` is pure data, stdlib only — it vendors the branch's `SPINE_ORDER` (8 ids), `RIDING_BLOCK_IDS` (5 ids), `VALUE_FIELDS`, the `render()` signature, and `SOURCE_SHA = 921dad1533fc9a270eb34a333c6d8a2529be9776` + `SOURCE_SHA256`.

* **M1a — PACK INTEGRITY (hermetic; ALWAYS runs; fails loud, never skips).** The pack ships a **VENDORED FIXTURE** — the two branch blobs it depends on (`daemon/services/learning_engine/report_schema.py` AND `daemon/services/learning_engine/value_shape.py`) plus their sha256 — and the test asserts the fixture's bytes still hash to the recorded digest and still parse to the vendored facts. This test needs **no git, no network and no ref** — so it runs in a release tarball, a CI clone of `origin/latest`, and a fresh clone, and it fails LOUD if the vendored facts are tampered with. **M1's SCOPE IS BOTH BLOBS:** watching only `report_schema.py` would let a `value_shape.py` secret-pattern change pass silently.
* **M1b — BRANCH DRIFT (conditional; requires the fetched ref).** The drift test shells `git show origin/feature/learning-engine:…` and compares the live branch blobs against the vendored facts. **The `origin/feature/learning-engine` ref exists only where someone fetched it** — not in a release tarball, not in a CI clone of `origin/latest`, not in a fresh clone. ⇒ **FETCH REQUIREMENT + PIPELINE CONSEQUENCE:** the branch-drift leg runs ONLY in environments where the spine remote is fetched; where it is absent the leg reports the typed status `SPINE_REF_ABSENT` — it does NOT skip M1a, and it does NOT pass silently. **The pipeline consequence, stated:** a CI job that wants the drift leg MUST `git fetch` the spine remote; without that fetch the drift leg is inert, and the ONLY always-on guarantee is the pack-integrity leg. (This is why the loud failure is a PACK-INTEGRITY failure against a VENDORED FIXTURE, not a git-dependent one.)
* **THE RE-VENDOR STEP, NAMED:** after the spine's L1–L5 land (§2.6), the pack must be **re-vendored from the MERGED tree** (the same commit that retires it) — re-derive `SPINE_ORDER`, `RIDING_BLOCK_IDS`, `VALUE_FIELDS` and the `render()` signature from the merged `report_schema.py` + `value_shape.py`, re-stamp `SOURCE_SHA`/`SOURCE_SHA256`, then flip M1 to assert equality against the REAL import and delete the pack (L6).
* **THE SELF-REFERENCE GUARD (so the re-vendor cannot invert M2):** the re-vendored pack's `RIDING_BLOCK_IDS` **MUST NOT contain the provider's own `BLOCK_ID`** — after the spine merges, `futurer-sweep` is a SPINE-owned block, and the provider registers ITSELF by id (T4). If the vendored list carried `futurer-sweep`, M2's "refuse an id the pack lacks" rule would flip into "refuse the id the pack HAS" and the provider would refuse to emit its own block. The guard is a test: `assert BLOCK_ID not in pack.RIDING_BLOCK_IDS`.

**M2 — the silent-drop guard.** A supplied riding key that the vendored `RIDING_BLOCK_IDS` does not contain is silently discarded by `render()` (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:253`/`:261`, `:372` — probe-verified). The live provider therefore refuses to emit a block id the vendored pack does not contain, and a test asserts that refusal — so the sweep can never be wired into a key the spine will drop. This is why the kwarg alone is not a safe wiring (§2.6).

**M3 — dormancy is proven, not assumed.** With the flag OFF, the provider registers no engine `JobSpec` (no `engine_jobs` row), no timer/asyncio task, no `source_configs` row, no file write, and has no import-time side effect (row-count before/after import). **N3, stated plainly: the provider's import-time SELF-REGISTRATION (W1) is INVISIBLE to a row-count proof** — it writes no row, only an in-process dict entry. M3 therefore also asserts the registry's CONTENT (the id resolves after import and the dict is the only side effect), so "dormant" is not claimed on row counts alone — mirroring the spine's own "SHIPS DORMANT" doctrine (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:74`) and the engine's killswitch ladder.

**CORRECTION — the "recorded as a known-dormant surface" claim is WITHDRAWN: it has NO MECHANISM.** The census is **row-derived** (`origin/feature/learning-engine:scripts/audit/plan_set_id_census.py` — BRANCH-ONLY, absent from the live tree), so a provider that registers **no rows** is INVISIBLE to it; a "known-dormant" entry cannot be expressed in a row-derived census. The honest statement is therefore: **dormancy is proven by the ABSENCE of rows/timers/side effects, and the provider is NOT listed anywhere.** The census registration is instead a SPINE-lane branch edit (leg **L5**, §2.6) — a sixth cross-lane surface, not a live-tree one.

**M4 — the exact wiring, when the spine lands — FIVE branch legs + this lane's retirement leg (A1; the full table with owning lanes is in §2.6):**

| leg | where | what |
|---|---|---|
| L1 | `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132` | add one `RIDING_BLOCKS` entry `{"id": "futurer-sweep", "title": "the futurer sweep", "source": "futurer-sweep lane", "owner": "futurer-sweep lane"}` — `RIDING_BLOCK_IDS` derives at `:166` |
| L2 | `origin/feature/learning-engine:tests/unit/services/learning_engine/test_report_contract_schema.py:493` | `assert len(rs.RIDING_BLOCK_IDS) == 5` → `== 6` (and the disjointness assertion at `:492` stays) |
| L3 | `origin/feature/learning-engine:test/packs/learning_engine_report_contract_unit_test.sh:742` | the literal pin `^DEV_G2_4_RIDING_BLOCKS: 5$` → `6` — **this pack FAILS on any other count** |
| L4 | `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase2-plan.md:100` (D2.1) **and** `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226` (D2.1 + D5.22, one decision under two ids — currently reads "Four further blocks RIDE") | the planning enumeration → six |
| L5 | `origin/feature/learning-engine:scripts/audit/plan_set_id_census.py` (branch-only) | the census registration |
| — | the spine's P5 writer — does not exist yet (Phase 5 = 0 commits) | pass the kwarg at its `render(...)` call (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:275`/`:283`) — the registry lookup, NOT an import of a provider (§2.2/T4) |
| **L6** | **the live tree (THIS LANE)** | re-vendor the pack from the merged tree, then delete `contract_pack.py`, import the real module, flip M1 to assert equality — sequenced LAST (§2.6) |

### 7.2 The developer build list

| # | Deliverable | Where | Notes |
|---|---|---|---|
| 1 | the vendored contract pack (pure data, stdlib only) | `daemon/services/futurer_sweep/contract_pack.py` | `SPINE_ORDER`, `RIDING_BLOCK_IDS`, `VALUE_FIELDS`, `BLOCK_ID`, `SOURCE_SHA`, `SOURCE_SHA256` |
| 1a | the GATE LEDGER (W2/A2) | `.agents/shared/planning/futurer-overnight-sweep/GATE-LEDGER.md` | one row per fence and per success criterion: `command | EXPECTED | OBSERVED (true or OPERATOR-RUN) | verdict | negative control`; F1 is a base-vs-tip RED-SET DIFF with the base ids recorded and an injected-red negative control; F7 names `scripts/maintenance/stage_tree_retention.py` and the check that catches a call to it; an empty self-check records EMPTY, never a silent pass |
| 1b | the REGISTRY module (W1/A1) | `daemon/services/futurer_sweep/registry.py` | `register_riding_block(block_id, builder)` (IDEMPOTENT; a DIFFERENT builder for the same id RAISES) + `get_riding_block(block_id)` (None when absent). This lane owns it; the SPINE lane owns the CALL SITE. Import direction + the render-time (late-bound) ordering dependency are in §2.2 |
| 2 | the tool-override seam (the load-bearing one) | `daemon/tools/instance.py:3577-3585` (`create_instance_tools`) + `_apply_tool_filter` (`:8255`) | **DECLINED (R1)** — do not build the persisted per-instance override; this deliverable is withdrawn. The grant narrowing (Q1) is the Emperor's call. |
| 3 | the daemon-side subject selector | `daemon/services/futurer_sweep/subjects.py` | read-only service reads; canonical facts; full 64-hex digest; bounded + prioritised |
| 4 | the consult dispatcher | `daemon/services/futurer_sweep/consult.py` | enqueue ONE futurer job on an existing queue — precedent `daemon/services/blueprint_job_helper.py:129-161` (`get_by_name(project_id, "system_background_queue")` → `job_queue_service.enqueue(agent_id=…, queue_id=…, metadata={"trigger": "futurer-sweep-consult"}, idempotency_key=…)`, `daemon/services/job_queue_service.py:1465`; single-flight by `concurrency_limit=1` (`daemon/repositories/job_queue/models.py:195`, `:224-236`) and the idempotency index (`:282-306`); **NO tools override** (#2 is withdrawn — the clause is DELETED per B2): the consult runs on the **UNCHANGED base grant**, or — with T1 — on the **CONSULT PROFILE** (`agents/futurer[consult]/meta.json`, `agent_tag="consult"`), which is a separate narrow profile, not an override of the base; the bounded bundle + staged file path; never blocks the spine's tick (`origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:103` D5.6) |
| 5 | the daemon-side writer | `daemon/services/futurer_sweep/writer.py` | board note first, POK pointer second; board-wins; no status change (`update_item(note=…, status=None)`); allow-list of exactly three write kinds (§4.3 — note, pointer, create-anchor-once); the STABLE-slug POK lifecycle (R9 — supersede the SAME slug in place) |
| 6 | the block producer + the SELF-REGISTERING provider | `daemon/services/futurer_sweep/provider.py` | `build_sweep_block(ctx)` → value blocks, secret-free, never raises; the provider **REGISTERS ITSELF BY ID** into the spine's provider-neutral, string-keyed registry (T4) when its own module is imported — the spine NEVER imports the provider (§2.2); the provider refuses to emit an id the vendored pack does not contain (M2), and the pack must NOT carry the provider's own `BLOCK_ID` (the self-reference guard, §7.1 M1) |
| 7 | the LIVE DELIVERY producer | the sweep's post path (room post on the futurer's behalf — NOT an agent-to-agent `send_message`; `ari` is unreachable from the futurer's `team_members`) | resolves the target by LIVENESS (`instances.status` at `daemon/repositories/instance/models.py:62` + `last_activity_at` recency at `:72`) — NEVER roster membership (S4a); checks/re-asserts the futurer's room seat; handles the MEASURED member-cap constraint (§4.5) and records any delivery failure as a TYPED STATUS, never a silent drop (S4b); falls back to the board-note route when the room route is blocked; reports the cap as a CROSS-LANE DEPENDENCY (S4c) — **Q3** |
| 8 | the THREE spec-mandated grant deltas — **ON THE PROFILE, NEVER ON THE BASE** (V1) | **`agents/futurer[consult]/meta.json`** (the new profile) + the new read-only tool + the plane bound | (i) S1: read-only board (`board_list`/`board_get`, never `board_create`/`board_update`; write arms gated SEPARATELY if `BOARD_AUTHORIZED_AGENTS` is touched — defense-in-depth, proven by resolved-surface test + mutation-meaningful pin); (ii) S2: a NEW read-only tool for the futurer's own history/pledge note — the memoir store is the likely real surface (ari-only, PRIVILEGED — a bounded read, NOT a memoir grant; no write path, no curation, no deletion); (iii) S3: bounded read-only plane access (73 read-only tools; every write verb explicitly excluded — a bare `"plane"` token grants the whole surface INCLUDING writes; PM ledger never written). All three are the PROFILE's grant; **`agents/futurer/meta.json` is NOT edited by this lane** and stays byte-identical (V1); all proven per S7 |
| 9 | the tests | `tests/unit/services/futurer_sweep/` | drift test (M1, fails loud, never skips); silent-drop refusal (M2); dormancy (M3 — no `engine_jobs` row, no timer, no `source_configs` row, no import side effect); value-shape + secret-free conformance of a produced block; writer idempotency (same digest → no second note; changed digest → **supersede of the SAME stable slug**, no new slug); consult audit (zero rows in the mutating tables); POK slug/gate path verification item (§6.5); delivery-route tests (liveness-resolved target, seat/cap handling, typed failure status, board-note fallback, anchor-item idempotency); **the S7 resolved-surface legs** (§7.4): board read present / board write absent, plane reads present / plane writes absent, history read present with no write path, and no silently-short grant |
| 10 | Ari's board rule item | the board — written by Ari, not by this lane | the standing rule: read the `futurer-*` pointers + the sweep notes, weigh the picks, record the decision on the same item |
| 11 | the ARMED FLAG (B1 — it was never named) | the provider's arm check | **NAME: `ENSEMBLE_FUTURER_SWEEP_ENABLED` (env), default OFF** — one switch, no DB tier (N1: a CALL-TIME read cannot observe a BOOT-APPLIED setting, and the house settings surface is registry-gated and boot-applied, `app_settings.py:60-95`; the spine's per-job `kill_switch_key` precedent, `killswitch.py:98-113`, is a JOB field, not a call-time settings read). **READ SITE:** the provider's arm check at CALL TIME (not import time) — the same "no import-time agent lookup" rule as §2.4. **SCOPE:** this provider only — it arms the sweep, NOT the sibling's `Empress_Love` flag (S8: never set it). **OWNER:** this lane builds the read site; the flag VALUE is the Emperor's/sibling's to set. **Flipping this flag ALONE CANNOT START ANYTHING** while the spine's report phase is absent — it only makes the provider eligible when a host calls it; there is no timer, no `JobSpec`, no `source_configs` row (§7.1 M3). |
| 12 | the T1 CONSULT PROFILE | `agents/futurer[consult]/` (its own `meta.json` + its own DEPTH-2 `.md` artifacts) + `agent_tag="consult"` threading on the consult enqueue | a PER-INSTANCE NARROWED GRANT with no new core primitive and NO edit to `agents/futurer/`; the consult job is enqueued with `agent_tag="consult"` (`job_queue_service.py:1477`, `:1569-1574`, `:1637` — persisted for retry recovery); the profile's resolved surface MUST show the delegation tools ABSENT (T5/S7, §7.4); the prompt-artifact baseline is re-stamped in the SAME commit |
| 13 | the T2 BOARD-NOTE SERIALIZATION | the sweep's note writer | the eight parts ride a **machine-parseable serialization inside the append-only board note** — fixed field order, a fenced block, stable delimiters (§4.6); NO new table; the BLOCK renders counts + pointers, the READER consumes the eight parts from the note |
| 14 | the T3 EXTENDED AUDIT | the consult audit | EVERY named mutating table is audited (§6.6), not just the original six; the FILE surfaces (persona artifacts, the RAG/KB store) are an **ACCEPTED RESIDUAL** — a row count can never see them |
| 15 | NOT built here | Path B prompt-artifact version · the `Empress_Love` flag · the Ari runtime prompt section · the auto-promote-without-nonce arm path · the SCHEDULER ROW + its conditions · the <3 busy gate · any flag FLIP | Path B = the Emperor's approval (§4.4); the rest = the SIBLING lane (pinned boundary, §0 P5; the gate is the sibling's per S5); S8: DO NOT SET `Empress_Love=true` — this lane stages capability only |

Two-stage flow (forced by D5.6, not by preference): the spine's report tick calls the provider, which selects subjects, computes digests, enqueues at most one consult, and renders the block from the persisted advice plus a pending count — no LLM call inside the tick; the consult's answers land afterwards via the daemon-side writer and appear in the next report.

### 7.2b THE EXECUTABLE GATE LEDGER (W2/A2) — `GATE-LEDGER.md`

Every fence and every success criterion gets a row in **`.agents/shared/planning/futurer-overnight-sweep/GATE-LEDGER.md`** (a companion artifact, committed with the plan) with the columns **`command | EXPECTED (derived from the plan body) | OBSERVED (true, or the literal token OPERATOR-RUN) | verdict | negative control`**. A row may carry `OPERATOR-RUN` ONLY where the plan itself says the operator runs it; a self-check that finds nothing records **EMPTY**, never a silent pass.

* **F1 (net-new reds 0) is a DIFF against the base, not a bare count:** `command` = run the affected test surface at base `2e45d516b` and at the tip, `EXPECTED` = zero new failing ids, `OBSERVED` = the two id sets; the BASE RED SET ids are RECORDED in the ledger (so the baseline is auditable, not assumed); the **negative control INJECTS one known-failing assertion** and confirms the diff REPORTS it (a diff that cannot see an injected red is not a gate).
* **F7 (do not call the stage-tree retention runner) names the runner path:** `scripts/maintenance/stage_tree_retention.py` (VERIFIED it exists in this worktree) is the runner that must NOT be called; the `command` is the grep/static check that finds a CALL to it in the lane's diff (`grep -rn "stage_tree_retention" daemon/ scripts/ tests/` scoped to the changed files), `EXPECTED` = no call site, and the negative control is a synthetic call site that the check DOES flag.

### 7.3 S6 — THE OVERLAP DECLARATION (grant edits vs the job-tool cure lane)

The grant edits mandated by S1–S3 are a **DECLARED FILE-OVERLAP with the job-tool cure lane** (board `wi-7e879972` — that lane also owns the front-door tool-surface cure, the anomaly that lost the spec's delivery history, `6a6b1ac6`). Both briefs mandate: state the overlap, keep the diff minimal and SEPARATE, and require a MERGED-TREE SANITY GATE before any release carrying both.

**V3: the overlap set is FIVE files, not four.** The fifth is `agents/.prompt-artifacts.sha256` — the T1 profile's DEPTH-2 `.md` artifacts force a baseline re-stamp in the SAME commit (§6.1), and that stamp is currently outside both the declared set and the merged-tree gate.

| # | Overlap file | WHO edits it | Why it overlaps |
|---|---|---|---|
| 1 | `agents/futurer/meta.json` (tools.allow) | **the CURE lane only** — under V1 this lane does NOT edit the base file (it creates `agents/futurer[consult]/meta.json` instead) | both grant areas touch the futurer's allow/deny surface; the overlap on this PATH is with the cure lane's edits, not this lane's |
| 2 | `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` | both lanes | ⚠️ CORRECTED PATH — `tool-usage-artifacts/allowlists.json` does NOT exist at `origin/latest`; the real file is `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (verified: `git ls-tree -r origin/latest \| grep -i allowlist`). Both lanes' grant edits are mirrored into the tool-usage allowlists, so both regenerate it |
| 3 | `daemon/tools/board_tools.py:104` (`BOARD_AUTHORIZED_AGENTS`) | this lane (read-admission) + the cure lane | the S1 read-admission touches the same gate as the cure lane's board work; the S1 defense-in-depth (write arms gated SEPARATELY) is what keeps this file's edit safe |
| 4 | `daemon/tools/instance.py` (`resolve_tool_filter` / `_apply_tool_filter`) | both lanes | both lanes' grant mechanics live here; the S3 plane expansion and the S1 separate write-arm gate both land in this file |
| 5 | **`agents/.prompt-artifacts.sha256`** | **this lane** (re-stamp for the profile's DEPTH-2 `.md` artifacts) | the profile's artifacts are new DEPTH-2 `.md` files, so the baseline MUST be re-stamped in the SAME commit (`scripts/protection/generate_prompt_artifact_baseline.py`) — the stamp is a shared file that any other agent-file edit also re-stamps |

**Required legs:** (a) each lane's diff to these five files stays MINIMAL and SEPARATE (no drive-by refactors); (b) a **MERGED-TREE SANITY GATE** before any release carrying both — re-run both lanes' resolved-surface proofs on the MERGED tree, not on either lane's own tree, and **include `agents/.prompt-artifacts.sha256` in that gate** (a re-stamp that does not match the merged artifacts fails the gate).

**V2(c) — THE TEST DIFFERENTIAL, IN ONE LINE: no existing test changes; exactly one new test file** (`tests/unit/agents/test_futurer_consult_profile.py`) — `tests/unit/agents/test_futurer_agent.py` is untouched and stays GREEN.

### 7.4 S7 — THE RESOLVED-SURFACE TEST LEG (mandatory for ANY new grant)

Tool factories return an **EMPTY LIST** when their backing services are not yet wired — the manager wires them during the API lifespan startup AFTER an instance graph may already be assembled — a silently short tool surface cached for the process lifetime, with ZERO log lines. Verified wiring sites: `daemon/api.py:2390-2391` (`manager.set_job_queue_service` / `set_job_queue_mgmt_service`), `:3871` (`manager.set_dead_letter_service`), `:5479` (`manager._mission_resolver` for `create_mission_tools_if_available`). The anomaly that made this real: **6a6b1ac6** — the front door lost two whole tool categories while its declaration stayed byte-identical.

⇒ **ANY grant this lane adds (S1 board readers, S2 history read, S3 plane reads) MUST be proven on the RESOLVED surface of a REAL spawned instance against the STAGED tree — NEVER on the declaration.** Explicit test legs: (1) spawn a real futurer instance against the staged tree; (2) enumerate its RESOLVED tool surface; (3) assert `board_list`/`board_get` present, `board_create`/`board_update` ABSENT (S1); (4) assert the bounded plane READ set present and every plane WRITE verb ABSENT (S3); (5) assert the history/pledge read tool present with no write path (S2); (6) assert none of the three grants is silently short (the S7 trap).

**W3/A3 — THE S7 ACCEPTANCE IS A SCRUBBED BOOT/SPAWN COMMAND, with a PER-VARIABLE DB scrub and BOTH pins inline** (the full house set, VERIFIED at `tests/packs/ephemeral_preexisting_reds_test.sh:40-41`):

```bash
env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL \
  ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" \
  <the S7 spawn/enumerate command>
```

⚠️ **THE TRAP:** `env -u POSTGRES_*` silently unsets **NOTHING** — bash does not glob env names. The scrub must be **per-variable** (the seven above), or an ambient `POSTGRES_DB=ensemble_prod` stays visible and a "fenced" run can hit prod.

---

## 8. THE BUILD FENCES

- **net-new reds 0.**
- **STAGE ONLY** — no live promote, no live contact; no credential read/write.
- **No new privileged category** on the sweep path; **THE BASE GRANT IS BYTE-IDENTICAL** (`agents/futurer/meta.json` is not edited by this lane — V1; 15 allow / 58 deny / 53 tools = 35 readers + 18 mutators; the "37 readers" figure is wrong). All grant deltas (S1 read-only board `board_list`/`board_get` with the write arms gated separately; S2 the new read-only history/pledge tool; S3 bounded read-only plane with every write verb excluded) live on **THE PROFILE'S GRANT** (`agents/futurer[consult]/meta.json`) and never on the base — all EXPLICIT, REVIEWED deltas, never silent widenings.
- **S8 — DO NOT SET `Empress_Love=true`.** The flag is the Emperor's act and the sibling's to build. This lane stages CAPABILITY ONLY — no flag flip, no arming, no live firing. The SAME applies to this lane's own arm flag (§7.2 deliverable 11): `ENSEMBLE_FUTURER_SWEEP_ENABLED` is **defined, read at call time, and left OFF** — this lane does not set it either.
- **SIBLING-LANE BOUNDARY (pinned, note `bd326c9e`):** the `Empress_Love` flag (exact name, DEFAULT OFF), the Ari runtime prompt section, the auto-promote-without-nonce arm path, and the SCHEDULER ROW + its conditions belong to a sibling lane — this lane must NOT build them, NOT race them, NOT add a second scheduler row. That lane fires a futurer on the hourly cadence; THIS lane owns what the futurer READS, DECIDES and POSTS. The <3 gate is the SIBLING's (S5).
- **S6/V3 — the overlap discipline:** the **FIVE** overlap files (§7.3, including `agents/.prompt-artifacts.sha256`) get minimal, separate diffs; the MERGED-TREE SANITY GATE runs before any release carrying both lanes' edits.
- **S7 — proof on the RESOLVED surface, never the declaration:** every new grant is proven on a real spawned instance against the staged tree (§7.4).
- **Any boot proof** pins `ENSEMBLE_RAM_GUARD=0` AND `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.
- **pytest scratch OUTSIDE the worktree** via `ENSEMBLE_PYTEST_SCRATCH_ROOT` (house scratch root, not volatile `/tmp`) + `PYTHONDONTWRITEBYTECODE=1`. **The named path (N9):** set `ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-futurer-sweep` (a house-root path, not `/tmp`) — the env var IS honoured by the root conftest (`conftest.py:57-59` `SCRATCH_ROOT_ENV`, read at `_scratch_root()` `:88`; default is `<conftest dir>/.pytest-scratch`).
- **The worktree has NO venv** and the shared venv's editable `.pth` is DEAD (it points at `/home/nea/ensemble-src-wt-integrate-els-wire-pack`, which DOES NOT EXIST — VERIFIED). **PYTHONPATH is THE permitted mechanism** (W4/A4); **the `.venv` copy and the `.pth` repoint are FORBIDDEN.** The tip-only symbol is **`daemon/services/pok_service.py::check_fold_lossless`** (defined at base `2e45d516b`, `pok_service.py:239`; 2 occurrences on disk in this worktree, **0** in the stale checkout `/home/nea/ensemble-src`, which is 155 commits behind). Two commands, with expected outputs:
  ```bash
  PYTHONPATH=/home/nea/ensemble-src-wt-futurer-overnight-sweep python3 -c 'import daemon; print(daemon.__file__)'
  # EXPECTED: the printed path starts with /home/nea/ensemble-src-wt-futurer-overnight-sweep
  PYTHONPATH=/home/nea/ensemble-src-wt-futurer-overnight-sweep python3 -c 'from daemon.services.pok_service import check_fold_lossless; print(check_fold_lossless)'
  # EXPECTED: resolves and prints a function repr; ModuleNotFoundError/ImportError = the proof FAILS
  ```
  Note: the registry module (`daemon/services/futurer_sweep/registry.py`) does NOT exist until this lane builds it, so it CANNOT be the import-proof symbol; it gets its own post-build check.
- **DO NOT CALL THE STAGE-TREE RETENTION RUNNER** (board `wi-97d7936e` — incomplete keep-set falls through to delete).
- **Do not add the override primitive** (R1 — G1 DECLINED); the grant narrowing itself is Q1, the Emperor's call.

---

## 9. THE RELEASE-NOTES PARAGRAPH (corrected per R7)

`v0.32.139` was PROMOTED `2026-12-23T07:54:27Z` (its TAG ANNOTATION IS STALE — `git tag -n30 v0.32.139` reads "staged only, not promoted"; cite `releases/state.json` + livez, NEVER the tag message) — so the futurer agent IS live and is NOT the blocker; THE BLOCKER IS THE SPINE'S REPORT PHASE. **RETENTION, stated correctly:** "exactly five evictions" describes **THIS PROMOTE's eviction set** (`v0.32.133`/`.134`/`.135`/`.136`/`.138` — one `staged` + one `retention_evict` event each in `releases/state.json`, 2026-12-23T07:54:51Z–07:55:28Z) — it is **NOT** a statement that keep-3 was achieved. **MEASURED: 27 release directories remain on disk** (`ls -d /home/nea/agents-ensemble/releases/v* | wc -l` → 27), so **keep-3 was NOT achieved on this host**; the keep-3 rule lives at `scripts/upgrade/lib.sh:425` and the evictions at `:13502`/`:13775`. This lane ships the provider DORMANT: no engine_jobs row, no timer, no source_configs row, no JobSpec, no system-schedule member, no table, no report store, no disposition ledger, no second scheduler row, no flag flip (`Empress_Love` stays where the Emperor set it). THE SWEEP DOES NOT FIRE FROM THIS LANE. **The overnight requirement is DEFERRED, NOT MET** (N4) — the Emperor's pin sets the cadence at hourly (note `bd326c9e`); the sweep owns no clock, and its hourly host (the spine's report job, `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:918`, and/or the sibling lane's scheduler row) does not exist yet. The sweep fires only once both the spine's report phase and the futurer are live.

---

## 10. THE THREE OPEN QUESTIONS (EXACTLY THREE — NO MORE; Q1 reframed per T1, Q2'/Q3 recast per the leader's S-rulings)

**Q1 — REFRAMED per T1: confirm the CONSULT PROFILE as the default, versus a base-grant deny edit.** Two ways to make "recommends only" structural for the consult turn: (a) **the T1 consult profile** — `agents/futurer[consult]/meta.json` + `agent_tag="consult"` — which narrows the consult WITHOUT touching the base grant and closes the delegation gap structurally; or (b) **a base-grant deny edit** — deny `pok_upsert`/`pok_gate_answer` + `spawn_instance`/`send_message` on `agents/futurer/` itself — which narrows EVERY futurer turn, including the ones that may legitimately need those tools. **OUR DEFAULT IS (a)**: the profile lands as the consult's grant, so **nothing waits on the Emperor's word**, and (b) remains available if he prefers the base grant to carry the narrowing (which would also close the `pok_upsert` residual in §6.4). What the Emperor is asked to confirm is the DEFAULT, not to unblock the work.

**Q2' — the <3-ACTIVE-AGENTS METRIC DOES NOT EXIST.** The pinned busy gate needs a signal the repo does not have: the condition language CAN express `{"type":"metric","metric":<name>,"op":"lt","threshold":3,...}` (`daemon/services/schedule_condition.py:78-87`; metric resolved by name/alias at `:186`), but NO existing metric named for an active-agent count was found in `daemon/services/system_schedules/`, `daemon/services/engine/` or `daemon/repositories/instance/`, and the brief says do NOT invent a counter and do NOT bind to a signal unreadable at fire time. **Which signal should the sibling bind, and if none is faithful, is a nearest expression acceptable with its fidelity loss stated?** (The gate is the sibling's to build — S5; this lane only reports the dependency.)

**Q3 — the ARI ROOM IS AT MEMBER CAP with no evictable stale seat** (measured 2026-12-23T08:07Z: "RoomJoinMemberCapError — reclaiming dead seats, retrying once" → "cap persists and no stale idle seat is evictable"). **Raise the cap / make stale-member eviction automatic (the cure shapes are on board `wi-6ea5867a`), or defer room delivery until it is?** Until answered, the board-note route is the delivery path of record and the room post is behind this ruling (S4c). (The earlier Q3 — board read under ARI-ONLY — is ANSWERED by the pin, which authorizes the read/write board split; it is dropped, not carried.)

*(Former Q3 note: the ARI-ONLY ruling of 2026-10-20 stands for the WRITE arms exactly as before; the pin's read-only grant does not disturb it, and the S1 separate-gate requirement is the mechanism that keeps it disturbed-proof.)*

Path B (prompt-artifact approval for the reader duty) is NOT an open question — Path A ships. Record it as an available follow-up needing the Emperor's approval later.

---

## SUCCESS CRITERIA (measurable)

| # | Criterion | How to Measure | Threshold |
|---|---|---|---|
| 1 | Provider ships dormant | Row-count before/after import of `daemon/services/futurer_sweep` for `engine_jobs`, `source_configs`; no timer/asyncio task; no file write | zero new rows, zero side effects |
| 2 | Contract drift test fails loud, never skips | Run the M1b drift leg with the branch ref absent | typed status `SPINE_REF_ABSENT` (a NAMED failure, not a skip) AND M1a still runs |
| 3 | Silent-drop refusal asserted | Unit test feeding a block id not in the vendored pack | provider refuses to emit it |
| 4 | Value-shape + secret-free conformance | ⚠️ **the validators live ONLY on the branch** (`assert_value_shape`/`assert_secret_free` are branch-side; 0 hits in the live tree), so the live-tree test cannot import them ⇒ the provider carries its OWN equivalent conformance test, and the branch-side validators are watched by M1's extended scope (both blobs). A `value_shape.py` secret-pattern change must NOT pass silently | pass (own conformance test) + M1 watches both blobs |
| 5 | Writer idempotency | Same digest twice → no second note; changed digest → **supersede of the SAME stable slug** (R9), no new slug | verified |
| 6 | Consult audit | Zero new rows in `anomaly_reports`, `project_operating_knowledge`, `pok_write_gate_ledger`, `job_queue_items`, `board_items`/`board_notes`, `instance_todo_graphs` inside the turn window | zero rows |
| 7 | No G1 primitive added | Repo-wide grep for `tools_override`/`allowed_tools`/`extra_deny` returns no override seam | none present |
| 8 | **THE PROFILE'S grant** carries ONLY the THREE spec-mandated deltas | `agents/futurer[consult]/meta.json` (NOT the base) shows EXACTLY: S1 board readers, S2 the history read tool, S3 the bounded plane reads — nothing else; **`agents/futurer/meta.json` is byte-identical to `origin/latest`** | exactly three deltas on the profile; base unchanged |
| 8b | **V2(a) — the base-grant pin stays GREEN** | `tests/unit/agents/test_futurer_agent.py` is **UNCHANGED** and must stay GREEN (`EXPECTED_RESOLVED_TOOLS = 53`, `EXPECTED_RESOLVED_READERS = 35`, `MUTATORS` (18) at `:264-265`; assertions at `:715-724`) — a base-grant delta would have turned it RED; under V1 the base is untouched | GREEN, file unchanged |
| 8c | **V2(b) — the profile's grant is pinned by a NEW test file** | **`tests/unit/agents/test_futurer_consult_profile.py`** asserts the profile's RESOLVED surface CONTAINS the reads (`board_list`, `board_get`, the plane READ verbs ENUMERATED BY NAME, the history/pledge-note tool) and DOES NOT CONTAIN the writes (`board_create`, `board_update`, `pok_upsert`, `pok_gate_answer`, `spawn_instance`, `send_message`, `convene_council*`) | pass |
| 9 | S1 defense-in-depth | On a RESOLVED surface of a REAL spawned instance against the STAGED tree (S7): `board_list`/`board_get` present, `board_create`/`board_update` ABSENT — even with `BOARD_AUTHORIZED_AGENTS` admitting the futurer; the write arms are gated separately; mutation-meaningful pin in place | proven |
| 10 | S3 plane write-exclusion | Same resolved surface: the bounded plane READ set present; every plane WRITE verb ABSENT; the PM ledger untouched | proven |
| 11 | S7 no-silent-short | The resolved surface matches the declaration (no silently short tool surface from unwired factories) | proven |
| 12 | Delivery failure is typed, never silent | Force a room-post failure (cap/bounce/no seat) in a test | advice STILL persisted + a TYPED STATUS recorded |
| 13 | No open questions beyond Q1/Q2'/Q3 | Plan review | exactly three |
| 14 | Anchor-item creation is idempotent | Run the writer twice against a non-board subject | exactly ONE anchor item exists after both runs |
| 15 | READER DUTY (was missing — now stated) | "a reader can answer 'what did the sweep advise, and what was decided' from the board alone" — the subject item's note timeline carries a `futurer-advice-v1` block (15 keys, fixed order) and, once Ari has ruled, a decision note | verified on a produced note |
| 16 | Pack integrity (M1a) | The vendored fixture's bytes still hash to the recorded digest and still parse to the vendored facts — with NO git and NO ref | pass (always-on) |
| 17 | No silent rot | The block distinguishes `ADVISED` from `PENDING`/`STALE`; `consult_liveness_count` and `pending_count` are present and correct; a consult older than one report interval raises `CONSULT_STALLED` | pass |

---

## OPEN QUESTIONS

Q1, Q2', Q3 (§10) — carried verbatim. No others.

---

## RESEARCH INSIGHTS

Key findings from the architect pass v2, the pinned spec, and this lane's verification that shaped this plan:

- The spine's report job does not exist (Phase 5 = 0 commits; 5 commits touch `daemon/services/learning_engine/`, not 19). Cite `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py` as the contract.
- The seam is a riding block, not a section: `RIDING_BLOCKS` at `:132`, `RIDING_BLOCK_IDS` at `:166`, `render()` loop head at `:372` silently drops unknown keys.
- The futurer's grant is 35 readers + 18 mutators = 53 (`tests/unit/agents/test_futurer_agent.py:264-265`), not "37 readers".
- POK slug ≤44 (`pok_service.py:127`), body ≤240 (`:125`); R9 fixes the slug form to a STABLE per-(kind,subject) slug with the digest in the body.
- Board list cap 200 (`board_service.py:107`, clamp `:551-552`); `update_item` takes a note WITHOUT a status change (`:219-230`); `_append_note` (`:594`) is the only note-mutation path.
- Retention evicts exactly 5 versions (state.json, 2026-12-23T07:54:51Z–07:55:28Z); the tag annotation for v0.32.139 is stale.
- `pok_gate_bypass_no_family` applies to no-family slugs under the heuristic fallback (`daemon/tools/pok.py:365`); `gate_fn=None` bypasses the gate but writes no ledger row (`pok_service.py:1030-1034`).
- Room delivery seams: **the room name is the CONSTANT `ARI_ROOM_NAME = "ari-room"`** (`daemon/services/joined_room_context.py:192`) — `room_nudge.py:271-275` are `_log.warning` LOG LINES, and the per-`/new` variation is the MEMBER ROW, not the room name (A5); `ROOM_MAX_MEMBERS` gates on ACTIVE rows, owner included (`repositories/room/__init__.py:35`/`:87`, `membership.py:11`); auto-join is best-effort, never raises (`joined_room_context.py:949`/`:968`); the Ari Room is at its member cap (measured 2026-12-23T08:07Z).
- The busy-gate condition language can express `<3` (`schedule_condition.py:78-87`), but no active-agent metric exists in the searched trees — the binding is UNVERIFIED (Q2').

---

## RISKS

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| 1 | The seam rots against the moving branch contract | High | Med | M1 drift test fails loud, never skips |
| 2 | The provider silently renders nothing | High | Med | M2 silent-drop guard + refusal test |
| 3 | The provider is mistaken for armed | Med | Med | M3 dormancy proven (row counts, no import side effect); recorded as known-dormant surface |
| 4 | The futurer writes to POK (residual) | High | Med | G4 audit discards advice + writes `SWEEP_ADVICE_REJECTED`; Q1 grant narrowing is the structural fix |
| 5 | The staged evidence file is unreadable by the futurer | Med | Med | Developer confirms the readable/writable root before staging (`daemon/services/workspace_guard.py` — DISAGREEMENTS 2) |
| 6 | The POK slug/gate path is untested | Med | Med | Developer names and tests which path (§6.5) |
| 7 | The cross-lane wake-up is not performed and the sweep never fires | High | High | **RE-SCORED: this is a DISCLOSURE, not a mitigation** — the plan cannot make the spine land. It is booked as a CROSS-LANE DEPENDENCY: owning lane = the SPINE lane (board `wi-edee77a7` reconciliation + the spine's own plan set); acceptance = "L1–L5 landed on `origin/feature/learning-engine` and the block renders `futurer-sweep` in a real report"; until then the sweep stays dormant and SAYS SO |
| 8 | The overnight host phase does not land, so the hourly sweep never fires | High | Med | **DEFERRED, NOT MET** (N4, superseding R7): the pin sets the cadence (§0 P1) but the sweep does not fire from this lane; the host is the spine's report phase and/or the sibling lane's scheduler row; do not imply the sweep fires from this lane |
| 9 | The room-delivery route is blocked (member cap, lost seat, bounced @) | High | High today | MEASURED CONSTRAINT 2026-12-23T08:07Z: the Ari Room is at its member cap and the seat re-assert FAILS (§4.5). Mitigation per S4: liveness-resolved target (not membership), typed failure status (never a silent drop), board-note route built first, and the cap reported as a CROSS-LANE DEPENDENCY — **Q3** (cure shapes on `wi-6ea5867a`) |
| 10 | The busy-gate metric does not exist / is unreadable at fire time | High | Med | The gate is the SIBLING's (S5); this lane reports the dependency — **Q2'**. Do not invent a counter; do not bind to a signal unreadable at fire time (board brief, verbatim) |
| 11 | The three spec-mandated grant deltas silently widen the grant | High | Low if reviewed, High if not | All three are named in §0 P3 + §5.2 (S1/S2/S3); success criterion 8 pins the diff to EXACTLY those three; the S1 write-arm separate gate + the S7 resolved-surface proof keep them bounded |
| 12 | The stable-slug POK supersede races two concurrent passes | Med | Low | The consult is single-flight (`concurrency_limit=1`) and the digest lookup is on the FULL digest before write; supersede targets the SAME slug |
| 13 | A new grant resolves SHORT (the S7 trap) — a silently short tool surface cached for the process lifetime, zero log lines | High | Med | Proof on the RESOLVED surface of a REAL spawned instance against the STAGED tree, never on the declaration (§7.4); the precedent is anomaly 6a6b1ac6 (the front door lost two whole tool categories while its declaration stayed byte-identical) |
| 14 | The overlap files collide with the job-tool cure lane (wi-7e879972) | Med | Med | S6: minimal + separate diffs on the four overlap files; MERGED-TREE SANITY GATE before any release carrying both (§7.3) |
| 15 | A bare `"plane"` token leaks plane WRITE verbs to the futurer | High | Med | S3: the grant is bounded, write verbs explicitly excluded, and the resolved surface proven (criterion 10); "Never write the PM ledger" is a stated fence |
| 16 | **THE ROT PATH (was missing):** the consult is enqueued and never lands ⇒ the provider stays registered and the block reports ZERO FOREVER, while pointers accumulate unread between reports | High | Med | `consult_liveness_count` + `pending_count` + the `STALE` state + the one-interval `CONSULT_STALLED` typed status (§5.3, criterion 17); the block reports the stall rather than a clean zero |
| 17 | **THE READER'S ROT:** the reader cannot tell "no new advice" from "advice not yet read" — the same failure this plan rejects for a provider that only writes pointers | Med | Med | the block's `state` + `pending_count` + `consult_liveness_count` disambiguate (§5.3); the board note is ALWAYS written first (the POK injection is dispatch-gated — `pok_ari_seam.py:104-165`), so the durable channel does not depend on a dispatch |
| 18 | The consult profile silently fails to resolve ⇒ the consult runs on the BASE grant (the opposite of the intent) | High | Med | T5/S7: the profile is proven on the RESOLVED surface of a REAL spawned instance against the staged tree (§7.4) — the silent fallback is `instance.py:396-397` |
| 19 | A POK fold is refused (lossless-fold guard) ⇒ the pointer never updates | Med | Low | the carries strategy is specified (§4.3.1) and the guard's refusal becomes the typed status `POK_FOLD_REFUSED`; the BOARD note (always written first) still carries the advice |

---

## COUPLING

- **Tight with:** the learning-engine spine (branch `origin/feature/learning-engine`) — the seam is a riding block registered in `RIDING_BLOCKS` and consumed via `riding_block_content`; **FIVE branch legs (L1–L5) plus the P5 writer's kwarg** are the spine lane's handoff (§2.6). The spine's P5 writer does not exist yet.
- **Tight with:** the VERSIONED-AGENT SEAM (T1) — `daemon/registry.py` (`_TAG_PATTERN` `:44-48`; `get_version` `:1315-1330`), `daemon/services/job_queue_service.py` (`agent_tag` enqueue + retry persistence `:1477`/`:1569-1574`/`:1637`), `daemon/tools/instance.py` (`version_tag` → meta `:391-395`; the silent base fallback `:396-397`). The consult profile is a NEW agent directory, not an edit to `agents/futurer/`.
- **Tight with:** the futurer's **PROFILE** grant (`agents/futurer[consult]/meta.json`) — carries EXACTLY the THREE spec-mandated deltas (S1 board read-only, S2 history read tool, S3 bounded plane reads; §0 P3), all explicit and reviewed. **The BASE grant (`agents/futurer/meta.json`) is byte-identical and is NOT this lane's edit target** (V1).
- **Tight with:** the sibling lane (note `bd326c9e`) — it owns the `Empress_Love` flag, the Ari prompt section, the auto-promote arm path and the scheduler row + conditions; this lane must not race it or add a second scheduler row. Coordination is by provenance, not by shared code.
- **Loose with:** the board (durable home of record), POK (second marker), the Ari room (live delivery — the member CAP is Q3), the consult job queue (single-flight).
- **Independent of:** the spine's Phase 1–4 measurement spine (the contract is the only coupling point).

---

## PHASES

| Phase | Name | Objective | Tasks | Coupling | Status |
|---|---|---|---|---|---|
| 1 | Contract pack + drift test | Vendor the spine contract; fail loud on drift | 4 | tight with spine | pending |
| 2 | Subject selector + digest + the three input grants | Daemon-side read-only selection + canonical digest; the spec-mandated deltas: S1 board read-only, S2 history/pledge read tool, S3 bounded plane reads | 7 | tight with board/job/anomaly services + memoir + plane | pending |
| 3 | Consult dispatcher + writer + delivery | Enqueue one futurer job; persist advice daemon-side; produce the room post by LIVENESS with typed failure status (cap is a cross-lane dependency → Q3) with the board-note fallback | 7 | tight with job queue, board, POK, room | pending |
| 4 | Block producer + self-registration | `build_sweep_block` + the provider's self-registration by id (T4), never raises, refuses unknown ids | 4 | tight with contract pack | pending |
| 5 | Dormancy + tests + audit | Prove dormancy; value-shape/secret-free; writer idempotency (stable-slug supersede); consult audit; delivery-route tests; S7 resolved-surface grant proofs | 8 | tight with all | pending |

---

## Phase 1: Contract pack + drift test

### Objective
Vendor the spine's contract as pure data and prove drift fails loud.

### Tasks
| # | Task | Depends On | Acceptance |
|---|---|---|---|
| 1 | Create `daemon/services/futurer_sweep/contract_pack.py` (pure data, stdlib only) with `SPINE_ORDER`, `RIDING_BLOCK_IDS`, `VALUE_FIELDS`, `BLOCK_ID`, `SOURCE_SHA`, `SOURCE_SHA256` | none | module imports with no side effects |
| 2 | Write the drift test (M1) reading the branch blob and asserting ids/signature match; **when the branch ref is absent the M1b leg reports the typed status `SPINE_REF_ABSENT` (a NAMED failure, never a skip), and M1a (pack integrity) still runs and still fails loud** (N6: the two statements are harmonized) | 1 | `SPINE_REF_ABSENT` reported; M1a passes/fails on its own fixture |
| 3 | Add the wiring-obligation assertion (once spine lands, `RIDING_BLOCK_IDS` must contain `"futurer-sweep"`) | 1 | assertion present |
| 4 | Add the silent-drop refusal (M2) | 1 | provider refuses an id the pack lacks |

### Coupling
- **Tight with:** the learning-engine spine (branch contract).
- **Independent of:** subject selector, writer.

### Risks
- The branch ref moves; the drift test must track it (M1).

### Exit Criterion
The contract pack imports cleanly, the drift test fails loud on a missing ref, and the silent-drop refusal is asserted.

---

## Phase 2: Subject selector + digest + the three spec-mandated input grants

### Objective
Daemon-side, read-only subject selection with canonical full-digest; the THREE input-grant deltas the pinned spec mandates (§0 P3) — ALL on the CONSULT PROFILE (V1: ZERO base-grant deltas) — implemented as explicit, reviewed deltas.

### Tasks
| # | Task | Depends On | Acceptance |
|---|---|---|---|
| 1 | Implement `daemon/services/futurer_sweep/subjects.py` with `Subject` shape and bounded, prioritised selection | none | returns ≤N subjects |
| 2 | Implement canonical serialisation (sorted keys/lists, no volatile fields) + full 64-hex digest | 1 | digest stable across runs |
| 3 | Wire service-level reads (board, job queue, anomalies, project future/history) — read-only | 1 | no write calls |
| 4 | Emit `DISPOSITION_UNREADABLE` on read failure / cap overflow (M12) | 1 | named unknown, never "no change" |
| 5 | The READ-ONLY BOARD grant delta (S1, SETTLED): `board_list` + `board_get`, NEVER `board_create`/`board_update`; if `BOARD_AUTHORIZED_AGENTS` is touched, the WRITE arms are gated SEPARATELY (defense-in-depth) | none | an explicit reviewed delta; resolved-surface test + mutation-meaningful pin (criterion 9) |
| 6 | The HISTORY/PLEDGE read tool delta (S2, SETTLED): a NEW read-only tool over the futurer's own durable history — memoir is the likely real surface (ari-only, PRIVILEGED → a bounded read, NOT a memoir grant) | none | a bounded read-only tool; no write path, no curation, no deletion |
| 7 | The BOUNDED PLANE READ delta (S3, SETTLED): read-only plane access, every write verb explicitly excluded (a bare `"plane"` token grants the whole surface INCLUDING writes); PM ledger never written | none | bounded read set resolved + all write verbs absent (criterion 10) |
| 8 | The T1 CONSULT PROFILE: `agents/futurer[consult]/` with its own `meta.json` + its own DEPTH-2 `.md` artifacts; the consult enqueue threads `agent_tag="consult"`; the prompt-artifact baseline re-stamped in the SAME commit | none | the profile resolves on a REAL spawned instance and its RESOLVED surface has NO delegation tools (T5/S7); `agents/futurer/` itself UNTOUCHED |

### Coupling
- **Tight with:** board service (`MAX_LIMIT = 200`, `daemon/services/board_service.py:107`, clamp `:551-552`), job queue, anomaly service; memoir (task 6).
- **Independent of:** contract pack.

### Risks
- Board cap overflow → incomplete scan → must emit `DISPOSITION_UNREADABLE`, not "all complete".
- Both grant deltas widen the grant — they must appear as EXACTLY two reviewed diffs (success criterion 8).

### Exit Criterion
Subjects are selected (from the FOUR NAMED sources, §5.2), digested canonically with full 64-hex, and read failures produce a named unknown; the THREE grant deltas are implemented as explicit, reviewed diffs (all settled — S1/S2/S3) and proven per S7; the T1 consult profile resolves and carries no delegation tool.

---

## Phase 3: Consult dispatcher + writer + delivery

### Objective
Enqueue one futurer consult (never blocking the tick), persist advice daemon-side, and deliver it — board note (durable home) now, room post (live delivery) built now with the member CAP behind Q3.

### Tasks
| # | Task | Depends On | Acceptance |
|---|---|---|---|
| 1 | Implement `daemon/services/futurer_sweep/consult.py` enqueuing ONE futurer job on an existing queue (precedent `blueprint_job_helper.py:129-161`) with single-flight (`concurrency_limit=1`, `job_queue/models.py:195`, `:224-236`) | Phase 2 | one job enqueued, never blocks the tick |
| 2 | Build the bounded evidence bundle (≤4000 chars message + staged file path) | 1 | secret-free by construction |
| 3 | Implement `daemon/services/futurer_sweep/writer.py` — board note first (via `update_item(note=…, status=None)`), POK pointer second, board-wins, no status change; THREE write kinds (note, pointer, create-anchor-once) | none | exactly the §4.3 allow-list |
| 4 | Implement the STABLE-slug POK lifecycle (R9): one slug per (kind, subject), digest in the body, supersede the SAME slug on digest change; name + test which gate path is taken (§6.5) | 3 | no orphan slugs; verification item closed |
| 5 | Implement the consult audit (G4) — zero rows in mutating tables inside the turn window; discard advice + write `SWEEP_ADVICE_REJECTED` if any appear | 1, 3 | audit recorded |
| 6 | Implement the board-note delivery route (the always-works fallback) | 3 | advice reachable by Ari on the subject's item / the anchor item |
| 7 | Implement the room-post delivery route (S4): resolve the target by LIVENESS (`instances.status` at `instance/models.py:62` + `last_activity_at` recency at `:72`) — NEVER membership; seat check/re-assert; member-cap handling reported as a CROSS-LANE DEPENDENCY (**Q3**); any delivery failure recorded as a TYPED STATUS, never a silent drop; board-note fallback | Q3 (for the cap only — the route itself builds now) | the §4.5 seams each handled; falls back to task 6 when blocked; typed failure status proven (criterion 12) |
| 8 | Implement the T2 board-note SERIALIZATION: the eight parts in the `futurer-advice-v1` fenced block, fixed field order, 15 keys (§4.6) | 3 | a produced note parses back; a malformed note is UNPARSEABLE, never guessed |
| 9 | Implement the T3 EXTENDED AUDIT over EVERY named mutating table (§6.6) + the named file-surface ACCEPTED RESIDUAL | 1, 3 | audit covers the delegation surfaces; the file surfaces are named as residual |
| 10 | Implement the rot-path counters: `consult_liveness_count`, `pending_count`, the `STALE` state and the one-interval `CONSULT_STALLED` typed status (§5.3) | 1 | a stalled consult is visible in the block, not a clean zero |

### Coupling
- **Tight with:** job queue, board, POK; room (task 7 only).
- **Loose with:** subject selector.

### Risks
- The POK residual (§6.4) — the futurer can still write to POK; G4 audit is the only fence in this lane.
- The room route is blocked today (measured member cap) — task 7 must not be load-bearing until Q3 (the cap) is answered.

### Exit Criterion
One consult enqueued without blocking the tick; advice persisted daemon-side via the three-write-kind writer, with the eight parts machine-parseable in the note (T2); the extended audit recorded (T3); the rot counters surfaced (§5.3); the board-note delivery works, the room route is built with the cap behind Q3.

---

## Phase 4: Block producer + self-registration

### Objective
Produce the riding block content, never raises, refuses unknown ids.

### Tasks
| # | Task | Depends On | Acceptance |
|---|---|---|---|
| 1 | Implement `daemon/services/futurer_sweep/provider.py` with `BLOCK_ID = "futurer-sweep"`, `build_sweep_block(ctx)`, and a **self-registration** into the spine's string-keyed registry (T4) — no provider import on the spine side | Phase 1 | returns a mapping; registers by id; late-binding lookup proven (a provider registered after the registry exists is still found) |
| 2 | Enforce value-shape (`assert_value_shape`) and secret-free (`assert_secret_free`) on output | 1 | conformance tests pass |
| 3 | Never-raises wrapper → `UNMEASURABLE(...)` on any failure | 1 | no exception escapes |
| 4 | Registry refuses an id the vendored pack does not contain (M2) | 1 | refusal asserted |
| 5 | **PRE-MERGE WINDOW acceptance (W1/A1):** with the provider registered and NO caller present (the spine not merged), assert: no error, no `engine_jobs`/`source_configs` row written, the provider dormant, and `get_riding_block("futurer-sweep")` resolving to the builder while `get_riding_block("unknown")` returns None; re-registering the same builder is a no-op and a different builder raises | 1b | dormant + idempotent + no rows written |

### Coupling
- **Tight with:** contract pack (Phase 1).
- **Independent of:** writer (Phase 3).

### Risks
- A supplied riding key the pack lacks must be refused, not silently dropped (M2).

### Exit Criterion
`build_sweep_block` returns a conformant mapping and never raises; unknown ids are refused.

---

## Phase 5: Dormancy + tests + audit

### Objective
Prove dormancy, conformance, idempotency, the consult audit, the delivery routes, and the resolved-surface grant proofs.

### Tasks
| # | Task | Depends On | Acceptance |
|---|---|---|---|
| 1 | Dormancy test (M3): no `engine_jobs` row, no timer, no `source_configs` row, no import side effect with flag OFF | Phases 1–4 | proven |
| 2 | Value-shape + secret-free conformance test of a produced block | Phase 4 | pass |
| 3 | Writer idempotency test (same digest → no second note; changed digest → supersede of the SAME stable slug, no new slug) | Phase 3 | pass |
| 4 | Consult audit test (zero rows in mutating tables) | Phase 3 | pass |
| 5 | Drift test (M1) registered and failing loud on missing ref | Phase 1 | pass |
| 6 | Delivery-route tests (liveness-resolved target, seat/cap handling, typed failure status, board-note fallback; anchor-item idempotency) | Phase 3 | pass |
| 7 | The S7 resolved-surface legs (§7.4) on a REAL spawned instance against the STAGED tree: board read present / board write absent; plane reads present / plane writes absent; history read present with no write path; no silently-short grant | Phase 2, 3 | pass (criteria 9–11) |
| 8 | The M1a PACK-INTEGRITY leg: the vendored fixture's bytes still hash to the recorded digest and still parse to the vendored facts — hermetic (no git, no ref), always-on, fails loud (§7.1) | Phase 1 | pass (criterion 16) |
| 9 | The M1b branch-drift leg with the FETCH REQUIREMENT stated: run only where the spine remote is fetched; where the ref is absent, report the typed status `SPINE_REF_ABSENT` — it must NOT skip M1a | Phase 1 | the pipeline consequence documented; no silent pass |

### Coupling
- **Tight with:** all prior phases.

### Risks
- Dormancy must be proven, not assumed (M3).

### Exit Criterion
All tests pass with net-new reds 0; dormancy proven; audit recorded.

---

## HOUSE RECORD — incidents, disagreements, commit-readiness

### H1. INCIDENT NOTE — the clobber race (2026-12-23)

**What happened:** during review the artifact was **rewritten twice on the same output path** — the plan was replaced under the reviewer's feet between a read and a write. **What was at risk:** not data loss (the content survived) but **a review that passed against DIFFERENT BYTES than the artifact that ships** — the worst possible failure mode for a plan whose whole value is that its citations were checked. **The serialization rule adopted:** **ONE OWNER PER ARTIFACT** — this lane is the SOLE writer of `plan.md` (R11); the audit-trail design docs (`architecture-recommendation.md`, `architecture-recommendation-v2.md`, `reconciliation-evidence.md`) are READ-ONLY for this lane; no other lane's artifact is edited here. **Who verified integrity:** the sole writer — by re-reading the artifact after every write, and by reporting the artifact's **line count and sha256** in the completion message so the reviewer verifies the BYTES it reviewed, not merely the path. **Generalized rule for the next reviewer:** pin the sha256 of the artifact you reviewed; a path is not an identity.

### H2. THE EVIDENCE PACK'S PRECEDENT CONTRADICTS THIS PLAN's HOME — RECORDED, WITH THE RULING

`reconciliation-evidence.md:368` states that durable output lives in the install tree `.agents/shared/planning/<lane>/…`, **"not a board row"**. This plan's home is the **BOARD** (append-only notes, the house ruling "the board is the home", `wi-728e3cd1`), with the POK pointer as the second marker. **RULING: THE BOARD WINS** — it is the later, explicit house ruling; it is append-only (no delete path), cross-lane visible, and it is where the disposition (act/defer/reject) already lives as note text. The install-tree planning artifacts are the lane's **WORKING RECORD** (committed by the giter), not the disposition home. The evidence pack's line is retained verbatim as the audit trail of the earlier (pre-R5) shape. **Consequence recorded:** the provider writes NO files at all (§4.3's allow-list is board + POK + the anchor item) — so the two surfaces cannot diverge AT RUNTIME; they diverge only as documentation, and this note is the reconciliation of that documentation.

### H3. COMMIT-READINESS (the planning directory is UNTRACKED — the giter commits it before the build)

* **No credential material** anywhere in this artifact. Absolute host paths appear only as **EVIDENCE citations** (release state, the live install, the digest path) — they are paths, not secrets, and they are required for the citations to be checkable.
* **No stale self-report blocks:** the Rev-2 worker's self-report block and the self-congratulatory VERIFICATION block were **DELETED** from this artifact (the reviewer's correction stands — the earlier claim that "all load-bearing citations [are] verified" was FALSE; this artifact no longer asserts its own verification).
* **The v1 artifact is BANNERED:** `architecture-recommendation.md` now carries a SUPERSEDED header pointing at v2; nothing else in it was changed.
* **No new tables, no migrations, no `releases/<v>/` writes** are implied by this plan — the build is confined to `daemon/services/futurer_sweep/`, the agent profiles, the tests, and the planning directory.

## WHAT CHANGED AND WHY (revision history: Rev-2 approver-rejection fold → Rev-3 reviewer changes → Rev-4 approver-pin corrections → Rev-5 final pre-build)

> Revision note: the document is **Rev-5**. The Rev-2/Rev-3/Rev-4 changelogs below are kept **verbatim as history**; the Rev-5 rows are the current changes.

### Rev-5 (final pre-build revision) — W1–W6 and N1–N10

| Item | Section changed | What changed and why |
|---|---|---|
| **W1 / A1** | §2.2, §7.2 (rows 1b), Phase 4 (task 5) | The registry gets a HOME: `daemon/services/futurer_sweep/registry.py` (this lane owns it; the spine owns the CALL SITE). `register_riding_block` is IDEMPOTENT (a different builder for the same id RAISES); `get_riding_block` returns None when absent. The spine looks up AT RENDER TIME (late binding), so the pre-merge window is safe. VERIFIED there is no existing registry and no provider-loading step (0 hits). A Phase-4 acceptance exercises the pre-merge window (registered, no caller → no error, no rows, dormant). |
| **W2 / A2** | NEW §7.2b, §7.2 row 1a, GATE-LEDGER.md | An EXECUTABLE gate ledger with one row per fence and per success criterion. F1 is a base-vs-tip RED-SET DIFF (base ids recorded; an injected red is the negative control). F7 names the runner `scripts/maintenance/stage_tree_retention.py` and the check that catches a call to it. An empty self-check records EMPTY. |
| **W3 / A3** | §7.4 | The S7 acceptance is now a SCRUBBED command with a PER-VARIABLE DB scrub (seven vars, including `POSTGRES_URL` and `DATABASE_URL`) and BOTH pins inline; the `env -u POSTGRES_*` no-op trap is stated. |
| **W4 / A4** | §8 | The no-venv import proof has a MECHANISM: `PYTHONPATH` is permitted; the `.venv` copy and the `.pth` repoint are FORBIDDEN. Two commands with expected outputs, using the tip-only symbol `daemon/services/pok_service.py::check_fold_lossless` (`:239`). |
| **W5** | Research insights, the A5 changelog row | The withdrawn room-name premise survived at the research-insights line; it is rewritten to the A5 form, and the "correction complete" claim is corrected to "complete only as of Rev-5". |
| **W6** | §2.6, M4 | L5 is re-labelled **OPTIONAL/defensive**: the census is a DECISION-ID census, so a wording-only edit does not turn it red. The RED count is corrected to **THREE branch files (L2, L3, L4×2)**. |
| **N1** | §7.2 row 11 | The armed flag's DB tier is DROPPED (a call-time read cannot observe a boot-applied setting); one env switch, read at call time. |
| **N2** | §5.1 case table, §4.3 | The POK pointer closure tension is RESOLVED: closure IS a write (the pointer is superseded to a `closed` body); "suppress = no write" is scoped to an OPEN subject with an unchanged digest, so the pointer cannot dangle. |
| **N3** | §7.1 M3 | Stated plainly: import-time self-registration is INVISIBLE to the row-count proof; M3 also asserts the registry's content. |
| **N4** | §2.5, §9, Risk 8 | "MET BY AN HOURLY SWEEP…" OVERSTATED → **DEFERRED, NOT MET** everywhere (the sweep does not fire from this lane). |
| **N5** | Phase 2 objective | The stale "two" grant deltas → THREE, all on the PROFILE (zero base-grant deltas). |
| **N6** | Phase 1 task 2, Success Criterion 2 | M1b's "fails (not skips)" is harmonized with `SPINE_REF_ABSENT` (a named failure, never a skip; M1a still runs). |
| **N7** | §5.3 | `ADVISED-PARTIAL` added to the state list. |
| **N8** | §5.2 | The unbalanced fence is fixed (the note-format sample is now a four-backtick outer fence around the nested three-backtick block). |
| **N9** | §8 | F5's scratch path is named: `ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-futurer-sweep` (the env var IS honoured, `conftest.py:57-59`, `:88`). |
| **N10** | the header (§1.4 title + Base line) | `origin/latest` has MOVED to `4cff953ef` (VERIFIED), not `64b91eb5e`: the lane's BASE is `2e45d516b` and the finalize step must rebase/merge onto the moved tip. |
| **open-question** | §5.2 subject-kind table | Kept DEFERRED (not dropped silently): an explicit DEFERRED row with the CANDIDATE SURFACE named (board question-tagged items, or the room's `task_proposal` rows), enabled only after the developer CONFIRMS it is real. |

| Section | Changed | Ruling / driver |
|---|---|---|
| NEW §0 | The Emperor's PINNED overnight spec folded in VERBATIM (spec + front-door steer + provenance + delivery history) with the five yields P1–P5 named | **B1 + R4** — the spec was missing; it is authoritative and supersedes the lane plan shape where they disagree |
| DISAGREEMENTS | Items 2/4 re-cited (workspace_guard path; render loop `:372`); NEW items 9–12 (active-agent metric UNVERIFIED; room cap measured constraint; bd326c9e is the only parked record; sibling-lane build state unknown) | **R10(a)**, **R10(c)**, **B1** |
| §1.1 (X1–X4) | X1's live-install evidence corrected (no daemon tree in the release payload; `current/daemon/` holds only `plugin_subsystem/`; conclusion unchanged); X3/X4 render-loop citations `:371-383` → `:372`; X2 carries a note that the pin supersedes it for the sweep's cadence | **R10(b)**, **R10(c)**, **R4/P1** |
| §1.3 | RE-CAST as the C16-keyed FOUR-PLACEMENT table (ABSORBED/COORDINATED/UNTOUCHED/PROPOSED-FOR-RETIREMENT) with where-it-differs + which-wins + PROVENANCE columns; the two C16 conflicts RESOLVED (disk-threshold: live census wins, retired 2026-12-13 after C16's 2026-12-03 writing; central maintenance: C16's design ruling "NOT absorb" survives the prod retirement as a binding constraint) | **B2 + R8** |
| §1.4 | live-install line corrected per R10(b) | **R10(b)** |
| §1.5 | render-loop citation `:371-383` → `:372` | **R10(c)** |
| §2.1 | S3 description + concern table amended: room delivery added as a CODE concern (liveness signal cited, cap → Q3); DELIVERY-vs-HOME paragraph added and amended by S4 (room = live delivery, board note + POK = durable fallback AND home of record, typed failure status); the subject-selection row notes the SETTLED S1 board grant | **R5**, **S1**, **S4**, **P3**, **P4** |
| §2.5 | Cadence paragraph REWRITTEN: hourly is the Emperor's PIN, the sweep still owns no clock, the sibling lane owns the scheduler row, the spine's hourly job is the seam; the overnight requirement is MET-BY-AN-HOURLY-SWEEP-WHOSE-HOST-PHASE-IS-ABSENT (not "unmet"); the 00:00–05:00 claim narrowed to "no LIVE recurring surface … TODAY" | **R7**, **P1**, **R4** |
| §2.6 | render-loop citation `:371-383` → `:372` | **R10(c)** |
| §3 | live-tree line corrected per R10(b) | **R10(b)** |
| §4.1 | Board row: `update_item` note-without-status-change fact (`:219-230`) + `_append_note` `:594` as the only note-mutation path; POK row REWRITTEN per R9 (stable slug, digest in body, supersede in place); tags-immutable citation `:357` added | **R9**, **R10** (approver-confirmed facts) |
| §4.3 | Allow-list now THREE write kinds — "create the anchor item once" added as kind 3 (the previously unlisted write); writer's no-status rule now cites the implementable public API | **R10(d)** |
| §4.5 (NEW) | The LIVE DELIVERY route: the four verified room seams (room name, membership-vs-liveness, seat existence/best-effort auto-join, ROOM_MAX_MEMBERS + the measured cap) + the agent-to-agent impossibility (`team_members` excludes ari), closed by the S4 requirements (a) liveness signal `instances.status:62` + `last_activity_at:72`, (b) typed failure status, (c) the cap as a CROSS-LANE DEPENDENCY → **Q3** | **P4**, **S4**, **R6** |
| §5.1 | D4/D5 + slug form + the supersede case REWRITTEN per R9 (stable slug per (kind,subject), no digest in slug, full 64-hex digest in the body, supersede the SAME slug; v2's digest-in-slug form superseded) | **R9** |
| §5.2 | The THREE spec-mandated grant deltas stated explicitly and SETTLED (S1 read-only board with the write arms gated separately; S2 the history/pledge read tool — memoir the likely surface, ari-only PRIVILEGED → bounded read, not a memoir grant; S3 bounded plane reads — VERIFIED the futurer resolves NO plane tools today, a bare `"plane"` token would grant writes); workspace-guard path fixed | **P3**, **S1**, **S2**, **S3**, **R10(a)** |
| §7.2 | Build list renumbered: tool-override seam still DECLINED; NEW deliverable 7 (live-delivery producer — liveness-resolved target, typed failure status, cap → Q3), NEW deliverable 8 (the THREE grant deltas per S1/S2/S3), deliverable 9 tests extended (stable-slug supersede; delivery-route tests; the S7 resolved-surface legs), NOT-built list now carries the sibling-lane items + the <3 gate (S5) + any flag flip (S8) | **R4**, **P3**, **P4**, **P5**, **S1–S3**, **S7**, **S8** |
| §8 | Fence amended: grant carries EXACTLY the THREE spec-mandated deltas (stated); NEW sibling-lane boundary bullet with provenance; NEW S8 fence — DO NOT SET `Empress_Love=true`; NEW S6/S7 fence bullets | **P3**, **P5**, **S1–S3**, **S6**, **S7**, **S8** |
| §9 | Release-notes paragraph corrected per R7: overnight requirement MET-BY-AN-HOURLY-SWEEP-WHOSE-HOST-PHASE-IS-ABSENT; "no second scheduler row" added | **R7** |
| §10 | Old Q2 DROPPED (moot — hourly is pinned and the spine's report job IS hourly); Q2' RECAST (the <3 metric DOES NOT EXIST — which signal should the sibling bind, and if none is faithful, is a nearest expression acceptable with its fidelity loss stated?); **the old Q3 (board read under ARI-ONLY) is ANSWERED by the pin and DROPPED**; NEW Q3 = the Ari Room member cap (raise/evict per `wi-6ea5867a`, or defer room delivery); still exactly three | **R6 + the leader's S-rulings (Q2' recast, Q3 replaced)** |
| NEW §7.3 | The S6 OVERLAP DECLARATION: the four overlap files (`agents/futurer/meta.json`; `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` — CORRECTED path, `tool-usage-artifacts/allowlists.json` does not exist at origin/latest; `daemon/tools/board_tools.py:104`; `daemon/tools/instance.py`), shared owner `wi-7e879972`, minimal+separate diffs, MERGED-TREE SANITY GATE as a required leg | **S6** |
| NEW §7.4 | The S7 RESOLVED-SURFACE TEST LEG: tool factories return empty lists when unwired (wiring sites `api.py:2390-2391`, `:3871`, `:5479`); any new grant proven on the RESOLVED surface of a REAL spawned instance against the STAGED tree, never the declaration; precedent anomaly `6a6b1ac6` | **S7** |
| §8 | Fence amended: grant carries EXACTLY the THREE spec-mandated deltas (S1/S2/S3); NEW S8 fence — DO NOT SET `Empress_Love=true` (stage capability only); NEW S6 + S7 fence bullets; the <3 gate explicitly the sibling's (S5) | **S1–S3, S5, S6, S7, S8** |
| Success criteria | #5 rewritten (stable-slug supersede); #8 rewritten (EXACTLY the three deltas); NEW #9 (S1 defense-in-depth), #10 (S3 plane write-exclusion), #11 (S7 no-silent-short), #12 (typed delivery failure); #13 Q2' wording; #14 anchor idempotency | **S1–S4, S7, R9, R10(d), R6** |
| Research insights | render-loop `:372`; stable-slug R9 line; board note-without-status + `_append_note` facts; room seams; busy-gate condition language + missing metric; the liveness signal; the S7 wiring sites | **R10, R9, S3–S5, S7** |
| Risks | #5 citation fixed; #8 rewritten per R7; #9 → S4 framing (typed failure, liveness target, cap = Q3); #10 → S5 framing (Q2'); #11 → THREE deltas; NEW #13 (S7 silent-short trap), #14 (S6 overlap collision), #15 (S3 bare-plane write leak) | **R7, B1, S3–S7, R9** |
| Coupling + Phases | Sibling-lane coupling added; grant-coupling amended to "EXACTLY the three deltas"; Phases 2/3/5 re-tasked for the three grant deltas (S1 settled, no longer Q3-contingent), the liveness-resolved delivery with typed failure status, and the S7 resolved-surface proof leg | **S1–S4, S7, R9** |
| S-ruling rows (NEW) | S1: the board grant is SETTLED read-only in scope — the pin authorizes the read/write split, the old ARI-ONLY question is moot (write arms keep ARI-ONLY; the separate gate is the mechanism); S2: the history/pledge read tool is settled in scope; S3: bounded plane reads are settled in scope (VERIFIED the futurer resolves NO plane tools today); S4: liveness signal named (`instances.status:62` + `last_activity_at:72`), typed failure status, cap = cross-lane dependency → Q3; S5: the <3 gate is the sibling's, reported as a cross-lane dependency → Q2'; S6/S7/S8 as above; the COORDINATED verdict SURVIVES the pin (`wi-f4e9d07e` / note 3726) — carried verbatim in §0 | **S1–S9** |
| Trailing block | The leftover "Skill(s) Applied / Result / Warnings" report block REMOVED from the plan file (report content, not plan content) | housekeeping |

### Rev-4 (approver pin on Rev-3, sha `4b2bb389`) — the V1–V5 corrections

| Finding | Section changed | Ruling / driver |
|---|---|---|
| **V1** | §0 P3/P7, §5.2, §7.2 #8, §8, Success Criteria #8, Coupling | T1 IS THE DEFAULT AND THE BASE IS UNTOUCHED: all grant deltas (S1/S2/S3) live on `agents/futurer[consult]/meta.json`, NEVER on `agents/futurer/` — the base grant stays BYTE-IDENTICAL. Every "base-grant delta" phrasing is corrected to "the PROFILE's grant". |
| **V2** | Success Criteria #8b/#8c, §7.3 (one-line differential) | `tests/unit/agents/test_futurer_agent.py` is UNCHANGED and must stay GREEN (it pins the base grant: 53 tools / 35 readers / 18 mutators); the profile is pinned by the NEW file **`tests/unit/agents/test_futurer_consult_profile.py`** (reads present, writes absent); the differential is ONE line: no existing test changes, exactly one new test file. |
| **V3** | §0 P7, §7.3, §8 | The overlap set is FIVE files, not four: `agents/.prompt-artifacts.sha256` is the FIFTH (the profile's DEPTH-2 `.md` re-stamp, same commit) and is now inside the MERGED-TREE SANITY GATE. WHO edits which is stated: under V1 this lane edits `agents/futurer[consult]/meta.json`, not the base file (the base-file overlap is with the CURE lane). |
| **V4** | the PATH-ATTRIBUTION LEGEND at the top; every branch-only citation | Every cited path is marked BASE or BRANCH-ONLY; the eight BRANCH-ONLY paths carry the `origin/feature/learning-engine:` prefix on every citation; `daemon/services/system_schedules/seeder.py` is BASE-only (the approver's flag was a FALSE POSITIVE). |
| **V5** | the title, the Date/Status lines, the changelog header, the H1 house-record wording | The document now reads Rev-4; the Rev-2/Rev-3 changelog content is preserved verbatim as history. |

### Rev-3 (reviewer verdict: APPROVE WITH REQUIRED CHANGES) — what changed and why

| Finding | Section changed | Ruling / driver |
|---|---|---|
| **A1** | §2.6 + §7.1 M4 | The branch-side handoff is **FIVE legs** (L1 `origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:132`; L2 `origin/feature/learning-engine:tests/unit/services/learning_engine/test_report_contract_schema.py:493`; L3 the PACK pin `origin/feature/learning-engine:test/packs/learning_engine_report_contract_unit_test.sh:742` `^DEV_G2_4_RIDING_BLOCKS: 5$`; L4 the planning enumeration `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase2-plan.md:100` + `origin/feature/learning-engine:.agents/shared/planning/learning-engine/decisions.md:226`; L5 the census registration `origin/feature/learning-engine:scripts/audit/plan_set_id_census.py`), each with its OWNING LANE (L1–L5 = the SPINE lane; L6 = this lane's pack retirement); the six-block bump turns **THREE branch files RED** (L2, L3, L4×2) — corrected per W6; the **SEQUENCE** is stated (provider lands dormant → spine merges → legs → kwarg → retirement) |
| **A2** | §4.3.1 + §5.1 D4/case-3 | With R9's stable slug every re-advice is a supersede, and `intentional_supersede` is **REFUSED without a non-empty `carries`** (`pok_service.py:644-654`) → the carries strategy is specified (carried clauses = the identity clauses `kind`/`subject`; the writer proves the fold lossless by computing `carries` from the PRIOR body and asserting each carried clause appears byte-for-byte in the new body; a refusal becomes the typed status `POK_FOLD_REFUSED`) |
| **A3 / T2** | NEW §4.6 (+ §2.3, §7.2 deliverable 13) | The eight parts ride a **machine-parseable serialization inside the append-only board note** (`futurer-advice-v1` fenced block, 15 keys, fixed order, one `key=value` per line, no raw newline in a value); the BLOCK renders counts + pointers, the READER parses the eight parts back from the note; **NO new table** |
| **A4 / T3** | NEW §6.6 (+ §6.2, §7.2 deliverable 14, §8) | The audit is extended to **EVERY named mutating table** (delegation surfaces: `instances`/`instance_hierarchy`, `message_queue`/`message_metadata`, `chatrooms`/`room_messages`, `task`, `bash_spawn_registry`, `report_injections`; plus `anomaly_clusters`, `board_item_tags`, `job_locks`, `dead_letter_items`, `chatroom_members`); **file surfaces (persona artifacts, the RAG/KB store) are a named ACCEPTED RESIDUAL** — a row count can never see them; with T1 the delegation gap closes **structurally**, which is strictly better than auditing it |
| **A5** | §0 P4 + §4.5 | The room name is the **CONSTANT `ARI_ROOM_NAME = "ari-room"`** (`joined_room_context.py:192`); the cited `room_nudge.py:271-275` are **LOG LINES**, and the per-`/new` variation is the **MEMBER ROW**, not the room name — the §0 P4 and §4.5 citations are corrected and the earlier "a new room per /new" reading is withdrawn; ⚠️ the RESEARCH-INSIGHTS summary line was missed in Rev-3 and is corrected in Rev-5 (W5) — the correction is complete only as of Rev-5 |
| **A6 / T4** | §2.2 (+ §2.6, §7.2 deliverable 6) | `build_riding_blocks` **does not exist** (0 hits live, 0 on the branch) → the seam is a **PROVIDER-NEUTRAL, STRING-KEYED REGISTRY**: the spine NEVER imports the provider; the provider **registers itself by id**; the import direction and the ORDERING DEPENDENCY (late-binding lookup required if the provider lands before the merge) are stated |
| **B1** | §7.2 deliverable 11 + §8 | The armed flag is NAMED: `ENSEMBLE_FUTURER_SWEEP_ENABLED` (env, default OFF; DB-backed settings key for parity with `ENSEMBLE_LEARNING_ENGINE_ENABLED`, named at `origin/feature/learning-engine:.agents/shared/planning/learning-engine/phase5-plan.md:114` — D5.16), read at CALL TIME, scope = this provider only; **flipping it alone cannot start anything** while the spine's report phase is absent |
| **B2** | §7.2 deliverable 4 | The clause instructing the builder to use the WITHDRAWN tool-override is **DELETED**; the consult runs on the **UNCHANGED base grant** or, with T1, on the **CONSULT PROFILE** |
| **B3** | §4.4 | The reconciliation decision is to be **RECORDED as a board NOTE on `wi-edee77a7`** — carried as a VERIFICATION ITEM with the owner named (ARI, or the daemon-side writer under the V3 policy reading), because this lane cannot verify its presence |
| **T1 (most important)** | §6.1 + §6.2 + §7.2 deliverable 12 + §10 Q1 | The **versioned-agent seam is EVALUATED FIRST AND PREFERRED** — VERIFIED real (`registry.py:44-48` `_TAG_PATTERN`, `:1315-1330` `get_version`; `job_queue_service.py:1477`/`:1569-1574`/`:1637` `agent_tag` enqueue + retry persistence; `instance.py:391-395` versioned meta) ⇒ `agents/futurer[consult]/meta.json` + `agent_tag="consult"` delivers a **per-instance narrowed grant with no new core primitive and NO edit to the base grant**; the cost (DEPTH-2 artifacts + baseline re-stamp in the same commit) is stated; the fallback (G2+G4 + residual) and its trigger are stated; **G3 becomes STRUCTURAL** |
| **T5** | §6.1 + §7.4 + criterion 18 | The profile must be proven on the **RESOLVED surface of a REAL spawned instance** — a versioned meta that silently fails to resolve falls back to the **BASE** grant (`instance.py:396-397`), the opposite of the intent |
| **VALUE-SHAPE TRAP** | §2.3 | Every advice field is a **STRING or a VALUE BLOCK** — a numeric `confidence` is a bare numeric leaf outside a value block ⇒ `ValueShapeError` at render (`origin/feature/learning-engine:daemon/services/learning_engine/value_shape.py:123-131`); `confidence` is a string token; the sample no longer contradicts "never raises" |
| **`WriteReceipt.board_note_id`** | §4.3 | **DROPPED** — `_append_note` returns `{ts, author_instance, text}` with **no id** (`board_service.py:594-620`); the receipt carries `board_note_ref`; a note id would be an explicit service extension |
| **M3's census claim** | §7.1 M3 | **WITHDRAWN** — the census is **row-derived** (and branch-only), so a provider that registers no rows is invisible to it; dormancy is proven by the ABSENCE of rows/timers/side effects, and the provider is listed NOWHERE; the census registration is leg **L5** (spine lane) |
| **POK gate posture** | §6.5 | The refusal is **POSTURE-CONDITIONAL** — `read_gate_switches` (`pok.py:278-305`) defaults BOTH switches OFF, a degraded read reads OFF, and SHADOW never refuses ⇒ in the default SHADOW posture the no-family write is **ADMITTED**; `pok_gate_bypass_no_family` fires only in ENFORCE |
| **`report_sections_failed`** | §2.4 | It is SECTION-scoped and **ABSENT from the branch's `daemon/`** (0 hits) ⇒ the provider carries its OWN `provider_failure_count`, surfaced in the block |
| **`DISPOSITION_UNREADABLE`** | §2.4 | The token is **NEW** (0 hits; the house token is `SCAN_UNREADABLE`, `seeder.py:55`/`:138`/`:168`), and the spine **REFUSES a bare string** unless it is exactly `UNMEASURABLE(<reason>)` (`origin/feature/learning-engine:daemon/services/learning_engine/report_schema.py:200-216`) → the provider emits the token INSIDE the accepted form |
| **NOTE-APPEND BUMPS `updated_at`** | §4.1 + §4.2 | The note INSERT is in the SAME transaction as the item UPDATE (`board_service.py:219-246`) ⇒ a sweep note **re-orders the subject item in the default listing** — disclosed side effect |
| **M1 unsatisfiable** | §7.1 M1 | Split into **M1a PACK INTEGRITY against a VENDORED FIXTURE** (hermetic, always-on, fails loud) and **M1b branch drift** (requires the fetched ref; absent ref ⇒ typed `SPINE_REF_ABSENT`, never a skip of M1a); the **fetch requirement and its pipeline consequence** are stated |
| **Criterion 4 unsatisfiable** | Success criteria #4 | The validators live ONLY on the branch ⇒ the provider carries its OWN equivalent conformance test, and M1's scope is extended to **both** blobs (`report_schema.py` AND `value_shape.py`) so a secret-pattern change cannot pass silently |
| **Re-vendor step** | §7.1 M1 + §7.1 M4 | The re-vendor is NAMED (re-derive from the MERGED tree, re-stamp, flip M1, delete the pack) and the **SELF-REFERENCE GUARD** is defined (`BLOCK_ID not in pack.RIDING_BLOCK_IDS`) so the re-vendor cannot invert M2 |
| **§6.3 retitled** | §6.3 | Now "The BOUNDARY OF WHAT IS PROVEN": **structural** for the sweep's own writes, **conventional** for the futurer's turn until Q1 or T1 lands; and the audit **DETECTS but cannot UNDO** — a residual POK row survives (no delete path) and stays index-visible |
| **Reader duty** | §4.4 + criterion 15 | The reader duty gains a **SUCCESS CRITERION** and an **ACCOUNTABLE OWNER** (ARI creates the standing-rule item by the first spine report that lands; the writer records `READER_RULE_PENDING` until it exists) |
| **Risk 7** | Risks #7 | **RE-SCORED** — the "mitigation" was a disclosure; it is now booked as a CROSS-LANE DEPENDENCY with owning lane (the spine lane), board item and acceptance |
| **The rot path** | NEW §5.3 + risks #16/#17 + criterion 17 | `consult_liveness_count` + `pending_count` + a `STALE` state + a one-interval `CONSULT_STALLED` typed status; and the reader can tell "no new advice" from "advice not yet read" — the plan's own rot argument applied to its own two-stage design |
| **Subject kinds / bounds / semantics** | §5.1 D3 + §5.2 | The kinds are REDUCED to the four with a NAMED daemon-side source (`board-item`→`board_items`; `mission`→`job_queue_items`+`task`; `anomaly`→`anomaly_reports`/`anomaly_clusters`; `lane`→the shared-meta-KV live-lane registry); **`open-question` is DROPPED** (no source). **N = 12 subjects, M = 1200 chars/subject**; the `coverage`/`method` SEMANTICS are defined with a closed `method` vocabulary and an honest `UNMEASURABLE` when the denominator is unknown |
| **V3 sharpening** | §4.1 | The ARI-ONLY gate is **TOOL-LAYER ONLY** (`board_tools.py:293`/`:352`/`:409`/`:468`); `BoardService` has **no agent-authority check** ⇒ the daemon write path is **NOT mechanically blocked** — the board question is **POLICY, not a blocker** |
| **"EXACTLY FIVE"** | §1.3 + §9 | It describes **THIS PROMOTE's evictions**, NOT keep-3; **27 release dirs remain** (`ls -d …/releases/v* \| wc -l` → 27) ⇒ keep-3 was **NOT** achieved on this host |
| **Clobber race** | NEW H1 | The incident is recorded: what was at risk, the **one-owner-per-artifact** rule adopted, and who verified integrity (the sole writer, by re-reading after each write and by reporting the artifact's line count + sha256) |
| **Evidence-pack disagreement** | NEW H2 | `reconciliation-evidence.md:368` ("not a board row") contradicts this plan's home — **RECORDED, with the ruling: THE BOARD WINS** (the later explicit house ruling); the install tree is the working record, not the disposition home |
| **Commit-readiness** | NEW H3 | The planning directory is UNTRACKED and the giter commits it: no credential material, host paths only as evidence citations, **no stale self-report blocks** (the Rev-2 self-report and the VERIFICATION block are DELETED), the v1 artifact is BANNERED |
| **v1 banner** | `architecture-recommendation.md` | A minimal SUPERSEDED header pointing at v2 — **nothing else in v1 changed** |
| **T1 evaluation order** | throughout | T1 is evaluated FIRST (it may dissolve Q1) and PREFERRED; the plan states the cost and the fallback trigger honestly rather than assuming the seam works |

---
