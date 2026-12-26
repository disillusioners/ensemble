# guideline-three-team-routing

**Status:** draft · **Feature:** the three-team routing doctrine — the **sonic** speed lane, the **adaptive** lane (planner → reviewer loop before implementing), and the **expert** team's policy-only retirement from default routing; carried by PROMPT FILES ALONE after the mechanical expert-team fence was withdrawn (ruling 2026-12-25). This guideline was written by the `sonic/three-team-bench` lane at base `26415a7e9`; the surfaces it describes (the adaptive bench, the leaders' self-edit policy, the jober's retirement) land in sibling modules of the same lane, so every claim that could not be re-derived from that base carries an inline `UNVERIFIED:` mark. · **Audience:** operator / agent / both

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

- **Routing ACTIVE (the only state).** What carries it: `agents/ari/rule.md` (the three-team rule + the "Default Delegation Targets" table), `agents/sonic-leader/rule.md` and `agents/adaptive-leader/rule.md` (the self-edit policy), the POK rows `sonic-02-complexity-routing-doctrine` and `frontdoor-01-dispatch-sonic-team-only`, and this guideline. `UNVERIFIED:` the exact heading name of the three-team rule in `agents/ari/rule.md` at the merged tip — at base `26415a7e9` the section exists but is titled `### Sonic Team (Default) — Adaptive Team for Big / Complicated Work — Expert Team Manual-Only`; "Default Delegation Targets" is verified at base.
- **Expert team RETIRED (not removed).** `leader` still exists with its resolved 23-member team; no tool is disabled and nothing is deleted — retirement is a routing fact carried by prompts. `UNVERIFIED:` the merged-tip state of the jober (see §4).
- **Inert in this state:** every mechanical refusal the withdrawn fence used to raise. A dispatch to the expert team that ignores the prompt is **not** blocked by the daemon.

## 3. EXACT enablement steps

**None.** No env key, no command, no restart requirement for the doctrine itself — it is prompt content.

What a change costs (the only "arming" that exists):

1. **A prompt edit is a DB version, not a file write.** The repo file `agents/<name>/<artifact>.md` is the live **fallback** (`daemon/loader.py`); a DB prompt version overrides it at spawn time. Runtime writes to prompt artifacts are REFUSED by `daemon/tools/prompt_artifacts.py::check_write` (via `daemon/tools/filesystem.py`).
2. **A prompt edit mints a PENDING version that needs the design owner's approval.** The state machine is `draft` → `pending_approval` → `approved` / `rejected` / `archived` (`daemon/services/prompt_state_machine.py`; `daemon/repositories/prompt_version/repository.py` owns `VALID_TRANSITIONS`). Submit is a machine lane (`prompts:submit`); **approve/reject is HUMAN-lane only** (`prompts:approve`, enforced inside the service — an internal actor cannot satisfy the human-only approval; `daemon/routers/prompts.py`). The version takes effect only after that approval.
3. **`agents/*/meta.json` changes need a daemon restart.** `AgentRegistry` is an import-time singleton: `daemon/registry.py::get_registry()` builds and discovers the `agents/` tree ONCE per process (module-global `_registry`), so a `meta.json` edit is invisible until the daemon restarts.
4. **What NOT to do:** do not hand-edit a prompt artifact in the live tree and expect it to take effect (the write is refused and the live artifact is the DB row); do not treat a repo-file edit as an applied policy change; do not assume a `meta.json` edit is live in a running daemon.

## 4. The rules that bite

- **Membership is REACH, nothing else.** `team_members` is the spawn-reach list enforced by `_check_team_membership` (`daemon/tools/_auth.py:90`, canonicalised through `resolve_pure_id`; the EFFECTIVE allow-set is `team_members` UNION the agents implied by the caller's held tool categories — `explorer`/`kb-writer` via the knowledge lane, `image-reader` via the image lane). Listing a member wires NOTHING into a workflow: it does not schedule, dispatch, or pre-approve anything. A member is reachable, not active — there is no signal that a listed member ran, because nothing ran.
- **A sonic handover is a REPORT, not a spawn.** sonic-leader's `team_members` do NOT include `adaptive-leader`: `_check_team_membership('sonic-leader','adaptive-leader')` REFUSES the spawn (verified at base — the refusal names the allowed set). The handover REPORT is addressed to the front door, whose delegation target is `adaptive-leader`; the report is what warms the adaptive team. The refusal is the membership rule working, not a defect.
- **The leaders' file tools are one category of exactly six.** `filesystem` resolves to exactly `list_directory`, `read_file`, `glob_files`, `write_file`, `grep_files`, `edit_file` (`daemon/tools/filesystem.py` — six `@tool` registrations on the one `register_tool_category("filesystem")` surface; `CATEGORY_MODULES["filesystem"]`). **Self-edit policy** (`UNVERIFIED:` at the merged tip — it is a sibling module's change; the base tree still denies `edit_file`/`write_file` to both leaders in their `tools_note.md`): **≤ 3 files AND ≤ ~150 changed lines**; **the author is never the only verifier** — a **tester child always**, plus a **reviewer pass** above 1 file OR 30 changed lines; the **write fences travel with the tool** (no `.env` / secret / credential writes, no writes into the live `releases/` tree, no upgrade scripts); and a self-edit **never runs commands** — the tests are run by the tester child.
- **The per-leader shell state is EXACTLY this.** **adaptive-leader resolves NO shell / command-execution tool** (its `tools.allow` carries no `bash` — verified at base in `agents/adaptive-leader/meta.json`). **sonic-leader's `bash` is PRE-EXISTING, read-only by rule under the FROZEN `[sonic-bash-rule-v1]`, byte-identical to before — sonic-leader can still execute commands today by the Emperor's decision** (2026-12-26, *"Sonic keep the shell."*). The base `agents/sonic-leader/tools_note.md` states the read-only discipline as total, not per-file (`git status|diff|log|show`, branch-tip and merged-diff verification, grep, file reads, and the remote state via `git ls-remote`); `agents/sonic-leader/rule.md` adds "I never run a git write". A self-edit never runs commands — the tests are run by the tester child.
- **The adaptive-leader bench is the approved 21-member list** — `adaptive-planner`, `adaptive-reviewer`, `sonic-developer`, `sonic-coder`, `sonic-tester`, `sonic-reviewer`, `giter`, `devops`, `maintenancer`, `ba`, `futurer`, `explorer`, `worker`, `wanderer`, `kb-writer`, `architect`, `approver`, `tester`, `tidier`, `governor`, `aegis`. `UNVERIFIED:` at the merged tip — the base tree (`26415a7e9`) still carries the 7-member list (`adaptive-planner`, `adaptive-reviewer`, `sonic-developer`, `sonic-coder`, `sonic-tester`, `sonic-reviewer`, `giter`); re-derive with the §5 probe.
- **The exclusion list is NOT the bench** — these agents are not bench members and not routing targets: `doc-writer`, `doc-maintainer`, `blueprinter`, the designer family (`designer`, `sketcher`, `critic`), `image-comparator`, the video family (`video-producer`, `video-capturer`, `video-editor`, `video-verifier`), `gaia`, `project-manager`, `charter`, `skill-keeper`, `kb-importer`, `experiencer` (dormant — `UNVERIFIED:` the dormancy itself; its `meta.json` carries no dormancy marker at base), `watcher`, `_mother`, `coder`, `developer`, `planner`, `reviewer`, `leader`, `ari`. Every id exists at base (verified by `agents/*/meta.json`); the merged-tip exclusion state is `UNVERIFIED:`.
- **Specialists are DIRECT JOBS, never spawned.** `aegis`, `maintenancer`, `devops`, `designer`, `video-producer` are dispatched with `job_create` — each gets its own seat in a queue (`daemon/tools/job_queue.py`) — not spawned into the leader's tree. Their real sub-teams, read from `agents/<id>/meta.json` (verified at base): **aegis** → `hacker`, `cracker`, `sweeper`, `worker`, `canary`; **maintenancer** → `explorer`, `worker`, `coder`; **devops** → `explorer`; **designer** → `worker`, `sketcher`, `critic`; **video-producer** → `video-capturer`, `video-editor`, `video-verifier`. The ruling's own example: *"for the task that only security, you use agis team as job."*
- **jober is RETIRED** — removed from the system in this lane. `UNVERIFIED:` at the merged tip (the base tree still carries `agents/jober/`, whose default target had already been re-pointed to `adaptive-leader`).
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
- Expected at the merged tip: `adaptive-leader` → the 21-member bench; `sonic-leader` → its 9 (`sonic-developer`, `sonic-coder`, `sonic-reviewer`, `sonic-tester`, `giter`, `devops`, `maintenancer`, `futurer`, `ba` — verified at base); `leader` → unchanged (retirement is policy-only; the expert team is NOT emptied); `project-manager` → its plan-only set. `UNVERIFIED:` the adaptive-leader and project-manager expectations at the merged tip (the base values are the 7-member list and `['worker']`).
- The POK rows are read with `pok_query` on the slugs `sonic-02-complexity-routing-doctrine` and `frontdoor-01-dispatch-sonic-team-only`; this guideline is read through the `guidelines` category (`guidelines_list` / `guideline_read`).
- **An unrun probe means the claims above stay `UNVERIFIED:`** — a skipped check is an open risk, not a pass. A probe that cannot run (no venv, wrong cwd, an unswept environment) certifies nothing.

## 6. Evidence discipline

**Nothing is logged at runtime** — the routing doctrine is policy-only, so there is no audit table, no journal, no refusal envelope and no log token for a routing decision. The evidence is the prompt artifacts themselves (the repo prompt files + their DB versions), plus the lane records:

- `.agents/shared/planning/sonic-team/three-team-bench/HANDOFF.md` — this lane's handoff.
- `.agents/shared/planning/sonic-team/adaptive-team/DISPATCHER-MAP.md` — the per-file dispatcher map (which prompt file dispatches which team). CITE it; never duplicate it here.
- `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md` — the adaptive lane's handoff (the policy-only retirement, the withdrawn gate, the loop's recorded terminal states).

**Nothing-happened troubleshooting path:** when a dispatch went to the wrong team, there is NO log line to grep and no refusal to read — read the prompt files and the resolved team sets (§5) instead. Absence of evidence here is the normal state, not a signal.

## 7. Rollback

Revert the lane's commits. **Zero migration, no schema delta, no data** — the doctrine is prompt content and POK rows; nothing was persisted, nothing was reserved, no table was touched. The expert team is never deleted by the retirement, so a revert restores the routing policy without restoring anything technical. Rolling back does NOT un-promote a release: a promoted release carries the already-merged prompt text, and a revert only affects the next release's payload.

## 8. First real use

**Has not happened yet** — the lane must not be relied upon until it does. The adaptive lane's recorded loop re-run (terminal state `DISPOSITIONED`, 0 open objections) is a PROMPT-LOOP exercise, not a routing exercise, and no promote happened in that pass (the live daemon cannot see `agents/adaptive-*` until a release is cut and promoted). The jober's retirement, the 21-member bench and the leaders' self-edit policy have not been exercised in a live daemon.

## 9. Status

**Status: draft** (2026-12-26). No second reader has verified this file: it is lane-written, and every claim not re-derived from the tree at base `26415a7e9` is marked `UNVERIFIED:` inline. Gaps: §2 (the three-team rule's heading name at the merged tip), §3 (the self-edit surface at the merged tip), §4 (the self-edit policy, the 21-member bench, the exclusion state, the jober's retirement), §5 (the merged-tip expected probe values) carry the marks; §1, §2 (the "Default Delegation Targets" table), §3 (the prompt state machine, the human-only approval lane, the import-time registry), §4 (the six `filesystem` tools, both leaders' shell states, the specialists' sub-teams, the exclusion ids' existence) and §6/§7/§10 are re-derived from the base tree. One house pin is now satisfied by this file: the persona-lore token scan (`tests/unit/test_persona_neutrality.py`) scans `docs/guidelines/` and is **RED at base** — 496 uncovered hits elsewhere in the scanned trees (a pre-existing condition, three guideline files among them have no entry at all). This file's two occurrences are covered by its own FILE+TOKEN allowlist entry (`docs/guidelines/guideline-three-team-routing.md` → `_LORE_EMPEROR`), so it contributes **ZERO uncovered hits** and the census is identical to base.

## 10. Source-of-truth pointers

Runbook: none — `docs/runbooks/` carries no three-team routing runbook (the prompt files + the two lane HANDOFFs are the standing docs). Planning dirs: `.agents/shared/planning/sonic-team/three-team-bench/`; `.agents/shared/planning/sonic-team/adaptive-team/`. POK slugs: `sonic-02-complexity-routing-doctrine`; `frontdoor-01-dispatch-sonic-team-only`. Primary files: `agents/ari/rule.md`; `agents/sonic-leader/rule.md`; `agents/adaptive-leader/rule.md`; `agents/adaptive-leader/meta.json`; `agents/sonic-leader/meta.json`; `agents/project-manager/meta.json`; `daemon/tools/_auth.py`.
