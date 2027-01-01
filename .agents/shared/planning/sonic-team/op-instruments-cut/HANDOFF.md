# HANDOFF — op-instruments-cut (sonic-team, FROZEN [sonic-handoff-v2])

task `op-instruments-cut` · project agents-ensemble (83da04de) · base `c55cf0ef0a839e23413cc431a32ebbbf2d677398` (= `origin/latest` at cut-open, the v0.33.7 source) · release tip `f8cfad0fb080db203666f080464cc8b8577081bf` on `feature/op-instruments-cut` · **STAGE ONLY — NO promote.**

## Files touched across modules

**Module A — `schedule-condition-edit`** (branch `feature/op-instruments-schedule`, tip `3a806ee23d`; rev-0 `0c1ec4c3e` + `f538918cd`, rev-1 `3a806ee23d`) — 10 files:
- `daemon/models/schedule.py` — first-class `condition` on `ScheduleUpdate`.
- `daemon/services/scheduling_service.py` — `ScheduleUpdatePayload.condition`; `_update_verb` learns `VERB_CONDITION_EDIT`; the service's condition channel + tier/re-arm receipt fields; `ScheduleDetail.priority` + the projector.
- `daemon/tools/scheduling.py` — `TaskScheduleUpdateInput.condition`/`clear_condition`; the tool's signature, payload build and `_full_doc_`.
- `daemon/routers/schedules.py` — the REST first-class `condition` field, its precedence, the typed 400, and the REST re-arm.
- `tests/unit/tools/test_tool_full_doc_scheduling.py`, `tests/unit/tools/fixtures/tool_full_doc_scheduling_base.json` — the frozen `_full_doc_` pin, re-pointed in the same commit.
- `tests/unit/tools/fixtures/module_level_inputs_a_base.json` — OUT-OF-SET re-point (the frozen agent-visible OpenAI payload of the changed tool); adjudicated and accepted.
- `tests/unit/test_schedule_condition_edit.py` — NEW, 54 acceptance nodes.
- `test/packs/schedule_condition_edit_unit_test.sh` — NEW, 137 nodes.
- `.agents/tester/PACKS.md` — Module A owns this file.

**Module B — `ari-metrics-read-grant`** (branch `feature/op-instruments-metrics`, tip `2962e1069`; `f1803c6c6` + `675109502` + `2962e1069`) — 22 files:
- `agents/ari/meta.json` — LAYER 1: `tools.allow` gains `metrics-read` (46 → 47).
- `agents/ari/tools_note.md` + `agents/.prompt-artifacts.sha256` — the new section; the baseline re-stamped in the SAME commit (exactly one row moved).
- `daemon/tools/metrics_read.py` — LAYER 2: `METRICS_AUTHORIZED_AGENTS` gains `ari`; the module docstring, the `CATEGORY_DOC` read-broad sentence and all SIX refusal strings name the four-agent audience.
- `daemon/tools/_tool_registry.py` — the entry commentary + SAME-PR provenance prose (guard meaning kept; the category set and its count UNCHANGED).
- `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` — regenerated.
- Pins re-pointed in the same commit: `tests/unit/test_metrics_read_registration.py`, `tests/unit/metrics/test_metrics_read_tools.py`, `tests/unit/metrics/test_metrics_read_docs_surface.py`, `tests/unit/tools/test_guidelines_registration.py`, `tests/unit/tools/test_room_registration.py`, `tests/unit/test_board_registration.py`, `tests/unit/test_memoir_registration.py`, `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/test_kv_ambient_tool_gate.py`, `tests/unit/tools/test_disk_watchdog_registration.py`, `tests/unit/tools/test_prompt_reload_pins.py`, `tests/integration/test_maintenancer_spawn_resolves_tools.py`, `tests/integration/test_service_tool_flag_off_byte_identical.py`, `test/packs/metrics_read_unit_test.sh`, `test/packs/metrics_read_mutation_matrix_test.py`.
- `tests/unit/agents/test_ari_metrics_read_resolved_surface.py` — NEW, the resolved-surface discriminator.

**Release lane (mine)** — 5 files: `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` (the four version sites, 0.33.7 → 0.33.11) and `CHANGELOG.md` (the v0.33.11 entry).

**Union: 37 files** (+ this HANDOFF).

## What changed

**Item 1 — a schedule's CONDITION became a first-class, agent-visible, settable/changeable/clearable channel.** Before this cut the create path had a condition and every update path did not: `ScheduleUpdatePayload`, `TaskScheduleUpdateInput` and `ScheduleUpdate` carried none, so the agent tool could neither set nor clear a gate and the REST surface carried one only invisibly inside the free-form `config` blob (absent from the OpenAPI schema the front door reads). All three surfaces now carry it, routed into ONE validation path (`_validate_condition_shape` → the frozen `schedule_condition.parse_condition`); no second validator was written. Three states are told apart by `model_fields_set` (pydantic v2), never by the value: OMITTED leaves the stored condition unchanged, EXPLICIT NULL clears it, a mapping replaces it. The agent tool's channel is `condition` + an explicit `clear_condition` boolean, because the tool-call layer hands the function every defaulted field, making an omitted condition and an explicit null indistinguishable at that boundary — the tool controls `model_fields_set` itself. The REST surface gains a first-class field that wins over the legacy `config["condition"]` blob and produces the same typed 400 with the same `condition_*` code.

**The fence follows the field.** `_update_verb` now returns `VERB_CONDITION_EDIT` when the payload carries a condition, including an explicit clear; without that the agent tool would have been fenced as the looser `VERB_UPDATE` family and become a hole around the REST path's `SYSTEM_SCHEDULE_CONDITION_EDIT` refusal.

**The receipt names the tier and carries the re-arm outcome.** An agent-owned write is receipted as *"row — DB-authoritative, agent-owned"*; a system-owned write is refused with the typed code and the refusal names the owning spec tier (*"condition is derived — the registry spec owns it; the boot seeder repairs this value"*). The re-arm outcome is one of four distinct states — `rebuilt_and_started`, `not_rearmed_paused`, `rearm_failed`, `not_applicable` — because `armed` is a DERIVED flag (`is_armed(enabled, status)`) and `armed=true` does not mean the running adapter holds the new condition. No stored `armed` field was added or preserved.

**The REST surface now RE-ARMS what it writes.** `SchedulerAdapter` parses the condition once at construction and never re-reads it at fire time, and the REST PUT wrote the row directly — so a REST condition write produced a row that reads new while the running gate still enforced the old condition. The route now evicts before the write and rebuilds + registers + starts after it, using the same helpers the service uses; the re-arm runs only for condition-carrying requests, and failures are reported, never fatal.

**`priority` became visible.** The write path could set `config["priority"]` while the projection could never show it; the detail model and the projector now carry it (one line each), guarded by `type(...) is int` so a malformed free-form config write cannot 500 the list.

**Item 2 — the front door can now read the house's own operating metrics.** `metrics-read` is privileged and its audience was `{maintenancer, devops, wanderer}`. BOTH gates were opened — the category allow-list (`agents/ari/meta.json`) and the in-body agent gate (`METRICS_AUTHORIZED_AGENTS`) — each now exactly `{maintenancer, devops, wanderer, ari}`; a grant that opened only one layer would have left every tool body still refusing. This is a holder change, not a category change: `PRIVILEGED_TOOL_CATEGORIES` keeps its membership and count, and `.agents/shared/metrics/tool-categories.json` is untouched. `maintenance:read` still does not authorize it.

**Integration-level effect:** the two items are one operator need in two halves — Item 1 makes the gate SETTABLE, Item 2 makes the value the gate reads VISIBLE — and the commission now creates the FIRST agent-owned condition in the house (3 of 132 rows carry a condition and all 3 are system-owned; the 129 agent-owned rows carry none).

## What is UNTESTED

- **No live-daemon / live-DB end-to-end fire.** Every leg is hermetic under the stage-only fence. The re-arm legs assert that the adapter **rebuild was invoked with the new config** (the fake registry records it); they do **not** run a real `SchedulerAdapter` tick against a real provider.
- **The live `ari` does not see Item 2's docs.** The repo-side `agents/ari/tools_note.md` lands here, but the running daemon serves the **DB-versioned** artifact. The live change needs the **prompt-versioning state machine's HUMAN-SESSION-ONLY approval lane** (`daemon/routers/prompts.py` returns 403 `HUMAN_LANE_REQUIRED`; contract `agent-prompt-versioning`). **This cut did NOT do that and the live agent must not be claimed to see it.**
- **`meta.json` changes are invisible until a daemon restart** (the agent registry is an import-time singleton with no in-process reload) — so the granted category does not reach a live `ari` until then.
- **The REST post-re-arm row re-read can observe the adapter status `starting` rather than `running`** — the same raciness the service's MA-2 re-read has; it is not asserted deterministically.
- **The REST re-arm's behaviour against a REAL adapter is unexercised** — the legs use a fake registry.
- **The metrics rows Module A re-pointed in `PACKS.md` were NOT re-run by Module A** (no run evidence claimed for them); the packs themselves PASS on the merged tree.
- **The value the gate reads is still not embedded in the schedule projection** — by ruling that is Item 2's readout path, not a projection field (see Known risks).
- **No leg asserts that a condition over `ensemble_workers_busy` actually REFUSES a fire.** The gauge is structurally zero (see Known risks), so a behavioural "the gate closed" leg is not constructible today; the legs prove the CHANNEL (set / change / clear / refuse-on-a-system-row / survive-the-seeder), not that a threshold over this metric bites.
- **Integration seam: the two modules never touched each other's files**, so the only cross-module surface is the shared `PACKS.md` (owned by Module A, which re-pointed Module B's three stale rows in the same commit) and the shared `agents/.prompt-artifacts.sha256` seal (re-stamped in the same commit as the `tools_note` edit, exactly one row moved). Both were verified on the MERGED tree, not per module.
- **Integration seam: the version-bump files** (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`) are bumped once by the release lane, not per module; the four-site agreement and the `test_health_check` version assertion were verified on the release tip.

## Known risks

- **THE TWO-CLASS AUTHORITY ANSWER (the thing that must not be lost in a summary).** **AGENT-OWNED rows (no `system_key`): the DB tier is authoritative** — `source_configs.config` jsonb at `config->'condition'`; the boot seeder never adopts them (`find_system_row` requires the row's `config["system_key"]` AND the protection flag), so `expected_config()` is never applied and a tool-written condition **survives a boot cycle**. **SYSTEM rows (a `system_key` is present): the CODE-CONSTANT tier is authoritative** — the system-schedule registry puts `condition` INSIDE `expected_config()` (the drift contract) and the seeder detects and **repairs** a divergent stored value back to the constant **at every boot** (`threshold_keys=()` ⇒ no env tier, no settings tier, no config.yaml tier). A tool write there would be erased by the next boot, so the tool refuses with the typed code and the row is unchanged. **WRITE TIER == READ TIER for agent rows** — the projection reads the DB (`condition=config.get("condition")`, the summary at the same projector), and that is pinned.
- **THERE IS NO LEGITIMATE DE-SEED PATH.** A row is system iff `system_owned is True` **or** `config["system_key"]` is non-empty (two independent markers, either suffices); `system_key` is reserved for daemon-internal writers and an incoming one is refused (403 `SYSTEM_KEY_RESERVED`); `system_owned` is a creation-time column, not a caller-writable key; **no de-seed / release / adopt verb exists anywhere in the daemon**; and a **cancelled** system row still carries its key and is still protected. ⇒ **No tool can make a system row operator-owned** without a NEW mechanism (a release verb clearing BOTH markers, plus a seeder that stops re-asserting the row), which does not exist and would be a separate Emperor-gated cut. **The tool therefore CANNOT be the path for an order against a system-owned row.**
- **THE RE-ARM REQUIREMENT AND THE REST-PATH HAZARD.** `SchedulerAdapter` captures the condition **at construction** (`daemon/sources/adapters/scheduler.py`) and never re-reads it at fire time, so "the row was written" and "the running adapter enforces the new condition" are DIFFERENT facts. The REST route now re-arms (evict → write → rebuild/register/start) — **that is a deliberate change to the runtime behaviour of a condition-carrying REST PUT**: such a write becomes effective immediately instead of at the next boot. A PUT carrying no condition is untouched, and the B1 promotion guard and every existing REST pin still hold.
- **THE ARM-TIME-SNAPSHOT FACT.** `armed` is DERIVED (`is_armed(enabled, status)`), not stored; `armed=true` says the row is enabled, NOT that the running adapter holds the new condition. The receipt's four re-arm states are the honest signal; "exists != fired != is current" survives — the field NAME does not.
- **THE TWO LANDMINES, RE-POINTED NOT DELETED.** (1) The literal-name probe (which proves the category gate is bypassable in the lab, and therefore that the in-body gate is load-bearing) was built with `agent_id="ari"` — the agent this cut grants — so it would have asserted a refusal against a HOLDER and lied RED; it was re-pointed to a genuinely outside agent (`coder`), meaning intact. (2) The docs surface carried a three-holder set, a *"three non-ari agents"* sentence (now false) and a *"three tools_notes only"* baseline claim; the sentence was rewritten so it stays TRUE (the READ surface is broad and now includes `ari`, the ALERT side stays narrow), the pinned asymmetry marker was KEPT, the holder set became four, `ari` moved out of the blind-agent loop into the holder set that asserts the POSITIVE counterpart, and the baseline claim became four. **Every pin was re-pointed in the SAME commit as the grant; no pin was weakened to make the change land.**
- **THE METRIC'S PARTIAL, PROCESS-LOCAL RANGE.** `ensemble_workers_busy` is `kind="gauge"`, `verdict="PARTIAL"`, `durability="process"`, `seam="daemon/tools/instance_read.py"` — it counts **worker-pool workers holding tasks** and does NOT see chat-busyness (which is why a sweep fired with agent instances in flight). A threshold on it has effective range ONLY over that family, the family is graded PARTIAL, and the gauge is process-local (it does not survive a restart). **The right shape of a gate is one whose value the operator can SEE MOVE, and the readout path is Item 2's metrics surface** — embedding the evaluated value + resolved series + a last-evaluated timestamp in the schedule projection is a SEPARATE cut (it makes the schedule projection read the metrics provider, touching the surface Item 2 re-points) and is deliberately NOT built here.
- **THE GATE'S METRIC IS CURRENTLY STRUCTURALLY ZERO — the channel is settable, but a gate on THIS metric cannot refuse today.** Independently VERIFIED on the merged tree: `daemon/services/metrics_query/wiring/w2.py:639-650` — `_busy_count(pool)` iterates `pool._workers` and tests `getattr(worker, "_current_task_id", None)`, but `_current_task_id` is defined on **`TaskHeartbeat`** (`daemon/services/worker_pool.py:94`, set at `:109`) and **NOT** on the `Worker` class ⇒ the attribute is always absent ⇒ the gauge reads **0** ⇒ a condition on `ensemble_workers_busy` (`lt 1`, `lt 3`, …) is **structurally always true** and **cannot refuse at any threshold**. **This is ANOTHER LANE'S FILE SET** (`daemon/services/worker_pool.py`, `daemon/services/metrics_query/wiring/w2.py`, `daemon/tools/instance_read.py` — a live `busy-attr` / `busy-pins` lane in the nest owns it) and is **NOT** fixed by this cut; the three files are untouched here. **What this cut delivers is the CHANNEL, not a working gate on this metric:** the condition becomes settable, changeable and clearable, the tier is named, and the re-arm is reported — but until the gauge is bound, a threshold over `ensemble_workers_busy` refuses nothing. The Emperor's earlier `threshold 3 → 1` was, for the same reason, a behavioural no-op.
- **THE MERGE INTO `latest` IS HELD, AND IT WILL CONFLICT.** The consult cut (`feature/v0.33.8-futurer-consult-bundle`) is **not merged into `origin/latest`** (measured: `origin/latest` is still `c55cf0ef0`), so the merge-into-latest waits. **MEASURED CONTENTION — 6 files overlap** between the consult cut (24 files) and this cut (36): `CHANGELOG.md`, `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` (all five are the VERSION-BUMP + RELEASE-ENTRY files — both cuts bump the version and add a CHANGELOG section) **and** `daemon/tools/_tool_registry.py`. ⇒ **Re-derive plan:** when the consult cut lands, re-fetch `origin/latest`, re-derive the version slot LIVE (it may have moved), merge the consult's landed trunk into this branch, resolve the five version/CHANGELOG files to **this cut's** 0.33.11, re-run the gates, and only then push `origin latest` → tag → stage. **Nothing was rebased over the consult cut and no merge was improvised.**
- **PRE-EXISTING REDS / HANGS (base-evidenced, NOT lane-caused — none of these are this cut's to fix).** `tests/unit/test_scheduling_registration.py::test_scheduling_category_resolves_with_four_tools` (4 parametrized cases) — RED at base on a `CATEGORY_MODULES` string-vs-list assertion (the registry maps `"scheduling"` to a LIST); neither module touched that file or `CATEGORY_MODULES`. `tests/unit/test_anomaly_report_grant_pins.py::TestTheSealMapAfterTheGrant::test_the_seal_map_is_zero_stale` — its ONE stale sealed row is `daemon/constants.py` (expected `83c480df66f3`, actual `1f702ba6f025`), and that file has an **identical hash at base and at the merged tip** — the cut never touched it. `tests/unit/metrics/` carries 13 further pre-existing failures in the scope-cage / family-adjudication / w3-F21 / w4 families. `tests/unit/tools/` contains files that **HANG** — measured identically at BASE (rc=124 under a 60 s cap) and untouched by the cut. A partial per-file inventory at base (25 s cap) found at least three: `test_critical_notes_lifecycle.py`, `test_dbpool_census_families.py`, `test_git_commit_guard_bypass_matrix.py` — the inventory was stopped mid-scan, so the set is a LOWER BOUND, not the whole list. Consequence for a verifier: a whole-directory `tests/unit/tools` run does not terminate; run it file-by-file with a cap, or exclude the hanging files.
- **ONE PRE-EXISTING INERT MUTATION LEG.** `MT-VQ01-view-qa-count-pin` points at `test_the_count_is_twenty_four` in `tests/unit/tools/test_live_view_qa_registration.py`, and that node **does not exist** (the live node is `test_view_qa_count_pin`) — the leg plants a mutation and waits for a RED it can never observe. Measured inert at base and at HEAD alike; the target file is untouched by the cut. Report-only.
- **STALE-PROSE SITES (REPORT-ONLY, comments never redden).** The *"maintenancer / devops / wanderer allow entries are the only…"* comment blocks in the wedge-capture / self-alarm / notify-user / instance-ops / secrets / upgrade / attestation registration pins still name the old trio, and the *"granted to three non-ari agents"* prose in the devops / maintenancer / wanderer `tools_note.md` files is now imprecise. The **asymmetry marker after each stays true and is still pinned**. These are outside this cut's file set.
- **THE VERSION SLOT WAS DERIVED LIVE, NOT INHERITED.** TAGGED on origin the 0.33 line ran `v0.33.0 … v0.33.7`; `v0.33.8` is claimed by the consult cut (pushed), `v0.33.9` by the truthfulness-trio cut (six pushed branches), `v0.33.10` by the grep-honesty cut (three local worktree branches) ⇒ **`v0.33.11`** is the lowest slot no live lane is about to tag. The house line is already non-contiguous (v0.33.8 was never tagged) — a gap is cheaper than a collision. **No existing tag is re-cut.**
- **THE UNVERIFIED JOB ID.** The commission's consult-cut job id `faafbb14-…` could NOT be verified on any surface; the **branch + measured file set** was used as the anchor instead, and the id was **not** written into any durable record.

## How to verify

On the **merged** tree (`feature/op-instruments-cut`, release tip `f8cfad0fb`), with the import guard and the per-variable env scrub:

```bash
cd <worktree>
export ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
       PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD"
export ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)     # scratch OUTSIDE the tree
PYTHON_BIN=.venv/bin/python

# 1. the four version sites agree (the release vehicle)
grep -h '0\.33\.11' daemon/__init__.py pyproject.toml uv.lock tests/test_api.py | sort -u
PYTHON_BIN -c "import daemon; print(daemon.__version__)"

# 2. Item 1's acceptance pack (137 nodes; LEG 1 = 54 acceptance, LEG 2 = 83 regression)
bash test/packs/schedule_condition_edit_unit_test.sh

# 3. Item 2's acceptance pack (155 nodes, 6 legs) — the RESOLVED-SURFACE discriminator
#    (a freshly spawned ari CALLING metrics_families against a mounted fixture provider)
bash test/packs/metrics_read_unit_test.sh
PYTHON_BIN -m pytest -q -p no:cacheprovider tests/unit/agents/test_ari_metrics_read_resolved_surface.py

# 4. the version assertion
PYTHON_BIN -m pytest -q -p no:cacheprovider tests/test_api.py::test_health_check

# 5. the prompt-artifact seal (the baseline was re-stamped in the SAME commit)
PYTHON_BIN scripts/protection/generate_prompt_artifact_baseline.py --check    # exit 0 = OK
sha256sum -c agents/.prompt-artifacts.sha256                                # FROM THE REPO ROOT

# 6. the two layers of the metrics-read grant agree
PYTHON_BIN -m pytest -q -p no:cacheprovider \
  tests/unit/test_metrics_read_registration.py tests/unit/metrics/test_metrics_read_docs_surface.py

# 7. the blast radius (the 5 failures here are PRE-EXISTING and base-evidenced)
PYTHON_BIN -m pytest -q -p no:cacheprovider --tb=short \
  tests/unit/test_schedule_condition_edit.py tests/unit/test_metrics_read_registration.py \
  tests/unit/test_board_registration.py tests/unit/test_memoir_registration.py \
  tests/unit/test_anomaly_report_grant_pins.py tests/unit/test_kv_ambient_tool_gate.py \
  tests/unit/test_scheduling_registration.py tests/unit/agents/test_ari_metrics_read_resolved_surface.py \
  tests/unit/metrics/test_metrics_read_tools.py tests/unit/metrics/test_metrics_read_docs_surface.py \
  tests/unit/routers/test_schedules_condition_rest.py tests/unit/test_system_owned_write_guard.py \
  tests/unit/tools/test_tool_full_doc_scheduling.py tests/unit/tools/test_module_level_inputs_a.py \
  tests/unit/tools/test_guidelines_registration.py tests/unit/tools/test_room_registration.py \
  tests/unit/tools/test_prompt_reload_pins.py tests/unit/tools/test_disk_watchdog_registration.py
```

**Pre-fix RED (recorded):** Item 1's acceptance file on the base `c55cf0ef0` — **27 failed / 12 passed**; the revision's 16 new legs on the pre-revision tip `f538918cd` — **16 failed / 38 passed**, and on the base — **20 failed / 2 passed**; Item 2's resolved-surface file un-granted — **4 failed / 3 passed**. The mutation legs were mutation-proven (planted mutant → RED → restored byte-identically; `git status` clean after).

## Bash-raises used

none — no command exceeded the default 600 s bound. The two long runs (the whole-directory `tests/unit/tools` sweep, which hangs on a pre-existing file, and the base hang inventory) were bounded by `timeout` and, for the inventory, run as a background process; neither consumed a raise.

## Complexity self-assessment

**medium.** Two modules, each with a focused change set (10 and 22 files), merged in dependency order with disjoint file sets and one clean merge each. The load-bearing complexity was NOT the code volume but the **fence** (teaching `_update_verb` the new verb family so the agent tool inherits the system-row refusal rather than bypassing it), the **re-arm** (making the REST surface's write and the running gate agree), and the **pin census** (two landmines that had to be re-pointed rather than deleted, plus three out-of-set cascade sites neither module's brief named — which is why the census was re-derived by the coder rather than trusted from the brief). The plan's `medium` verdict stands unchanged: no handover was raised, no verdict was softened, and the verdict recorded here is the SAME verdict assessed at plan-open. If the leader overrides a raised handover, the original verdict stays visible above — not applicable here.
