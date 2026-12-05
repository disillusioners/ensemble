# Cross-Tree System Ari Room — Functional End-to-End Verification Gate

**Date:** 2026-12-05 (UTC) · **Tester:** tester (test leader) + worker instances
**Lane:** worktree `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room`
**Freeze:** base `0f63e145d` (= v0.32.15) → HEAD `dd3ec08e0a15d64f0ce70b4f879f49bdd2d62e81`
(lane commits `e24b083ce e4227ab7c 330066e8f 982f4d8a7 391be635c 83ae88806 dd3ec08e0`; foreign commit `9652bab8c` is NOT this lane's and is excluded from the containment comparison)
**Plan set (frozen rev 12):** `.agents/shared/planning/cross-tree-ari-room/` — `component-checklist.md` + `phase1-plan.md`..`phase5-plan.md` (57-gate census, 30-path declared set)
**Post-gate commits (leader-authorized re-stamp):** `8fc146ab51a93ca81ed6ffba50f84c27b0f58d49` — `test(packs): re-stamp room pack node counts (cross-tree Ari room lane)` · author `giter <giter@ensemble.local>` · exactly 3 files (the two room pack scripts' `EXPECTED_NODES` + PACKS.md rows 323/337). Then `e3c979219cb88d63ed0378861c3030f1a21cbff6` — `test(packs): fix PACKS.md census text for the room pack re-stamp (cross-tree Ari room lane)` · PACKS.md only (2 lines) — the first edit left the rows' census parentheticals and Last-run/Status cells stale (`119 … sum 119`, `161 … sum 161`, `PASS 119/119`, `PASS 161/161`) beside the new bold totals; the correction makes each row internally consistent (`122 … sum 122`, `PASS 122/122`; `160 … sum 160`, `PASS 160/160`). **No source/test change in either commit** (`git diff --stat dd3ec08e0 HEAD -- daemon tests agents scripts docs` → empty) ⇒ every verification result below stands at `dd3ec08e0`; the staged verification runs at `e3c979219`.

> **STATUS: FINAL.** All seven areas are closed; every number below is as measured. **Verdict: PASS — NET-NEW = ∅**
> (§8). Owner actions in §9 · open questions in §10 · harness notes for the staged re-verification in §11.

---

## 0. Frozen-tree evidence

| Precondition | Value |
|---|---|
| `git rev-parse HEAD` (before & after every leg) | `dd3ec08e0a15d64f0ce70b4f879f49bdd2d62e81` |
| `git status --porcelain` before & after | ` M .agents/approver/active.md` + untracked `active.md.displaced-20261204-liveness-instrument-truth`, `cross-tree-ari-room-tracking.md`, `.agents/shared/planning/cross-tree-ari-room/` — INSTRUMENT STATE, identical at every re-record |
| `daemon.__file__` | inside the worktree (proven per worker, per leg) |
| Python | `$WT/.venv/bin/python` — 3.14.7 |
| Files written inside the worktree | **none** (all scratch under `mktemp -d /var/tmp/xtree_*`, removed; every worker filed a cleanup proof) |
| Live paths touched | **none** — the executed gate scripts contain 0 references to `/home/nea/agents-ensemble/`, 0 `psql`, 0 `RELEASE_NOTES`; `ensemble_prod` never contacted; no daemon booted; port 8088 untouched |

**Harness discipline (§8.6, binding — the host hit ENOSPC on 2026-12-05):** scoped scratch only, `copytree`-style scoped copies, `try/finally` + `atexit` rmtree, `PYTEST_BASETEMP="$TMPM/pytest"` under a `mktemp -d` root with an EXIT trap, no `cp --reflink=auto`, no hardlinks, no full-worktree copy. `df -h /var/tmp` was checked before each worker's runs (75–76 G free; the 10 G abort threshold never tripped).

---

## 1. Area-by-area status

| Area | Scope | Verdict so far |
|---|---|---|
| A1 | Full lane test surface (SQLite + PG) | **PASS** — 659 tests · 1 base-drift red (ledgered) · PG 3/3 · pack slicing proofs drifted (+3/−1, lane-owned) → **re-stamped + green post-gate** (`8fc146ab5`) |
| A2 | Plan gates G1.x–G5.x | Phase 1+2: **all lane-runnable PASS** · Phase 3+4: **21/21 PASS** · Phase 5: **10 PASS / 2 FAIL (both base-inherited seal tripwire)** · 4 operator-run gates SKIPPED (G1.5, G1.10, G5.6, G5.10) |
| A3a | Cross-tree wake matrix, `to:` digest routing, author-exclusion | **PASS** + one **REFUTATION** (protected target) — see §4 |
| A3b | Four tagged-terminal notice sites + D4 decision authority | **PASS** — all 4 sites resolve the notice to the TARGET's own tree root; D4 grants only that root (foreign root refused, no state change) |
| A4 | Reconcile on seeded legacy data (PG, private schema) | **9/9 PASS** |
| A5 | Read/join/post guarantee matrix | **7/7 PASS** |
| A6 | Operator surface (in-process TestClient) | **PASS** — anchor-less list returns the system room; messages without `instance_id` 200; non-member 404; SSE 404 with the **sentinel-owner** reason (distinguished from "no such instance"); no HTTP close route exists (complete inventory) |
| A7 | Tier-2 dual-side `tests/unit` + five base-red families | **PASS — NET-NEW = ∅** (31,798 vs 31,698 nodes; every red adjudicated by execution; all five families base-attributable) |

---

## 2. A2 — the plan's lane-runnable gates

**Total: 51 gates executed (G1.1–G1.4, G1.6–G1.9, G2.1–G2.12, G3.1–G3.12, G4.1–G4.9, G5.1–G5.5, G5.7–G5.9c, G5.11).**
**49 PASS · 2 FAIL (both base-inherited) · 4 SKIPPED (operator-run).**

### 2.1 The two FAILs — one base-inherited root cause

| Gate | Static legs | Pytest leg | Classification |
|---|---|---|---|
| G5.4 | PASS (`rule.md:270` ×1 · `per tree` 0 · manifest row 1) | `1 failed, 18 passed` — `TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes` | **BASE-ATTRIBUTABLE** |
| G5.9 | PASS (doctrine 1/1/4 · heredoc 2/1/1/4 · per-tree 0/0/0 · manifest 217) | `2 failed, 4 passed, 41 deselected` — `TestTheSealRePin` + `TestPhaseDDoesNotModifySealedArtifacts` | **BASE-ATTRIBUTABLE** |

Stale-row set — identical in both failures, 4 rows:

```
daemon/sources/registry.py                    baseline=6eb223368e8f… current=6b0577915529…
daemon/sources/adapters/discord/adapter.py    baseline=a9f3a711fc79… current=b89917fab3a0…
daemon/constants.py                           baseline=5ce5a4198596… current=0a9c91bc5fa8…
agents/leader/rule.md                          baseline=6a225b9f0bec… current=9ee75e1f98a7…
```

**No `agents/ari/` path is named at HEAD** — the lane's own two re-pinned ari rows are current
(`agents/ari/workflow.md`, `agents/ari/rule.md` → `seal==manifest==sha256: True`), manifest **217/217**,
`generate_prompt_artifact_baseline.py --check` exit 0. `git diff --name-only 0f63e145d dd3ec08e0` over the
4 stale paths → **0 paths**: the lane never touched them.

**Adjudication (tester):** accepted-as-**base** for this lane — recorded as FAIL-on-tree but
base-attributable and **non-blocking for the cross-tree lane**. The 4-row re-pin is owned by the
**seal/release lane**; the seal map, the manifest and the seal-map rows were **not** modified or re-stamped.
Whether the staleness blocks the release cut is the front door's call (outside the lane gate). Recorded in
POK: `phase5-seal-tripwire-red-at-base` (id `5824b110-3cb1-4334-b372-d9b1c4fe85f2`) +
`phase5-seal-tripwire-stale-row-paths` (id `23d9e841-6912-4f21-9fd0-8573df44194e`).

### 2.2 G5.5 containment — exact at both shas

| | freeze `391be635c` | final HEAD `dd3ec08e0` |
|---|---|---|
| changed paths vs declared set | 30 ≡ 30 (identical sets) | 30 ≡ 30 (identical sets) |
| `comm -23` leak list | **0 bytes (EMPTY)** | **0 bytes (EMPTY)** |
| `comm -13` declared-not-changed | **0 bytes (EMPTY)** | **0 bytes (EMPTY)** |
| B11 `daemon/tools/instance_ops.py` | **0** | **0** |

### 2.3 Exact-count collection gates

10 (G5.1) · 4 (G5.2 — `test_tagged_terminal_notice_at_tagged_lane`, `_at_cas_miss_reroute`,
`_at_addressed_terminal`, `_at_boot_pass`) · 10 (G5.7) · 5 (G5.8a) · 6 (G5.8b) · 1 (P-21) · 3 (P-22, PG).

### 2.4 The gates that carry the security weight

- **G2.2** `ELIF TEXT IDENTICAL: True` and **G2.3** `_room_readable IDENTICAL: True` — the refusal surface is
  byte-unchanged from base `0f63e145d`.
- **G2.4** helper calls: repository **2**, spelled predicate **0/0** (the predicate is not re-spelled anywhere).
- **G2.12** decision gate: helper calls **4+**, `get_tree_root_id, target_iid` **1**, the old
  `get_tree_root_id, caller_instance_id` shape **0**, `active_only=False` **1**.
- **G3.4** reconcile never on an agent-facing surface → `rc=1, 0 bytes`; **G3.5** no `pins` column on
  `ChatRoomMember` → `rc=1, 0 bytes`.
- **G3.8** AST walk: **no unwrapped sync DB call** in either `_reconcile_legacy_per_tree_ari_rooms` or
  `_reattempt_system_room_index` (both `[]`).
- **G4.3** all **six** negative controls flipped (resolver removed ×3, resolver moved before the guard ×3).
- **G4.5** `KNOWN_TOOL_NAMES == 272` — confirmed by the pinned node and by an independent read.
- **G5.11** all 8 functional booleans True; `-k gc` green.

### 2.5 ensure.md Core (scoped)

| Check | Verdict | Observed |
|---|---|---|
| `concurrency_atomic_unit_test` (no sync DB on the loop / deadlock integrity) | **PASS (quarantine-adjudicated)** | raw shape 5F/94P/74S; the 5F match QUARANTINE.md row 134 (DetachedInstanceError, 2026-11-10). **Skip leg executed** with exactly those 5 quarantined nodes deselected → **exit 0 · 94 passed · 74 skipped · 5 deselected** — the expected 94P/74S exit-0 shape |
| `dev.sh --timeout-graceful-shutdown 10` | PASS | 2 hits (lines 156, 159) |
| converted-async callers awaited | PASS | all 9 call sites of `_get_system_prompt_tokens` / `_compute_context_usage` / `get_queue_stats` are awaited inside `async def` |

### 2.6 Operator-run gates — SKIPPED by instruction

`G1.5` (live pre-flight), `G1.10` (guarded-creation window on live), `G5.6` (post-promote ceremony,
front-door-owned), `G5.10` (needs an operator-supplied `$RELEASE_NOTES`). None was executed; the executed
scripts contain zero prod references.

---

## 3. A4 — the reconcile on seeded legacy data (PostgreSQL, private schema)

Harness: `ensemble_dev` @ 127.0.0.1:5432, schema `xrtest_reconcile_<ts>`, `search_path` fence,
`DROP SCHEMA CASCADE` in `finally` + `atexit`. **Trigger was the real PATH-1**
(`maybe_auto_join_tree_room(..., xrtest-caller-child, ari)` → `room join: … member_name='xrtestca'`).
**No stubs** — real `InstanceManager._ensure_system_room_unique_index`, `_reattempt_system_room_index`,
service, repo, sweeper; only call counters monkeypatched.

| # | Check | Result |
|---|---|---|
| 1 | all legacy ACTIVE rows retired (L1–L3) | True |
| 2 | global room ensured (one active `ari_room`, sentinel tree + owner) | True |
| 3 | live Ari members carried (8) | True |
| 4 | disclosure truthfulness (expected-vs-returned diff) | True — **empty** |
| 5 | working tags carried (`xrtest-t1/t2/t4`) | True |
| 6 | second run is a no-op (nothing retired/carried; persisted disclosure unchanged; DDL counters **0**) | True (run 1: index helper 1, re-attempt 1) |
| 7 | unique index present | True — `uq_chatrooms_system_kind_active … WHERE ((system_kind IS NOT NULL) AND (state = 'active'::text))` |
| 8 | GC: normal idle room purged, system room not a candidate | True (normal room `41118283-50d0-4cb9-a9c9-5e05ae6ae9b8` purged) |
| 9 | durability (persisted disclosure read back == run 1) | True |

**Disclosure truthfulness — the hard cases, verbatim:** `members_skipped` carries the two **distinct** reasons
(`missing-instance-row` for `xrtest-l1-ghost`, `terminal-instance` for `xrtest-l1-term`);
`non_ari_members_left` = `xrtest-l1-worker`; `membership_agent_id_mismatch` = `xrtest-l2-mismatch`
(membership says `ari`, instance row says `worker`); `unidentified_members_left` = `[]`;
`rooms_already_closed` = L4 with a **real** `member_count` 2 (never a hard-coded 0 — the plan's N3 rule);
`rooms_retired` member_counts 4 / 4 / 2.

**Adjudication (tester):** L4 was already closed yet its two live Ari members were still carried — the plan
confirms this is intended (`phase3-plan.md:276-287` skips only the *retire* for a non-ACTIVE room; the STEP-3
carry loop iterates `rooms_retired + rooms_already_closed`, `:374`). The carry is the AC3.19 recovery
surface, not a leak.

**Public-schema census:** `public.chatrooms` **0 → 0**; no `xrtest_*` schema remains. Note the fact: the dev
public schema holds **zero** `chatrooms` rows (the four conflicting per-tree rooms live in prod), so the
legacy-retire path was exercised only against seeded data — the prod-shaped migration is the front door's
post-promote ceremony (G5.6).

---

## 4. A3a — cross-tree delivery (wake matrix · `to:` routing · author-exclusion)

Harness: file-backed SQLite under a fenced tmp dir; real `RoomRepository` / `RoomChatService` /
`RoomDeliveryService` / `cas_instance_status_to_running` / `expand_tag_tokens` / `resolve_room_targets` /
`build_joined_room_context_message`; stubbed **only** the manager's graph-dispatch seams
(`has_live_graph_task`, `enqueue_message`, `set_injection`, `get_queue_stats`) — enumerated in the report.

| target | before | after | enqueue row | source stamp | verdict |
|---|---|---|---|---|---|
| `xrtest-b-idle` | idle | running | yes | `internal_agent:xrtest-a-child` | woken (D9) |
| `xrtest-b-waiting` | waiting_children | running | yes | same | woken (D9) |
| `xrtest-b-paused` | paused | paused | no | — | not woken |
| `xrtest-b-qpaused` | paused (question-paused meta) | paused | no | — | not woken |
| `xrtest-b-protected` | idle + PROTECT_MARKER_KEY | **running** | yes | same | **REFUTATION** |
| `xrtest-b-term` | completed | completed | no | — | never revived (proposal path) |

**REFUTATION of the brief's expectation (reported plainly):** the room delivery path does **not** consult the
`instance_ops` protection marker — `grep -c protect daemon/services/room_delivery.py` = **0**,
`daemon/tools/room.py` = **0**, `daemon/tools/instance_ops.py` = **106**. A protected idle instance is woken
and displaced like any other idle target. The frozen plan's own **B11** calls a room-surface protection
concept *new auth surface → OUT OF SCOPE* for this lane, so this is **not** a lane defect; it is a decision
for the caller (see Open questions).

**`to:` digest routing — the disclosure is accurate:** alive recipient ⇒ `digest_only`;
`last_delivered_seq` 0→0 and `last_read_seq` 0→0 (no cursor write); enqueue-call delta **0** (no injection,
no enqueue); the `to:` row (seq 10) was inside the last-3 whole-room window, and after three further posts
the window was [11,12,13] with seq 10 **out** — best-effort demonstrated, not asserted. `to:` a terminal ⇒
`parent_notice` (status unchanged); `to:` an unresolvable name ⇒ `{kind: addressed, name: xrtest-nope,
reason: unresolvable}`.

**Author-exclusion on `tag:`** holds both ways: root-a posts → delivered {a-child, b-idle}, author excluded;
a-child posts → delivered {b-idle, root-a}, author excluded.

---

## 4b. A3b — the four tagged-terminal notice sites + the D4 decision authority

Harness: file-backed SQLite under a fenced tmp dir (one DB per scenario, no cross-contamination); the REAL
`room_delivery` / `room` tool / repository / membership code exercised; stubbed **only** the manager's
graph seams (`has_live_graph_task`, `set_injection`, `enqueue_message`, `get_queue_stats` — enumerated in the
report). The resolver spy **wraps and calls the real** `_notice_target_instance_id`; every resolution value
below is the real resolver's output.

### (c) the four notice sites — author `xrtest-a-child` (tree A), target terminal in tree B

| # | Site | Code path driven | Notice present? | Notice target | Author-root targeted? | Sentinel targeted? |
|---|---|---|---|---|---|---|
| 1 | tagged lane | `room_post` → `route_post` → `_tagged_lane` terminal branch (`room_delivery.py:499`) → `_notice_target_instance_id` → `_terminal_outcome` → `_mint_proposal` + `_route_proposal_to_parent` | **YES** | **`xrtest-root-b`** | NO | NO |
| 2 | CAS-miss reroute | `_tagged_lane` lane (b) → CAS **MISS** → `_reroute_after_cas_miss` terminal branch (`:747`) → same resolver | **YES** | **`xrtest-root-b`** | NO | NO |
| 3 | addressed terminal | `room_post(addressed_to=…)` → `_addressed_lane` terminal branch (`:921`) → `_mint_proposal` + parent-target matrix | **YES** | **`xrtest-root-b`** | NO | NO |
| 4 | boot pass | `boot_deliver` boot re-derivation terminal branch (`:1498`) → resolver → `_terminal_outcome(at_boot=True)` | **YES** (durable proposal; parent deliberately not routed — pinned pair #2) | **`xrtest-root-b`** | NO | NO |
| — | **negative control** — non-terminal cross-tree target | `_tagged_lane` lane (b) → `_lane_b_enqueue` | **NO notice** (resolver never consulted: `resolver_calls == []`) | target `xrtest-b-idle` woken idle→running, enqueue source `internal_agent:xrtest-a-child` | NO | NO |

Notice row (site 1; sites 2/3 identical modulo trigger): `room_id=023e5042-…` · `target=xrtest-root-b` ·
`source=room:023e5042-…:xrtest-a-child:1:author=xrtest-a-child` · text `"[ROOM NOTICE] room=… · xrtest-a-child's
post tagged xrtest-b-term (xrtest-b-term, terminal) · seq 1"`. Durable proposal rows: sites 1/2
`kind=task_proposal member=xrtest-b-term trigger=tag_terminal`; site 3 `trigger=addressed_terminal`; site 4
`member=xrtest-b-term2 trigger=tag_terminal`. Resolver calls (real): `{xrtest-b-term → xrtest-root-b}`,
`{xrtest-b-term2 → xrtest-root-b}`; direct repo check `get_tree_root_id(B_TERM/B_TERM2/B_IDLE)=xrtest-root-b`,
`(A_CHILD)=xrtest-root-a`, `(SENTINEL)=null`.

### (d) D4 — the target's own tree root decides

| # | Caller | Outcome | Token | State change? |
|---|---|---|---|---|
| 1 | `xrtest-root-b` (target's own tree root) | **ACCEPTED** — `{"recorded": true, "decision": "approved", "member_name": "xrtest-b-idle", "proposal_seq": 1, "decision_seq": 2}` | — | **YES** (one `task_decision` row: member=xrtest-b-idle, trigger=decision, author=xrtest-root-b) |
| 2 | `xrtest-root-a` (foreign-tree Ari root) | refused | **`not-the-owner`** — "only the target member's own tree root can decide a task proposal in the system room — tasking is parent-decided" | **NO** (0 added / 0 removed) |
| 3 | `xrtest-a-child` (non-root child, foreign tree) | refused | `not-the-owner` | NO |
| 4 | `xrtest-b-idle` (the target itself, non-root) | refused | `not-the-owner` | NO |
| 5 | `xrtest-root-c` (non-Ari root, **with** an active membership row) | refused | `not-the-owner` ⚠️ not `not-a-member` | NO |
| 5b | `xrtest-root-c` (no membership row — the lane fixture's shape) | refused | **`not-a-member`** — "you are not an active member of room 2b8c3830-…" | NO |
| 6 | the sentinel id | refused | `not-the-owner` | NO |
| 7 | **control** — normal (non-system) room owned by `xrtest-root-b` | **ACCEPTED** (decision recorded) | — | YES (normal-room path unchanged) |
| 7b | control — non-owner in the normal room | refused | `not-the-owner` (owner-equality text, byte-unchanged) | NO |

**Case 5 vs 5b — the one deviation, and it is a seed artefact, not a defect.** The D4 gate is ordered
**membership → authority** (`daemon/tools/room.py:1418-1450`) and the membership predicate is *structural*
("is an active member", **no agent-id conjunct**, `daemon/repositories/room/repository.py:1064-1074`). A non-Ari
root that **holds** a membership row therefore passes the membership gate and is refused one gate later, at
**authority**, with `not-the-owner`. The lane's own R-W11 proof observes `not-a-member` because in *its*
fixture the non-Ari root has **no membership row** (`test_room_system_room_global.py:1986` asserts
`repo.get_member(global_rid, DEV_ROOT) is None`). Both shapes refuse and both change nothing; only the token
differs, because the seed differed. This is the plan's own **R10-2** disclosure restated: the Ari-only
property is enforced by the **caller-side membership gate**, not by an `agent_id` check inside the resolver.
No behaviour change, no cross-tree escalation.

**Disclosures from this leg:** the room stack resolves a recipient by **exact `member_name`** (or a
UUID-shaped `instance_id`) — there is no prefix-shortening resolver anywhere in the room path, so the
"short-id" in the brief is the 8-hex member name, not an id prefix. The notice was observed at the
`set_injection` seam with `has_live_graph_task` stubbed True (the lane proof's shape); the graphless-running
enqueue-downgrade branch was not separately exercised for the notice. Recorded in POK:
`d4-01-refusal-token-follows-roster-not-agent` (id `198e5093-376a-480b-a471-190702c6f581`).

---

## 5. A5 — the read/join/post guarantee (tool level, independent of the security leg)

Real repository/service/tool code; only the manager's graph seams stubbed.

| # | Check | Outcome |
|---|---|---|
| 1 | non-Ari refused | read → `room-not-found`; join → `RoomJoinCrossTreeError`; post → `not-a-member` |
| 2 | non-member Ari refused | read → `room-not-found`; join → unresolvable-root text; post → `not-a-member` |
| 3 | legacy room + cross-tree Ari join | refused, f-string block **byte-identical to base**; same-tree member reads/joins it (control) |
| 4 | default `room_id` omitted | member → global id for read/post/set_working_tags (+1 row); non-Ari → `default-room-not-available` ×3 with **0 rows**; non-member Ari → fail-closed (membership gate); explicit legacy cross-tree → refused; explicit legacy own-tree → allowed; explicit global non-Ari → refused |
| 5 | context block carries the id | `[TEAM ROOM] … room id: cff91223-35e8-450c-9549-39340a71be6a` |
| 6 | root member row | `member_name='xrtestro'` (8-char `short_id_member_name`), `role='child'` |
| 7 | nobody closes the system room | 4 tool callers + service-level close → `TOKEN_NOT_OWNER` / `RoomNotOwnerError`; control normal room closes |

**Mechanism note (not a defect):** the non-Ari's *join* refusal arrives through the **tree-scope** check (its
tree root ≠ sentinel), because the system room waives tree scoping only for `agent_id == "ari"` — a non-Ari
is handled as an ordinary cross-tree joiner. Fail-closed, no read leak, consistent with the T2.1 carve-out.
For a non-member Ari the *default resolver* succeeds (the default is a convenience, never a grant) and the
refusal comes from the unchanged membership gate.

---

## 6. A1 — full lane test surface (SQLite + PostgreSQL)

**659 tests · 1 failure · 0 errors · 0 timeouts · ~12 min across 18 invocations (each ≤ 5 min).**

- Pack `group_chat_room_a1a_repo_pins_unit_test`: **122/122 passed** (90.76 s) — but its **slicing proof FAILED**
  (registered 119, collected 122 → **+3, LANE-CAUSED**).
- Pack `group_chat_room_a1b_router_service_tool_pins_unit_test`: **160/160 passed** (125.34 s) — slicing proof
  FAILED (registered 161, collected 160 → **−1, LANE-CAUSED**).
- 13 unpacked SQLite files: **338 passed**, all green.
- PG leg `test_room_system_room_index_guard.py` (`-m postgres`, private scratch schema): **3/3 passed** (3.08 s).
- PG census identical before/after (`chatrooms` 0→0, scratch schemas 0→0); the other PG-mentioning files
  reference the PostgreSQL dialect in assertions only, not `@pytest.mark.postgres` → correctly SQLite-only.
- All exact-count collections matched (10 / 4 / 10 / 5 / 6 / 1 / 3).

**PACK VERDICT AT GATE TIME: a1a = FAIL · a1b = FAIL** (a pack whose slicing proof fails is not a green pack even when
every test passes). Both are lane-owned registration drift, not pre-existing staleness. **RESOLVED post-gate by the
leader-authorized re-stamp — commit `8fc146ab5`:** full pack re-runs after the edit → a1a `RESULT: PASS`,
`SLICING PROOF: OK (122 nodes collected, expected 122)` in 77.16 s; a1b `RESULT: PASS`,
`OK (160 nodes collected, expected 160)` in 123.01 s; independent `--collect-only` 122 / 160. **Both packs are now
green on their own tripwire.** The PACKS.md rows were then made internally consistent by `e3c979219` (census
parentheticals `122 … sum 122` / `160 … sum 160`; Last-run `8fc146ab5 (2026-12-05)`; Status `PASS 122/122` /
`PASS 160/160`) — the first edit had left them self-contradictory, the exact `plan-body-ledger-agreement` failure.

| Pack | Registered | Collected | Cause | Re-stamp (owner action — NOT applied, worktree read-only) |
|---|---|---|---|---|
| a1a | `EXPECTED_NODES=119` (`test/packs/group_chat_room_a1a_repo_pins_unit_test.sh:58`) | 122 | lane **added 3** nodes to `tests/unit/repositories/test_room_migration_runner_execution.py` (17→20, `TestExecutedSchemaShape`) | `119 → 122`; PACKS.md row 323: total 119→122, per-file 17→20 |
| a1b | `EXPECTED_NODES=161` (`…a1b_router_service_tool_pins_unit_test.sh:62`) | 160 | lane **removed 1** node from `tests/unit/tools/test_instance_auto_join.py` (21→20) | `161 → 160`; PACKS.md row 337: total 161→160, per-file 21→20 |

**The −1 is a DELETION, so it was checked as a coverage question — and it is legitimate.** The removed node
`test_foreign_owned_marker_skip` pinned: *a system room whose `owner_instance_id` ≠ tree root makes
`maybe_auto_join_tree_room` return `"auto-join: skipped (foreign-owned-system-room)"`*. It was removed by
lane commit `e4227ab7c` ("phase 2 — sentinel-keyed join carve-out …"), whose diff hunk carries the reason
inline: **R9-3(b) — SUPERSEDED AT PHASE 2 (T2.9)**, the foreign-owned probe, its flag and its skip reason were
deleted from the auto-join path, so the asserted string became unproducible. **The frozen plan set owns this
removal** — `phase2-plan.md:35` ("the test is superseded here (removed) and replaced by Phase 3's
reconcile-retire proofs"), `phase2-plan.md:500`/`:996`/`:1010`, `plan-overview.md:111`, `phase5-plan.md:1045`,
`phase1-plan.md:576` — and no phase may cite it as green-unmodified. **Not** a silent deletion, **not**
test-removing-to-pass.

**Residual worth recording (minor):** the auto-join "foreign-owned skip" string is gone from production
(`grep -rn 'foreign-owned-system-room' daemon/` → **0 hits**), so the behaviour is unproducible — but its
**absence is unpinned**: no test would catch a future re-introduction of a foreign-owned probe/flag. The
repository-level equivalent remains covered by
`tests/unit/repositories/test_room_repository.py::test_get_system_room_owner_conjunct_refuses_foreign_owned_marker`.
The plan's named replacement (Phase 3's reconcile-retire proofs) exercises reconcile fault survival, not the
foreign-owned skip — so the "replacement" is only a near-equivalent.

**The single red:** `tests/unit/tools/test_room_registration.py::TestAllowLists::test_ari_carries_the_category_as_the_trailing_entry`
— `allow[-1] == 'room'` vs actual `['instance_ops', 'room', 'dynamic-skill']`; deterministic 3/3 solo;
`test_room_registration.py` and `agents/ari/meta.json` are byte-identical base→HEAD, and the base
`tools.allow` tail is **already** `['guidelines','instance_read','instance_ops','room','dynamic-skill']` ⇒
**BASE-DRIFT** (the red predates the lane). **Not currently in QUARANTINE.md** — a ledger row is required
(ensure.md: pre-existing failures must be quarantined, not left to red the gate).

---

---

## 6b. A6 — the operator surface (in-process FastAPI TestClient, no daemon boot)

App built as the router tests build it (`FastAPI()` + `include_router(rooms_router/messages_router, prefix="/api")` +
`app.state.manager` / `app.state.live_hub`; `TestClient(app)`), file-backed SQLite via `make_room_engine`;
**no lifespan, no `dev.sh`, no binary, no port 8088**. Whole harness under `timeout 180`, every probe
`flush=True`, 10 s per probe.

| # | Route / shape | Status | Evidence |
|---|---|---|---|
| 1 | `GET /api/rooms` (no anchor) | **200** | system entry: `tree_root_id = owner_instance_id = 00000000-0000-0000-0000-000000000000`, `state=active`, `member_count=2`, `last_message_seq=2` — **listed, not filtered** |
| 2 | `GET /api/rooms/{system}/messages` (no `instance_id`) | **200** | `count=2`; contents `['operator-msg-1','operator-msg-2']` (operator lane) |
| 3a | `…/messages?instance_id=<non-member>` | **404** | `{"error":"room_not_found","message":"room not found for the requested scope: …"}` |
| 3b | `…/messages?instance_id=<member>` | **200** | `count=2` (control) |
| 4a | `GET /api/instances/does-not-exist-xyz/events` | **404** | `{"detail":"Instance not found: does-not-exist-xyz"}` — the baseline "no such instance" shape |
| 4b | `GET /api/instances/{system_room_id}/events` | **404** | body `{"detail":"Instance not found: {system_room_id}"}` — **same shape as 4a, but the id is a REAL room** (probe 2 proves `GET /api/rooms/{id}/messages` → 200), so the 404 cannot be "no such instance": it fires in the room branch at `await manager.get_instance(owner)` with `owner =` the sentinel → `KeyError` → 404. **Matches the disclosed reason.** |
| 4c/4d | normal-room and member-instance 200 stream controls | **SKIPPED** | `client.stream` status-only read hangs even in an isolated subprocess (`timeout 10` → RC=124); the 200 control is a long-lived SSE generator by design. Recorded, not omitted. |
| 5 | owner-anchored scope sites | **N/A (not HTTP-exposed for room-id anchors)** | no HTTP route accepts a room id as an instance anchor; the exposed scope site is `read_room_messages` with `instance_id` (3a/3b). Room-id anchoring is **tool-layer only**. |
| 6 | room-close HTTP route | **none exists** | complete route inventory (below) contains no close route; `DELETE /api/rooms/{id}` → 404 `{"detail":"Not Found"}`. Close is **tool-layer only** — and the tool-layer refusals are proven in A5 (4 callers + service-level, no state change). |

**The owner-resolution branch, quoted** — `daemon/routers/messages.py` `_resolve_sse_target` (~1002-1054):
`try: await manager.get_instance(raw_id) … except KeyError: pass` → resolve the room → `owner = room['owner_instance_id']` →
`try: await manager.get_instance(owner) … except KeyError → HTTPException(404, "Instance not found: {raw_id}")`
at ~`:1040`. For the system room `owner` is the sentinel, absent from `_known` ⇒ the disclosed 404.

**Complete route inventory** (the verifiable basis for every "no such route" claim):
`rooms.py` — `GET /api/instances/{instance_id}/rooms`, `GET /api/rooms`, `GET /api/rooms/{room_id}/messages`.
`messages.py` — `POST /api/{instance_id}/messages`, `GET /api/{instance_id}/injection`,
`GET /api/{instance_id}/messages/{message_id}`, `GET /api/{instance_id}/events` (SSE; the room-resolution
pre-branch handles room ids). **No route contains `close`.**

**Verdict: PASS.** The D7 posture is confirmed on every HTTP-exposed surface, and the limits are stated
rather than implied: a true browser web-UI check was not performed (it would need a daemon boot, forbidden
here), and the 200 event-stream control is unobtainable without a blocking read (proven: RC=124 in an
isolated subprocess).

**Process note (why A6 needed a replacement):** the first attempt hung for ~1 h on precisely this trap —
it seeded its DB (1.7 MB, 04:09:53Z) and then blocked on an event-stream read with no `run.log`, so nothing
it had already measured survived. The replacement's design fix was per-probe `flush=True` logging plus
status-only SSE probes; that is the pattern to reuse.

---

## 6c. Environment finding — a foreign, unfenced pytest session in the lane worktree

During the gate wave (04:00:34-04:04:50Z) an unidentified agent ran an **unfenced** pytest session inside
`$WT`: 13 `tests/__pycache__/*cpython-314-pytest-9.0.2.pyc` (all `tests/`-root concurrency/atomicity modules:
`test_deadlock_fix`, `test_cascade_*`, `test_observer_*`, `test_instance_metadata_atomic`,
`test_project_repository_atomic`, `test_gate_threading_serialization`, `test_finalize_job_h15`,
`test_report_lane_phase2`) plus `.pytest_cache/v/cache/{nodeids,lastfailed}`. None of those modules appears on
any worker of this gate's selection list, and `lastfailed` names `tests/e2e/test_context_injection_hybrid.py`
(no worker here was scoped to `tests/e2e`). The separating fact is the **fence signature**: every worker of
this gate carried `PYTHONDONTWRITEBYTECODE=1` + `-p no:cacheprovider` + an isolated `PYTEST_BASETEMP`; the
writer did neither. Attribution: **foreign, not any roster worker** (the writer itself is unnamed).

**Impact on this gate's evidence: none** — every pytest leg either ran twice with identical counts, on a
disjoint module set, with an isolated basetemp, or was inspected after the fact (the A2/P3-P4 verdicts were
re-executed inside the overlap window with identical results; the slowest leg was 89 s against a 120 s inner /
300 s outer cap). Consequence to carry: **a "pristine tree" witness cannot be inferred from `$WT` scratch
state** for this lane — only git-visible state (`HEAD` + porcelain) is trustworthy, and it was identical at
every re-record. Reported as anomaly `b856babb-e8c2-4825-b6f3-696d2f06d45c`.

---

---

## 7. A7 — Tier-2 dual-side `tests/unit` (HEAD `dd3ec08e0` vs git-archive base `0f63e145d`)

**Tier 2, mechanically** (`daemon/manager.py` is in the lane diff ⇒ ensure.md's core-seam prefix list). Recipe
bodies read and followed (`whole-tree-base-proven-diff`, `regression-ab-partition-run`,
`failed-digest-equality-gate`, `ab-base-leg-provisioning-artifacts`); digest verdict via the canon
`sweep_digest_verdict.sh`.

| Leg | Collected | Passed | Failed | Error | Skipped | Failing ids | Wall |
|---|---|---|---|---|---|---|---|
| HEAD `dd3ec08e0` | 31,798 | 31,430 | 234 | 21 | 113 (+1 xf) | 255 | 1,896 s |
| BASE `0f63e145d` | 31,698 | 31,029 | 411 | 42 | 216 | 453 | 1,967 s |

8 shards per leg, **identical file→shard mapping and identical command** (`timeout 1750`, `-n 8`,
`-p no:randomly --tb=short -q -rfE -p no:cacheprovider --timeout=120`, junitxml per shard); per-leg junit sums
== collected counts exactly. Measured rate 1,282 nodes/min.

**Collection proof:** HEAD 1,284 files / 31,798 nodes · BASE 1,281 / 31,698 · zero collection errors either leg.
Delta **+3 files / +100 nodes, fully explained**: 3 lane-ADDED files (`test_room_system_room_global.py`,
`test_room_system_room_index_guard.py`, `test_room_default_system_room.py`, +64 nodes) + per-file deltas on 5
lane-modified files (+16 room_membership, +3 room_migration_runner_execution, +5 room_delivery, −1
instance_auto_join, +13 spawn_room_join = +36). 64+36 = 100 ✓. No file present at base is missing at HEAD; no
silent deselects. Pre-exclusion registry checked: 0 `tests/(performance|packs|e2e)` files collected.

**FAILED-digest diff (bare ids):** digests BASE `8eec6b3eb9eb737b…` · HEAD `a376ef5a2859370…` (non-vacuous).
**COMMON 249 · BASE-only 204 · HEAD-only 6.**

- **BASE-only 204 = 100% base-leg provisioning artefacts** (the git-archive extraction lacks `.agents/`,
  `plugins/`, `frontend/` and git metadata): `.agents`-excluded census/artifact tests **117** · GITLESS
  diff/pin tests **23** · PLUGINS-excluded **20** · FRONTEND-excluded **12** · CHECKOUT-FAMILY pins **4** ·
  `.env`-provisioning **1** · LOCATION artefact **1** (`dotdot_traversal_blocked`: `daemon/tools/filesystem.py`
  and the test are byte-identical base↔HEAD). **Zero organic "lane-fixed" reds.** This direction is safe: a
  base-only red cannot be a lane regression.
- **HEAD-only 6 — every one adjudicated by execution:** **3 FLAKY** (3/3 PASS isolated, no code change —
  `TestLatency::test_the_snapshot_p95_is_under_250ms` [p95 assertion under a sibling lane's concurrent pytest],
  `test_frozen_tool_name_discovery::…zero_warnings…`, `test_pok_explicit_scope_unit::test_audit_line_names_the_read_tool`)
  · **3 deterministic but OUT-OF-LANE** (`test_snapshot_class_byte_fidelity::…` — `git diff base..head -- plugins/`
  **EMPTY**; `source_gc P11 frontend-drift` — `git diff base..head -- frontend/` **EMPTY**, drift predates the lane;
  `nest_report route-set pin` — `daemon/routers/metrics.py` **EMPTY**, the known gitless-vacuous test).

### ⇒ **NET-NEW = ∅** — the lane's seven commits introduce **zero net-new test failures** in `tests/unit`.

**The five developer-named base-red families — all CONFIRMED base-attributable by EXECUTION at base:**

| Family | HEAD | BASE | Failing ids | Class |
|---|---|---|---|---|
| F1a chart `TestPhaseDDoesNotModifySealedArtifacts` | 1F | 1F | identical id | **BASE** |
| F1b grant_pins seal classes | 1F/6P | 1F/6P | `TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale` both | **BASE** |
| F1c duty_prompts `-k seal` | 1F/4P/14desel | 1F/4P/14desel | `TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes` both | **BASE** |
| F2 room_registration ari trailing entry | 1F | 1F | identical (`'dynamic-skill' == 'room'`) | **BASE ✓ claim confirmed** |
| F3 persona-lore scan | 1F | 1F | identical (`CHANGELOG.md:35` token `empyrea`) | **BASE** |
| F4 context_messages < 3000 lines | 1F | 1F | identical (3269 < 3000) | **BASE** |
| F5 prompt_section_reference_integrity | 17F/1918P | 17F/1918P | **17-id set byte-identical** | **BASE** |

**F1 stale-row sets, verbatim:** HEAD = exactly `daemon/sources/registry.py`,
`daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md` — **NO ari path**.
BASE = **the same 4 rows, identical** — the "possibly two ari rows at base" did **not** materialise, consistent
with the lane re-pinning exactly those two rows.

**Why a lane regression cannot be hiding in the COMMON 249.** The dangerous direction would be a test red at HEAD
for a *lane* reason and red at base for an *artefact* reason (counted "common"). That is bounded three ways:
(a) **containment** — G5.5 proves the lane touched exactly the 30 declared paths (rooms/ARI/prompt/seal);
(b) **A1 ran the ENTIRE room surface explicitly** — 659 tests, 1 failure, and that one is the base-drift F2;
(c) the five families in the lane's blast radius have **byte-identical failing-id sets**. No lane-caused red is
hiding in the common set.

**Budget — BREACH, reported loudly per ensure.md:** ~115 min wall vs the ≤90 min Tier-2 advisory. Causes: (a) the
first BASE extraction missed `plugins-convention/` (not in the task's exclusion list) and fabricated ~282 reds in
shard 0 — killed and re-run clean after the corrected extraction (**this was the ONE allowed re-scope**); (b)
`tests/unit` at this base is **31.8k nodes, ~2× the Phase-5-era corpus**. ⇒ the Tier-2 budget needs re-baselining
for a 31.8k-node corpus, or the leg needs a measured-rate projection guard *before* provisioning.

**Disclosures:** the HEAD leg's `test_scheduler_deferred_mechanism_probe` read the worktree's untracked `.env` and
ran in a throwaway PG schema on `ensemble_dev` (dropped on teardown; prod untouched; ambient env per-var scrubbed);
the **g7 collection trap fired once** on a misnamed shard file (outputs discarded, families re-run clean); the F5
QUARANTINE row lists 5 ids while the current set is 17 (ledger staleness — both-sides-identical here, gate-neutral).

---

## 8. FINAL VERDICT

| Area | Verdict | One-line basis |
|---|---|---|
| A1 Full lane test surface | **PASS with 2 lane-owned items** | 659 tests · 1 base-drift red (now ledgered) · PG leg 3/3 · **both room packs FAIL on their slicing proof** (registration drift, not test failures) |
| A2 Plan gates | **PASS** | 51 lane-runnable gates: **49 PASS · 2 FAIL (base-inherited seal tripwire)** · 4 operator-run SKIPPED |
| A3a Wake / `to:` / author-exclusion | **PASS + 1 REFUTATION** | disclosed behaviour confirmed mechanically; "protected target not displaced" **refuted** — no protect concept in the room surface (plan B11: out of scope) |
| A3b Notice sites / D4 authority | **PASS** | all 4 sites → the TARGET's own tree root; foreign root refused `not-the-owner`, zero state change |
| A4 Reconcile on seeded legacy PG | **PASS 9/9** | real PATH-1 trigger, no stubs, disclosure truthful incl. the hard cases, 2nd run no-op, index present, GC discriminates |
| A5 Read/Join/Post guarantee | **PASS 7/7** | tool-level, real code, byte-identical refusal text, default resolver fails closed, system room unclosable |
| A6 Operator surface | **PASS** | anchor-less list returns the system room; SSE 404 with the **sentinel-owner** reason (distinguished from "no such instance"); no HTTP close route (complete inventory) |
| A7 Tier-2 dual-side `tests/unit` | **PASS — NET-NEW = ∅** | 31,798 vs 31,698 nodes; every red adjudicated by execution; all five families base-attributable |

### **OVERALL: PASS — the lane's functional end-to-end verification holds on the final tree `dd3ec08e0`.**

No net-new test failure. No containment leak. No cross-tree escalation. The reconcile is truthful and idempotent
on the real PostgreSQL driver. The disclosed `to:` route and the D9 cross-tree wake are accurate as written. The
**only** defects found are **test-registration** defects, not product defects:

---

## 9. ACTION NEEDED (owner)

| # | Item | Owner | Exact fix |
|---|---|---|---|
| 1 | Pack `group_chat_room_a1a_repo_pins_unit_test` slicing proof FAIL (119 ≠ 122) | **DONE — commit `8fc146ab5`** | `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh:58` → `EXPECTED_NODES=122`; PACKS.md row 323: total 119→122, per-file `test_room_migration_runner_execution.py` 17→20 · re-run PASS (122/122, 77.16 s) |
| 2 | Pack `group_chat_room_a1b_router_service_tool_pins_unit_test` slicing proof FAIL (161 ≠ 160) | **DONE — commit `8fc146ab5`** | `…a1b_router_service_tool_pins_unit_test.sh:62` → `EXPECTED_NODES=160`; PACKS.md row 337: total 161→160, per-file `test_instance_auto_join.py` 21→20 · re-run PASS (160/160, 123.01 s) |
| 3 | The 4-row seal-map staleness (`registry.py`, discord `adapter.py`, `constants.py`, `agents/leader/rule.md`) | **seal/release lane** (NOT this lane) | re-pin the 4 rows; the lane's own two ari rows are current and must NOT be re-stamped |
| 4 | F5 QUARANTINE row id-set staleness (5 listed vs 17 actual) | ledger owner | refresh the row's id set (both-sides-identical, gate-neutral) |
| 5 | `test_ari_carries_the_category_as_the_trailing_entry` base-drift | test-debt commission | pin the category's presence + its position relative to the lane-grant suffix, not the array's last element (QUARANTINE row added in this gate) |
| 6 | Auto-join "foreign-owned skip" absence is unpinned | optional follow-up | a negative test asserting the probe/flag/skip-reason stays deleted would close it (the repository-level equivalent is covered) |

---

## 10. Open questions for the orchestrator

1. **Protected targets.** My brief expected "a protected target is not displaced"; the code **displaces** it
   (`grep -c protect` on `room_delivery.py` / `room.py` = **0**; `instance_ops.py` = **106** — the marker governs
   destructive `instance_ops` acts only), and the frozen plan's **B11** calls a room-surface protection concept
   *new auth surface → OUT OF SCOPE*. **If the Emperor wants protected instances spared from a cross-tree wake,
   that is a NEW commission with a new auth surface.** Under "no" the lane ships exactly as disclosed (my
   recommendation: ship as disclosed, file the follow-up); under "yes" I will spec the negative test first so the
   new surface lands pinned.
2. **The two pack re-stamps — ANSWERED.** Authorized by the leader and applied in commit `8fc146ab5`
   (`test(packs): re-stamp room pack node counts (cross-tree Ari room lane)`); both packs re-run **green on their
   slicing proof** (122/122 · 160/160). Nothing further owed on this item.
3. **Does the 4-row seal staleness block the release cut?** Under "no" the front door records it accepted-as-base
   (the lane is clean); under "yes" the seal/release lane must re-pin before the cut. Not mine to decide.

---

## 11. Harness notes for the STAGED re-verification (keep — §8.6 discipline throughout)

- **Gate scripts:** extract each phase plan's §4 block; apply ONLY the mechanical edits (venv python, `timeout 300`
  + `--timeout=120` per pytest line, `/tmp/*` → `$TMPM/*`, delete the operator-run blocks G1.5/G1.10/G5.6/G5.10).
  Fence the whole run per-variable (`env -u POSTGRES_USER -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT
  -u POSTGRES_PASSWORD -u DATABASE_URL -u DATABASE_URL_POSTGRES -u PORT`) + `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`.
- **The `-q` + `-q` ⇒ `-qq` trap:** appending a flag list that contains `-q` to a plan line that already carries
  `-q` collapses to `-qq`, which suppresses the summary line **and** `--collect-only` node ids — five collection
  gates printed nothing until re-run with the duplicate dropped. Keep exactly one `-q`.
- **The SSE / event-stream blocking trap** (killed one A6 attempt): a `text/event-stream` body is a long-lived
  generator; a plain `client.get()` blocks forever. Use **status-code-only** probes, a per-probe bound, and
  `print(..., flush=True)` per probe so a hang cannot cost the probes that already answered. The 200 control is
  provably unobtainable without a blocking read (RC=124 in an isolated subprocess).
- **Long legs: one tool call per shard.** A single mega-call wrapping seven ~4-min shards is indistinguishable from
  a wedged worker to a 1-hour watchdog and invites the wrong remedy. (A7 was healthy the whole time.)
- **Base leg:** `git archive` extraction must include the **whole tree minus only the mandated exclusions** — a
  first pass missing `plugins-convention/` fabricated ~282 reds. Measure before extracting (105 MiB here, ≪ the
  1.5 GB abort); prove `daemon.__file__` inside the extraction; remember a gitless BASE makes git-shelling tests
  vacuous (the `nest_report` pin).
- **PG fences:** the index-guard file's own private-schema fixture (`ens_xr_guard_<hex>`, `search_path` via
  connect_args, `DROP SCHEMA CASCADE`); the reconcile harness's `xrtest_reconcile_<ts>`; never the shared
  `tests/postgres/conftest.py::pg_engine` against `ensemble_dev` (it `drop_all`s the target's public schema).
- **Witness hygiene:** a **foreign, unfenced** pytest session ran inside this worktree during the gate (§6c) —
  only **git-visible state** (`HEAD` + porcelain) is a trustworthy "pristine tree" witness here; `.pyc` and
  `.pytest_cache` in `$WT` are not.

---

## 12. ensure.md status + Improvement Notices

**Core (scoped):** changed packs — the two room packs are **FAIL on their slicing proof** (lane-owned, §9 items
1–2) with every test green · `concurrency_atomic_unit_test` **PASS (quarantine-adjudicated: skip leg exit 0,
94P/74S/5-deselected)** · `dev.sh --timeout-graceful-shutdown 10` **PASS** · converted-async callers **PASS**
(9/9 awaited inside `async def`). **Release Gate not run** — the live-daemon E2E items are the sanctioned
exception for the staged verification.

**ensure.md Improvement Notices (contradictions honoured by intent, validated my way):**
- The plan's §4 gates are **bare `python3 -m pytest … -q`** — no pack, no timeout, which contradicts ensure.md's
  "pack-mapped, never bare pytest" + dual-layer timeout. Validated as wrapped ad-hoc packs (`timeout 300` +
  `--timeout=120`, per-variable PG fence). **Suggested rewrite for the plan owners:** express each test gate as a
  pack invocation or an explicit `timeout`-wrapped command.
- `G1.5` / `G1.10` / `G5.6` **read live prod** (`.env` + `psql`) and `G5.10` needs an operator `$RELEASE_NOTES` —
  correctly operator-run; the lane-runnable set must never execute them.
- `G2.8`'s `manager.py` conjunct is **phase-boundary-relative** (`git diff HEAD`) and therefore **vacuous at the
  final tree** (0 by construction). Suggested rewrite: pin the invariant structurally instead.
- **Tier-2 budget:** ~115 min actual vs ≤90 min advisory on a 31.8k-node corpus — the advisory needs re-baselining
  or a pre-provisioning projection guard.
