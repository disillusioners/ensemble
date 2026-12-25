# Adaptive-Team Commission — Implementation Record Plan (v2)

Cycle-2 revision of v1 after adaptive-reviewer's cycle-1 verdict (REVISE). Addresses all ten required changes. Critical parts flagged `needs council` per the reviewer's rule. Anchors re-verified by re-grep at edit time (tree moves between read and edit).

---

## Part 1 — Retirement fence: expert team is manual-only

### (a) Mechanism (file anchors)
- Single home: `daemon/services/expert_team_fence.py`
  - `EXPERT_TEAM_AGENT_ID = "leader"`; `EXPERT_TEAM_REFUSAL_TOKEN = "expert-team-user-only"`.
  - `canonical_expert_agent_id(agent_id)` resolves via `daemon.registry.resolve_pure_id`; raw spelling still fences when registry unavailable.
  - `evaluate_expert_team_dispatch(manager, *, target_agent_id, caller_agent_id, caller_instance_id, action)` → `None` (allow) or typed refusal.
  - `expert_team_fence_enabled(manager)` reads managed key `expert_team_fence_enabled` (DB/ENV-ONLY, `config_path=None`, env `EXPERT_TEAM_FENCE_ENABLED`), default **ARMED** (`True`), read per dispatch, fail-closed to ARMED.
  - User-origin predicate delegates to house SSOT `daemon.tools.provenance.restart_provenance` (no second definition). Caller identity is factory-closed `current_instance_id`.
- Enforcement inside the action body (never outer wrapper):
  - `daemon/tools/instance.py` — `spawn_instance` (action `"spawn_instance"`) and `send_message` (action `"send_message"`, covers revive/inject/enqueue).
  - `daemon/tools/job_queue.py` — `job_create` (action `"job_create"`) and `job_continue` (action `"job_continue"`, target resolved from the continued job's instance agent id).
  - Refusal rendering: instance tools → `ERROR: <message>` string; job tools → `{"error": ..., "reason": <token>}`.
- F11 job-dispatch chain: `InstanceManager._inherit_provenance_window` mints an INHERITED window on the job-dispatched instance only when the job carries the daemon-minted chain and the delegating instance holds a live window. Fence consumes that inherited window (choice (b)); no exempt-by-name carve-out, no new trust source.
- **Council-ruled extension (load-bearing):** fence also covers the council seam in `daemon/tools/instance.py`:
  - `spawn_councilor` — fence call **after** the governor-only guard (`caller_agent_id != "governor"` raises) and **before** the membership check (`_check_team_membership`), `action="spawn_councilor"`, refusal through the existing typed channel mirroring `spawn_instance` (return `ERROR: <message>`).
  - `convene_council` — recommended early reject mirroring the existing symmetric membership pre-check (`_check_team_membership(caller_agent_id, "governor", ...)`), `action="convene_council"`.
  - Charter update: `daemon/services/expert_team_fence.py` module docstring "four call sites" → "plus the council seam"; `__all__` unchanged (no new public predicate).
  - Structural negative pin: enumerate every `spawn_*`/`convene_*` entry point in `daemon/tools/instance.py` and assert each references `evaluate_expert_team_dispatch`; plus refusal/allow/override-allow pins for the council seam (today: none — `tests/unit/test_expert_team_fence.py` has no council coverage).
- REST bound (disclosure sentence, live anchors only): `daemon/routers/jobs_crud.py` live enqueue site (`service.enqueue(...)` at the create_job endpoint, source from `JobCreateRequest`); `daemon/routers/messages.py:423` and `:798` hard-code `source="api"`; `daemon/tools/upgrade_journal.py:8820` `_USER_ORIGIN_EXACT = frozenset({"api"})`. **"Manual-only" = no agent-originated dispatch reaches `leader` without a live user-origin window at the tool seams — NOT total closure, and NOT unreachable to an authenticated REST principal.** Closure is a separate commission (A12 reserved-literal source default); residual routed to critical note 257488dc.

### (b) Invariants
1. Target canonicalization: only the expert root `leader` is fenced; `developer`, `sonic-coder`, `project-manager`, `worker`, etc. are never refused.
2. A dispatch proceeds iff (fence disarmed) OR (caller instance carries a LIVE direct/inherited user-origin window). Expired/missing/empty caller instance ⇒ refuse.
3. Caller identity is factory-closed `current_instance_id`; never caller-supplied; missing/empty ⇒ no window ⇒ refuse.
4. Override read per dispatch; default ARMED; read failure ⇒ ARMED (fail-closed). DB row wins over env tier.
5. Override-driven ALLOW is audited durably (see durable-audit ruling below) — never silent; `logger.warning` is secondary trace only.
6. Every refusal is audited and carries the literal token in both `token` and `message`.
7. Enforcement lives inside the action implementation; no second copy of `evaluate_expert_team_dispatch` in call sites; token appears in no prompt artifact under `agents/`.
8. F11 chain is a pointer, not authority: a chain naming an instance with no live window mints nothing; legacy job rows (no chain) mint nothing ⇒ refuse.
9. No exempt-by-name carve-out (a PM caller without a window is refused like any other non-user caller).
10. Council seam: `spawn_councilor` consults the fence after the governor-only guard and before the membership check; `convene_council` early-rejects mirroring the symmetric membership pre-check. `needs council` (auth + cross-cutting).

### (c) Durable audit ruling (council, load-bearing)
Upgrade from WARNING-only to durable via `daemon/repositories/instance_ops/repository.py` `write_audit_and_act` (Tier-1, caller owns session/transaction):
- (i) **Disarm/arm on the setting write** — `daemon/services/settings_service.py` `set_override`/`clear_override`, scoped to `expert_team_fence_enabled` only, with actor (`updated_by`) + before/after values. Ledger-write failure rolls the setting write back (fail-closed posture for the audit, not for the dispatch).
- (ii) **One row per override-driven allow** — caller agent + instance, target, provenance class, override tier (DB|ENV), reason. `metadata["expert_team_fence"]="override-allow"` stamped via a typed `ExpertTeamFenceOverrideAllow` (new dataclass in `expert_team_fence.py`, mirroring `ExpertTeamFenceRefusal`) so call sites stamp the correlation id the log line lacks. Ledger-write failure must NOT refuse a disarmed dispatch, but must log `ERROR`.
- (iii) **One row per refusal for symmetry** (same fields + provenance verdict).
- (iv) `logger.warning` remains secondary trace only. The record must never let "audited" read as "ledgered": tests assert both the WARNING line and the ledger row independently.

### (d) Verification
- GREEN (no re-seal needed):
  - `tests/unit/test_expert_team_fence.py` — nine pins + F11 chain + typed refusal + origin + (new) council-seam refusal/allow/override-allow pins.
  - `tests/test_settings_resolution.py` — `MANAGED_KEYS == 46` including `expert_team_fence_enabled`.
  - `tests/unit/agents/test_adaptive_team.py` — meta surface pins.
- Re-seal-dependent: none for Part 1 (fence lives in daemon code, not prompt artifacts).

### (e) What could break it
- A new dispatch entry point targeting `leader` without consulting the fence — bypasses the gate. `needs council` (cross-cutting + auth).
- Registry unavailable/alias drift — still fences literal `leader`, but a renamed expert root could slip unless registry stays wired.
- Provenance SSOT change or a new inheritance mechanism minting windows without a live delegating window — re-opens non-user dispatch. `needs council` (auth).
- Managed-key resolver change or truthy-but-unparseable override value — must keep fail-closed-to-ARMED.
- REST ingress residual remains unfenced by design; any change to `classify_user_origin` adding `"api"`-equivalent sources widens the hole. `needs council` (security).
- Council seam: a future `spawn_*`/`convene_*` entry point that skips the fence consult — caught by the structural negative pin.
- Durable audit: a ledger write failure must not block a disarmed dispatch (ruling (ii)) — a regression that refuses on ledger failure would invert the safety posture.

---

## Part 2 — Ari routing: commissions route to sonic-leader; handover to adaptive-leader

### (a) Mechanism (file anchors, re-verified)

**Merged (sonic mentions present):**
- `agents/ari/rule.md` — the only Ari file mentioning sonic (12 occurrences). TASK TRIAGE decision tree: project work → `sonic-leader` by default; genuinely heavy/high-complexity or a sonic handover → `leader` (expert team). Default Delegation Targets table row: project work default → `sonic-leader`. "Sonic Team (Default) — Expert Team for Genuinely Heavy Work" section at the `### Sonic Team (Default) — Expert Team for Genuinely Heavy Work` heading with the three ARI_ANCHORS pinned strings.

**Not merged (zero sonic mentions; still describe a Leader-default front door):**
- `agents/ari/soul.md` — "Project work always goes to Leader"; Mode 2 delegates to Leader.
- `agents/ari/workflow.md` — Mode 2 dispatches `job_create(agent_id="leader", ...)`; triage matrix rows say Mode 2 (→ leader).
- `agents/ari/user.md` — "Routes to Leader"; dispatching to Leader.
- `agents/ari/tools_note.md` — project operation is Mode 2 (Leader).

Per-file merged/not-merged table:

| File | sonic mentions | Status |
|------|---------------:|--------|
| `agents/ari/rule.md` | 12 | Merged (sonic default) |
| `agents/ari/soul.md` | 0 | Not merged (Leader default) |
| `agents/ari/workflow.md` | 0 | Not merged (Leader default) |
| `agents/ari/user.md` | 0 | Not merged (Leader default) |
| `agents/ari/tools_note.md` | 0 | Not merged (Leader default) |

Council ruling (adopted, not re-litigated): Part 2 reconciled `agents/ari/rule.md` only; `soul.md`, `workflow.md`, `user.md`, `tools_note.md` still describe a Leader-default front door.

### (b) Invariants (council handover contract, verbatim)
3. **On `SONIC-VERDICT: ESCALATED`, Ari forwards the HANDOVER-REPORT verbatim to adaptive-leader — never to the expert `leader` — so the adaptive team resumes warm from the recorded work-state; `leader` is manual-only (explicit user invocation only), is the target of no automated routing lane, and is mechanically reachable only from a turn carrying a live user-origin window.**

Reconciliation tiers for the remaining four files:
- **PRIMARY** `agents/ari/rule.md` — the `:121` heading `### Sonic Team (Default) — Expert Team for Genuinely Heavy Work` and the anchor "roughly 80–90% of tasks" must survive verbatim (pinned by `ARI_HEADING`/`ARI_ANCHORS` in `test/packs/sonic_agent_defs_checks.py`).
- **SECONDARY** the other `rule.md` rows (default-delegation table, triage tree).
- **TERTIARY** `soul.md`, `workflow.md`, `user.md`, `tools_note.md` — either reconciled to sonic default or disclosed with the council's sentence above.

Additional invariants:
1. Default project commission target is `sonic-leader` — **not yet true of the merged tree** until the reconciliation lands (rule.md says it; the other four files do not). `needs council` (cross-cutting).
2. `leader` is reachable from Ari only via the genuinely-heavy/high-complexity lane or a sonic handover report — never as a default.
4. Ari never spawns instances directly (`instance` tools denied); commissions go through `job_create`/`job_continue` with `watch=True` (no orphan jobs).
5. Seal/hash pins protect the routing rows as sealed artifacts; editing them requires re-sealing.

Two definitions, stated side by side (council ruling 4):
- **FENCE** = user-origin-window-gated (mechanical refusal at the tool seams).
- **ROUTING CONTRACT** = user-invoked, no automated lane routes to `leader`; on the Ari lane it is prompt-text-only. The fence is a refusal floor and does **not** enforce the routing contract. No "permitted by the fence" sentence may stand without this qualifier.

### (c) Seal/pin surfaces (all three, named)
1. `agents/.prompt-artifacts.sha256` — baseline rows for `ari/rule.md`, `ari/soul.md`, `ari/tools_note.md`, `ari/workflow.md` (`BASELINE_FILE`/`EXPECTED_BASELINE_ROWS = 225` in `test/packs/sonic_agent_defs_checks.py`).
2. `tests/test_chart_image_delivery_e2e.py` — `SEALED_SHA_BASELINES` dict, `EXPECTED_SEAL_ROWS = 35` (the two re-pinned ari rows live here).
3. `test/packs/sonic_agent_defs_checks.py` — `ARI_HEADING` and `ARI_ANCHORS` (three literal strings pinned inside the "### Sonic Team (Default) — Expert Team for Genuinely Heavy Work" region) plus `a8_ari_pins`/row counters.

Re-stamping obligation on every edited Ari artifact: regenerate the baseline file, re-stamp the test seal rows (house re-pin comment convention: prior value + brief + date), and re-check the A11 region anchors, the row counters, and `a8_ari_pins`.

### (d) Verification
- GREEN (no re-seal needed): none for Part 2 — all Part-2 verification is re-seal-dependent.
- Re-seal-dependent (after reconciliation):
  - `test/packs/sonic_agent_defs_checks.py` — `ARI_HEADING`/`ARI_ANCHORS`/`a8_ari_pins`/`EXPECTED_BASELINE_ROWS`/`EXPECTED_SEAL_ROWS`.
  - `agents/.prompt-artifacts.sha256` baseline rows for the four ari files.
  - `tests/test_chart_image_delivery_e2e.py` seal rows for the two ari files.
  - Futurer/ba seal rows (cross-agent seal discipline).
- Council's positive/negative handover pair (new pins to add):
  - `agents/ari/rule.md` must NOT contain "re-route the commission to leader"; must name `adaptive-leader` as the handover target.
  - Negative pin: NO composed Ari file names `leader` as the Mode 2 default (otherwise the next edit silently re-opens the expert-team lane Part 1 exists to protect).

### (e) What could break it
- Reconciliation drift: editing `rule.md` without re-stamping the three seal surfaces → red tests; must re-stamp deliberately.
- Leaving `workflow.md`/`soul.md`/`user.md`/`tools_note.md` on Leader-default while `rule.md` says sonic default → an implementer reading the wrong file dispatches to `leader`, defeating the fence's purpose. `needs council` (cross-cutting).
- Handover report shape change in sonic-leader breaks warm take-over in adaptive-leader.
- New specialist agents without a delegation row → Ari has no routing rule → falls through to ambiguous-scope ask.

---

## Part 3 — Three new agents' resolved tool surfaces

### (a) Mechanism (file anchors)
- `agents/adaptive-leader/meta.json`: allow `instance, filesystem, time, self, help, context, shared_meta_kv, todo, pok, nest-report, job_pause, job_resume`; deny `edit_file, write_file, image_save`; team_members `adaptive-planner, adaptive-reviewer, sonic-developer, sonic-coder, sonic-tester, sonic-reviewer, giter` (7). No category-implied backing agents (none of its categories are in `TOOL_REQUIRED_AGENTS` in `daemon/tools/_auth.py`).
- `agents/adaptive-planner/meta.json`: allow `filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`; deny `edit_file, write_file`; team_members `[]`. No category-implied backing agents.
- `agents/adaptive-reviewer/meta.json`: allow `instance, council, filesystem, time, self, help, context, todo, pok, nest-report, shared_meta_kv`; deny `edit_file, write_file`; team_members `governor` (also implied by the `council` category via `TOOL_REQUIRED_AGENTS["council"] = ["governor"]` — union, no double-authorization).
- Resolved surface computed by `daemon.tools.instance.resolve_tool_filter` against `daemon.tools._tool_registry` categories; census pins in `tests/unit/agents/test_adaptive_team.py`.

### (b) Invariants
1. adaptive-planner has **no** write/exec surface: resolved set must not contain `edit_file`, `write_file`, `bash`, `proc`. Planner writes plans only via hand-off text.
2. adaptive-reviewer resolves council tools (`convene_council`, `spawn_councilor`, `clear_councilor_errors`) and has no write/exec surface. **Corrected:** `spawn_councilor` and `clear_councilor_errors` are governor-only at runtime (`daemon/tools/instance.py` — the governor-only guard raises `ValueError` for any non-governor caller); adaptive-reviewer's usable council surface is `convene_council` / `convene_council_with_skill` only (which spawn the governor that spawns the councilors). `needs council` (auth).
3. adaptive-leader's resolved team set == exactly the 7 declared members (no implied additions); must not include `leader`, `developer`, `reviewer`, `planner`, `ari`.
4. adaptive-leader never implements directly: `edit_file`/`write_file`/`image_save` denied; implementation routes through sonic implementers.
5. Duty block byte-identical and last in each agent's canonical home, with exactly one `## Reporting Anomalies` section.
6. Loop caps stated in adaptive-leader surface: "2 review cycles" and "one governor/council round".
7. adaptive-reviewer's `council` allow implies `governor` in the effective team set; governor must remain in `team_members`.

### (c) Verification
- GREEN: `tests/unit/agents/test_adaptive_team.py` — meta parses, duty block, planner no write/exec, reviewer council tools present, leader resolved team set (7), loop caps.

### (d) What could break it
- Widening adaptive-planner's allow to include write/exec tools violates the plan-only contract. `needs council` (cross-cutting).
- Removing `governor` from adaptive-reviewer's team_members while keeping `council` in allow still implies governor via the category, but an explicit deny or a `TOOL_REQUIRED_AGENTS` edit could silently drop council capability. `needs council` (auth).
- Adding a new tier-B agent-backed category without an entry in `TOOL_REQUIRED_AGENTS` requires manual sync of allow + team_members (regression risk). `needs council` (auth + cross-cutting).
- Drift between `meta.json` team_members and the implied set — caught by `test_leader_resolved_team_set` for adaptive-leader; same discipline needed for any new adaptive agent.

---

## Cross-cutting critical parts (needs council)
- **Security/auth:** retirement fence predicate, caller-identity closure, F11 chain authority, category-implied spawn rights, REST ingress residual, durable audit ledger, council seam extension.
- **Cross-cutting behaviour:** Ari's default routing + handover path (prompt-text-only contract); adaptive-leader hard caps (2 review cycles, 1 council round); planner no-write surface; reviewer council gating; FENCE vs ROUTING CONTRACT distinction.
- **Schema/release/upgrade pipeline:** managed key `expert_team_fence_enabled` registered as DB/ENV-ONLY managed key (46 managed keys); durable audit rows in `instance_ops_audit`; any addition/removal changes the census pin and requires a ruled registry update.

---

## Verification command (lean)
```
PYTHONPATH=$PWD python -m pytest tests/unit/test_expert_team_fence.py tests/unit/agents/test_adaptive_team.py -v
```
Part 2 verification is re-seal-dependent: re-run `python3 test/packs/sonic_agent_defs_checks.py --static` after any Ari artifact edit and confirm A8 (seal + baseline) green plus the A11 region anchors.

**End turn.** Revised plan handed to adaptive-reviewer for cycle-2 review. No new council round available.