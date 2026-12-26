# guideline-three-team-routing

**Status:** draft · **Feature:** the three-team routing doctrine — the **sonic** speed lane, the **adaptive** lane (planner → reviewer loop before implementing), and the **expert** team's policy-only retirement from default routing; carried by PROMPT FILES ALONE after the mechanical expert-team fence was withdrawn (ruling 2026-12-25). This guideline was written by the `sonic/three-team-bench` lane at base `26415a7e9`; the merged surfaces it describes (the adaptive bench, the leaders' self-edit policy, the jober's retirement) were verified against the lane's integration tip `a9c5c5672` (pre-push), and every claim not traceable to a named sha carries an inline `UNVERIFIED:` mark. · **Audience:** operator / agent / both

## 1. Purpose & doctrine

Three teams, one routing key: **COMPLEXITY, not paths**. The design owner is named here, once: **the Emperor** — the ruling authority for this doctrine.

- **sonic** — the speed lane: routine work, most work. Its entry point is `sonic-leader`.
- **adaptive** — between sonic and the expert team: fast, but for **big / complicated** requests; it runs a **planner → reviewer loop BEFORE implementing** (hard cap 2 review cycles). Its entry point is `adaptive-leader`.
- **expert** — **RETIRED from default routing**: dispatched only when the design owner himself invokes it (`leader` is not a routing target).

A sonic **HANDOVER** (a recorded complexity verdict of `high` / `extremely-high`) re-routes to **adaptive-leader, never to the expert leader**. Nothing may silently downgrade a recorded complexity verdict: an override fills `override:` and flips `recommendation:` — it never rewrites the `complexity:` verdict.

The design owner's rulings, verbatim:

- 2026-12-25 (~20:5xZ): *"for speed, you should only use sonic team now"*.
- 2026-12-25 (~21:1xZ) — the adaptive-team direction: a new ADAPTIVE dev team between sonic and the expert team, planner → reviewer loop BEFORE implementing; once live the expert team is RETIRED from default routing, manual invoke only, on the design owner's word.
- 2026-12-25: *"Write the policy in your prompt file is good enough"* — the mechanical expert-team fence is WITHDRAWN; the retirement is **POLICY-ONLY**.
- 2026-12-26 (~02:0xZ): *"i want allow read write tool in sonic, adaptive leader. They are fast/speedy. So for some task they can do by their own for speed"* → *"No shell, they shouldn't execute command directly"*; *"should keep the sonic team like current, only add maintenancer, ba, futurer, devops read write tool. The change of sonic need smaller than adaptive"*; *"you also have guideline to use those team (maybe need some update in promptly, guideline). Example for the task that only security, you use agis team as job."*
- 2026-12-26 (~02:4xZ): *"Sonic keep the shell."* — the NO-SHELL adjudication is FINAL (see §4).

## 2. States

**Policy-only — one state, no knobs.** The doctrine lives in prompt artifacts and POK rows; there is no env key, no managed setting, no kill switch, and no daemon-side gate (the mechanical expert-team fence was withdrawn — see the 2026-12-25 ruling in §1).

- **Routing ACTIVE (the only state).** What carries it: `agents/ari/rule.md` (the three-team rule + the "Default Delegation Targets" table), `agents/sonic-leader/rule.md` and `agents/adaptive-leader/rule.md` (the self-edit policy), the POK rows `sonic-02-complexity-routing-doctrine` and `frontdoor-01-dispatch-sonic-team-only`, and this guideline. **Verified at integration tip `a9c5c5672` (pre-push)**: the rule's heading is `### The Three-Team Rule — Sonic (Default) / Adaptive (Big or Complicated) / Expert (Manual-Only)` and its "Default Delegation Targets" table routes project work to `sonic-leader` (default), `adaptive-leader` (big/complicated or a sonic handover) and `leader` (manual-only, on the ruler's word) — routing is by complexity, not paths.
- **Expert team RETIRED (not removed).** `leader` still exists with its resolved 23-member team (probe at integration tip `a9c5c5672`: 23 members, unchanged); no tool is disabled and nothing is deleted — retirement is a routing fact carried by prompts. **Verified at integration tip `a9c5c5672` (pre-push)**: `agents/jober/` is GONE (`git ls-tree refs/remotes/integration/tip agents/jober` → empty) — the jober is retired from the system, and the expert team itself is untouched.
- **Inert in this state:** every mechanical refusal the withdrawn fence used to raise. A dispatch to the expert team that ignores the prompt is **not** blocked by the daemon.

## 3. EXACT enablement steps

**None.** No env key, no command, no restart requirement for the doctrine itself — it is prompt content.

What a change costs (the only "arming" that exists):

1. **The committed file `agents/<name>/<artifact>.md` is the LIVE FALLBACK.** Per `daemon/loader.py` `resolve_prompts_from_db` (T10 overrides-only seeding): `selected_version.content` > `latest_approved.content` > `None` → the template FILE. There is NO boot-time full-seed and NO hash-guarded lazy-seed; the template file goes live with the release carrying it (the loader reloads on file change). Runtime writes to prompt artifacts are REFUSED by `daemon/tools/prompt_artifacts.py::check_write` (via `daemon/tools/filesystem.py`).
2. **A DB version exists only through `create_draft` (the prompts API).** The state machine is `draft` → `pending_approval` → `approved` / `rejected` / `archived` (`daemon/services/prompt_state_machine.py`; `daemon/repositories/prompt_version/repository.py` owns `VALID_TRANSITIONS`). Submit is a machine lane (`prompts:submit`); **approve/reject is HUMAN-lane only** (`prompts:approve`, enforced inside the service — an internal actor cannot satisfy the human-only approval; `daemon/routers/prompts.py`). The human-session-only approval lane applies to DB versions ONLY.
3. **`agents/*/meta.json` changes need a daemon restart.** `AgentRegistry` is an import-time singleton: `daemon/registry.py::get_registry()` builds and discovers the `agents/` tree ONCE per process (module-global `_registry`), so a `meta.json` edit is invisible until the daemon restarts.
4. **The live-DB SHADOW state is NOT verifiable from the tree.** For the ari, sonic-leader and adaptive-leader artifacts, any non-null `selected_version_id` or `latest_approved_version_id` shadows the file edit for that artifact. Check: `PromptVersionRepository.get_effective_rows(agent_id, "")`. This lane approved and activated NOTHING — the file edit is the only change. **DB-state claim UNVERIFIED-from-tree.**
5. **What NOT to do:** do not hand-edit a prompt artifact in the live tree and expect it to take effect (the write is refused at the tool layer; the live artifact is the DB row when one exists, else the file); do not treat a repo-file edit as an applied policy change where a DB row shadows it; do not assume a `meta.json` edit is live in a running daemon.

## 4. The rules that bite

- **Membership is REACH, nothing else.** `team_members` is the spawn-reach list enforced by `_check_team_membership` (`daemon/tools/_auth.py:90`, canonicalised through `resolve_pure_id`; the EFFECTIVE allow-set is `team_members` UNION the agents implied by the caller's held tool categories — `explorer`/`kb-writer` via the knowledge lane, `image-reader` via the image lane). Listing a member wires NOTHING into a workflow: it does not schedule, dispatch, or pre-approve anything. A member is reachable, not active — there is no signal that a listed member ran, because nothing ran. The bench states it in its own artifact at integration tip `a9c5c5672`: *"The bench members listed in `team_members` are REACH: they are spawnable, never mandatory. Membership wires nothing into any workflow — no bench member is auto-dispatched."*
- **A sonic handover is a REPORT, not a spawn.** sonic-leader's `team_members` do NOT include `adaptive-leader`: `_check_team_membership('sonic-leader','adaptive-leader')` REFUSES the spawn (verified at base AND re-verified against integration tip `a9c5c5672` — the refusal names the allowed set). The handover REPORT is addressed to the front door, whose delegation target is `adaptive-leader`; the report is what warms the adaptive team. The refusal is the membership rule working, not a defect.
- **The leaders' file tools are one category of exactly six.** `filesystem` resolves to exactly `list_directory`, `read_file`, `glob_files`, `write_file`, `grep_files`, `edit_file` (`daemon/tools/filesystem.py` — six `@tool` registrations on the one `register_tool_category("filesystem")` surface; `CATEGORY_MODULES["filesystem"]`). **Self-edit policy** — **verified at integration tip `a9c5c5672` (pre-push)**, canonical home `agents/adaptive-leader/rule.md` § "Self-edit policy (B5 — policy, not mechanism)" (with `agents/sonic-leader/rule.md` §15 as the sonic-leader copy): **≤ 3 files AND ≤ ~150 changed lines**; **the author is never the only verifier** — a `sonic-tester` child runs the targeted tests after ANY self-edit, and a reviewer pass is REQUIRED above the trivial threshold (**> 1 file OR > 30 changed lines**); the **write fences travel with the tool** (no `.env` / secret / credential writes, no writes into the live `releases/` tree, no upgrade scripts); and a self-edit **never runs commands** — the tests are run by the tester child.
- **The per-leader shell state is EXACTLY this.** **adaptive-leader resolves NO shell / command-execution tool** — its `tools.allow` at integration tip `a9c5c5672` carries no `bash`/`proc`, and its rule artifact says *"I hold NO shell — no `bash`/`proc`, ever."* **sonic-leader's `bash` is PRE-EXISTING, read-only by rule under the FROZEN `[sonic-bash-rule-v1]`, byte-identical to before — sonic-leader can still execute commands today by the Emperor's decision** (2026-12-26, *"Sonic keep the shell."*). The integration-tip row (`agents/sonic-leader/tools_note.md` at `a9c5c5672`) reads: *"READ-ONLY inspection — `git status|diff|log|show`, branch-tip and merged-diff verification, grep, file reads for dispatch context, AND the REMOTE state (`git ls-remote --heads --tags origin`). I do not write through bash: the read-only discipline is total, not per-file — bash is not among my write surface (`write_file` / `edit_file` are held for project files only under the bounded self-edit policy, rule §15)."* A self-edit never runs commands — the tests are run by the tester child.
- **The adaptive-leader bench is the approved 21-member list** — `adaptive-planner`, `adaptive-reviewer`, `sonic-developer`, `sonic-coder`, `sonic-tester`, `sonic-reviewer`, `giter`, `devops`, `maintenancer`, `ba`, `futurer`, `explorer`, `worker`, `wanderer`, `kb-writer`, `architect`, `approver`, `tester`, `tidier`, `governor`, `aegis`. **Verified at integration tip `a9c5c5672` (pre-push)**: `agents/adaptive-leader/meta.json` carries exactly those 21 names, and the §5 probe against that tip resolved them all (the base tree carried only 7).
- **The exclusion list is NOT the bench** — these ids are not adaptive-leader bench members, and none of them is a routing target for PROJECT work (the front door routes project work sonic → adaptive → expert-manual): `doc-writer`, `doc-maintainer`, `blueprinter`, the designer family (`designer`, `sketcher`, `critic`), `image-comparator`, the video family (`video-producer`, `video-capturer`, `video-editor`, `video-verifier`), `gaia`, `project-manager`, `charter`, `skill-keeper`, `kb-importer`, `experiencer` (dormant — `UNVERIFIED:` the dormancy itself; its `meta.json` carries no dormancy marker), `watcher`, `_mother`, `coder`, `developer`, `planner`, `reviewer`, `leader`, `ari`. **Verified at integration tip `a9c5c5672`**: the bench is exactly the 21 names above and NONE of these ids is in it. (Some of them ARE front-door targets for their OWN domain, never for project work — `gaia` for machine infrastructure and `project-manager` for PM operations, per the ari "Default Delegation Targets" table at that tip; the five specialist roots below are dispatched as JOBS.)
- **Specialists are DIRECT JOBS, never spawned.** `aegis`, `maintenancer`, `devops`, `designer`, `video-producer` are dispatched with `job_create` — each gets its own seat in a queue (`daemon/tools/job_queue.py`) — not spawned into the leader's tree. Their real sub-teams, read from `agents/<id>/meta.json` (verified at base and re-verified at integration tip `a9c5c5672`): **aegis** → `hacker`, `cracker`, `sweeper`, `worker`, `canary`; **maintenancer** → `explorer`, `worker`, `coder`; **devops** → `explorer`; **designer** → `worker`, `sketcher`, `critic`; **video-producer** → `video-capturer`, `video-editor`, `video-verifier`. The front door's own table (integration tip `a9c5c5672`) says it plainly: *"The five specialist roots above are ROOTS with their own sub-teams — I dispatch each one with `job_create(agent_id=..., message="...", watch=True)`; I never spawn them myself."* The ruling's own example: *"for the task that only security, you use agis team as job."*
- **jober is RETIRED** — removed from the system in this lane. **Verified at integration tip `a9c5c5672` (pre-push)**: `agents/jober/` no longer exists in the merged tree (`git ls-tree refs/remotes/integration/tip agents/jober` → empty). The base tree (`26415a7e9`) still carries it, with its default target already re-pointed to `adaptive-leader`.
- **A wrong-team dispatch leaves NO trace.** There is no refusal envelope, no audit row, and no log line for a routing mistake (§6) — the only signal is the prompt files themselves.

## 5. Verification & probe

The RESOLVED-surface recipe (scrub the env, prove the import path, then read the resolved team sets):

```
cd <tree>
RUN="env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL -u ENSEMBLE_DATA_DIR ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD <venv>/bin/python"
$RUN -c "import daemon; print(daemon.__file__)"
$RUN -c "from daemon.registry import get_registry; r=get_registry(); [print(i, sorted(r.get_resolved(i).team_members)) for i in ('sonic-leader','adaptive-leader','leader','project-manager')]"
$RUN -c "from daemon.tools._auth import _check_team_membership; print(_check_team_membership('sonic-leader','adaptive-leader'))"
```

- `daemon.__file__` MUST print the probed tree's own path — a probe that imports another tree's `daemon` proves nothing about this one.
- The per-variable `env -u` scrub is load-bearing: `env -u POSTGRES_*` is a silent NO-OP (bash does not glob env names), so an ambient `POSTGRES_DB` stays visible.
- **Measured at integration tip `a9c5c5672` (pre-push)** — the probe above was RUN for real against that tip (a small export: `git archive refs/remotes/integration/tip agents daemon | tar -x -C <scratch>/tip-export`, then the same `RUN` with `PYTHONPATH=<scratch>/tip-export`; the export was deleted afterwards): `adaptive-leader` → the 21-member bench; `sonic-leader` → its 9 (`sonic-developer`, `sonic-coder`, `sonic-reviewer`, `sonic-tester`, `giter`, `devops`, `maintenancer`, `futurer`, `ba`); `leader` → unchanged at 23 (retirement is policy-only; the expert team is NOT emptied); `project-manager` → `['worker']`, and its charter at that tip is **plan-only** (*"PM does NOT dispatch implementation work."* — the front door routes implementation: routine → sonic-leader, big/complicated → adaptive-leader, expert only on the ruler's word). The probe also re-confirmed the membership refusal: `_check_team_membership('sonic-leader','adaptive-leader')` → REFUSED, `_check_team_membership('adaptive-leader','sonic-developer')` → permitted. The base tree's 7-member adaptive bench is superseded by the merged 21.
- The POK rows are read with `pok_query` on the slugs `sonic-02-complexity-routing-doctrine` and `frontdoor-01-dispatch-sonic-team-only`; this guideline is read through the `guidelines` category (`guidelines_list` / `guideline_read`).
- **An unrun probe means the claims above stay `UNVERIFIED:`** — a skipped check is an open risk, not a pass. A probe that cannot run (no venv, wrong cwd, an unswept environment) certifies nothing.


## 5a. Resolved tool surface (base → tip)

Measured from `proof-base.txt` / `proof-tip.txt` (read-only proof artifacts; this fix does not change tool resolution).

**sonic-leader** — base 46 → tip 48 (+`edit_file`, +`write_file`; `bash` in both):

```
base: access_memory, bash, experience, explain_image, explore, get_instance_info, glob_files, grep_files, guideline_read, guidelines_list, image_get, image_list, inner_soul, job_pause, job_resume, list_context, list_directory, list_instances, mid_flight_report, pause_instance, pok_census, pok_curate, pok_gate_answer, pok_query, pok_reslug, pok_upsert, read_context, read_file, report_anomaly, resume_instance, room_close, room_create, room_post, room_read, room_rejoin, room_set_working_tags, room_task_decision, send_message, set_instance_tunable, shared_meta_kv, spawn_instance, subtree_messages, subtree_status, terminate_instance, time, tool_help
tip:  access_memory, bash, edit_file, experience, explain_image, explore, get_instance_info, glob_files, grep_files, guideline_read, guidelines_list, image_get, image_list, inner_soul, job_pause, job_resume, list_context, list_directory, list_instances, mid_flight_report, pause_instance, pok_census, pok_curate, pok_gate_answer, pok_query, pok_reslug, pok_upsert, read_context, read_file, report_anomaly, resume_instance, room_close, room_create, room_post, room_read, room_rejoin, room_set_working_tags, room_task_decision, send_message, set_instance_tunable, shared_meta_kv, spawn_instance, subtree_messages, subtree_status, terminate_instance, time, tool_help, write_file
```

shell/exec: `bash` (pre-existing, read-only by the FROZEN rule) in both — sonic-leader can still execute commands today.

**adaptive-leader** — base 41 → tip 45 (+`edit_file`, +`experience`, +`explore`, +`write_file`; no shell in both):

```
base: access_memory, get_instance_info, glob_files, grep_files, inner_soul, job_pause, job_resume, list_context, list_directory, list_instances, pause_instance, pok_census, pok_curate, pok_gate_answer, pok_query, pok_reslug, pok_upsert, read_context, read_file, report_anomaly, resume_instance, send_message, set_instance_tunable, shared_meta_kv, spawn_instance, subtree_messages, subtree_status, terminate_instance, time, todo_clear, todo_graph_add_edge, todo_graph_add_subtask, todo_graph_create, todo_graph_remove_edge, todo_graph_remove_subtask, todo_graph_update, todo_graph_update_subtask, todo_list_create, todo_list_update, todo_view, tool_help
tip:  access_memory, edit_file, experience, explore, get_instance_info, glob_files, grep_files, inner_soul, job_pause, job_resume, list_context, list_directory, list_instances, pause_instance, pok_census, pok_curate, pok_gate_answer, pok_query, pok_reslug, pok_upsert, read_context, read_file, report_anomaly, resume_instance, send_message, set_instance_tunable, shared_meta_kv, spawn_instance, subtree_messages, subtree_status, terminate_instance, time, todo_clear, todo_graph_add_edge, todo_graph_add_subtask, todo_graph_create, todo_graph_remove_edge, todo_graph_remove_subtask, todo_graph_update, todo_graph_update_subtask, todo_list_create, todo_list_update, todo_view, tool_help, write_file
```

shell/exec: none in both — adaptive-leader resolves no shell.


## 6. Evidence discipline

**Nothing is logged at runtime** — the routing doctrine is policy-only, so there is no audit table, no journal, no refusal envelope and no log token for a routing decision. The evidence is the prompt artifacts themselves (the repo prompt files + their DB versions), plus the lane records:

- `.agents/shared/planning/sonic-team/three-team-bench/HANDOFF.md` — this lane's handoff.
- `.agents/shared/planning/sonic-team/adaptive-team/DISPATCHER-MAP.md` — the per-file dispatcher map (which prompt file dispatches which team). CITE it; never duplicate it here.
- `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md` — the adaptive lane's handoff (the policy-only retirement, the withdrawn gate, the loop's recorded terminal states).

**Nothing-happened troubleshooting path:** when a dispatch went to the wrong team, there is NO log line to grep and no refusal to read — read the prompt files and the resolved team sets (§5) instead. Absence of evidence here is the normal state, not a signal.

## 7. Rollback

Revert the lane's commits. **Zero migration, no schema delta, no data** — the doctrine is prompt content and POK rows; nothing was persisted, nothing was reserved, no table was touched. The expert team is never deleted by the retirement, so a revert restores the routing policy without restoring anything technical. Rolling back does NOT un-promote a release: a promoted release carries the already-merged prompt text, and a revert only affects the next release's payload.

## 8. First real use

**Has not happened yet** — the lane must not be relied upon until it does. The adaptive lane's recorded loop re-run (terminal state `DISPOSITIONED`, 0 open objections) is a PROMPT-LOOP exercise, not a routing exercise, and no promote happened in that pass (the live daemon cannot see `agents/adaptive-*` until a release is cut and promoted). The jober's retirement, the 21-member bench and the leaders' self-edit policy have not been exercised in a live daemon, and the lane's merged tip (`a9c5c5672`) is not promoted.

## 9. Status

**Status: draft** (2026-12-26). No second reader has verified this file: it is lane-written, and every claim not re-derived from a tree is marked `UNVERIFIED:` inline. **Verified at base `26415a7e9`** (this branch's tree): the six `filesystem` tools, both leaders' shell states as shipped at base, the specialists' sub-teams, the exclusion ids' existence, the prompt state machine + human-only approval lane, the import-time registry, the "Default Delegation Targets" table, and the POK rows. **Verified at integration tip `a9c5c5672` (pre-push)** — by reading that ref and by RUNNING the §5 probe against an export of it: the three-team rule's heading (`### The Three-Team Rule — Sonic (Default) / Adaptive (Big or Complicated) / Expert (Manual-Only)`), the adaptive-leader 21-member bench, the leaders' self-edit policy and write fences, the integration-tip `bash`/`filesystem` rows, the jober's retirement (`agents/jober/` empty), PM's plan-only charter with `team_members` `['worker']`, the unchanged 23-member expert team, and the membership refusal. **Still `UNVERIFIED:`** — the `experiencer` dormancy marker (no marker in its `meta.json`); the live-DB SHADOW state for the ari, sonic-leader and adaptive-leader artifacts (whether a non-null `selected_version_id` or `latest_approved_version_id` row shadows the file edit — check `PromptVersionRepository.get_effective_rows(agent_id, "")`; nothing approved or activated by this lane); everything else in this file is now traceable to a named sha. One house pin is now satisfied by this file: the persona-lore token scan (`tests/unit/test_persona_neutrality.py`) scans `docs/guidelines/` and is **RED at base** — 496 uncovered hits elsewhere in the scanned trees (a pre-existing condition, three guideline files among them have no entry at all). This file's two occurrences are covered by its own FILE+TOKEN allowlist entry (`docs/guidelines/guideline-three-team-routing.md` → `_LORE_EMPEROR`), so it contributes **ZERO uncovered hits** and the census is identical to base.

## 10. Source-of-truth pointers

Runbook: none — `docs/runbooks/` carries no three-team routing runbook (the prompt files + the two lane HANDOFFs are the standing docs). Planning dirs: `.agents/shared/planning/sonic-team/three-team-bench/`; `.agents/shared/planning/sonic-team/adaptive-team/`. POK slugs: `sonic-02-complexity-routing-doctrine`; `frontdoor-01-dispatch-sonic-team-only`. Primary files: `agents/ari/rule.md`; `agents/sonic-leader/rule.md`; `agents/adaptive-leader/rule.md`; `agents/adaptive-leader/meta.json`; `agents/sonic-leader/meta.json`; `agents/project-manager/meta.json`; `daemon/tools/_auth.py`.
