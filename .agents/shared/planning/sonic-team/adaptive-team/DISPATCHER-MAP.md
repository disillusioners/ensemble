# Dispatcher Map — adaptive-team (policy-only retirement of the expert team)

The Emperor retired the expert team (`leader`) to MANUAL-ONLY and the mechanical
gate was withdrawn; the retirement is now carried by PROMPT FILES ALONE. This map
records, for every prompt-level dispatcher of the expert team, its disposition
after the adaptive-fix/D change.

## Policy map (single truth)

- Routine project work → `sonic-leader`.
- Big/complicated project work → `adaptive-leader`.
- Expert team (`leader`) → MANUAL-ONLY, invoked ONLY when the Emperor explicitly
  names it.
- A sonic HANDOVER REPORT targets `adaptive-leader` (never the expert leader).

## ari/

- `agents/ari/rule.md` — UNTOUCHED (already correct). Carries the full map; the
  only file in Ari's set that may name "Plane" (single backing note).
- `agents/ari/soul.md` — rewritten: Mode 2 now delegates to the sonic team
  (sonic-leader routine; adaptive-leader big/complicated); expert team
  MANUAL-ONLY. Dispatch template uses `agent_id="sonic-leader"`. "Project work
  always goes to ..." now names the sonic/adaptive team. Example dispatch line
  now reads "Dispatching to: Sonic Leader". Zero "Plane" occurrences (preserved).
- `agents/ari/user.md` — "Leader coordinates..." → sonic/adaptive/expert
  breakdown; dispatch example reads "Sonic Leader".
- `agents/ari/tools_note.md` — Mode 2 delegation now names sonic-leader routine /
  adaptive-leader big-complicated / expert `leader` only when Emperor names it.
- `agents/ari/workflow.md` — verification/retry diagrams remapped to
  `sonic-leader`; `Agent: leader` notification-format examples → `sonic-leader`;
  the single EXPERT example at the watch-job discipline block kept verbatim and
  annotated manual-only. Zero "Plane" occurrences (preserved).

## jober/

- `agents/jober/rule.md` — "Default to Leader Agent" → "Default to Adaptive
  Leader Agent"; unspecified-agent default is now `adaptive-leader`, with the
  reason recorded: adaptive-leader triages at the door (small/clear → short path,
  big/complicated → plan→review) instead of the jober guessing a lane.
  Notification-format `Agent: leader` examples → `adaptive-leader`.
- `agents/jober/workflow.md` — unspecified default → `adaptive-leader` (with the
  triage reason recorded); plan/confirm wording updated.

## project-manager/

- `agents/project-manager/soul.md` — Cardinal-era identity rewritten: PM manages
  the plane/ticket record and reports; does NOT dispatch implementation work.
  "My Role vs Leader" → "My Role vs the Front Door".
- `agents/project-manager/rule.md` — Cardinal #2 rewritten: PM does NOT dispatch
  implementation work (no spawning `leader` — sonic/adaptive/expert); manages the
  plane/ticket record and reports; operational sync to `worker` retained.
  Guideline #8/#9/#10 and Open-questions wording updated; the
  `pm_leader_instances` registry key retained but marked dormant.
- `agents/project-manager/workflow.md` — Flow 5 rewritten to operational-sync-only
  (worker); leader dispatch, spawn-vs-reuse, hand-off message, and registry write
  path removed; plane/ticket management and worker sync retained.
- `agents/project-manager/tools_note.md` — spawn_instance description, "no
  spawning other agents" line, and the software-execution dispatch line rewritten
  to reflect no leader spawning.
- `agents/project-manager/meta.json` — `team_members`: dropped `leader`; admits
  only `worker`. (Expected transient state: a later commission deletes the jober;
  this tip stands alone.)

## Registry-level structural routes (PM team_members)

- Dropped `leader` from PM's `team_members`; admitted nothing (no
  adaptive-leader — PM dispatches no implementation work under the ruling).
- Retained `worker` for operational sync (plane sync).
- The `shared_meta_kv` key `"pm_leader_instances"` is NOT renamed or cleared
  (live rows); only the prose implying leader spawning was adjusted.

## sonic-* handover surfaces

- Sonic handover targets `adaptive-leader` (documented in Ari's rule.md and the
  Sonic Team section). A sonic HANDOVER REPORT never goes to the expert leader.

## Mechanical gate

- NO mechanical gate exists any more — the retirement is policy-only, carried by
  prompt files. The Emperor-named route is the front door's `job_create` path
  (`agent_id="leader"`), invoked only when the Emperor explicitly names the
  expert team.
