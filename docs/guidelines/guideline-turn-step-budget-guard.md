# guideline-turn-step-budget-guard

**Status:** draft
**Feature:** the turn step budget (`limits.turn_step_budget` / `LIMITS_TURN_STEP_BUDGET`) — the per-turn graph-step guard that ends a long turn LOUDLY instead of letting it die on LangGraph's recursion ceiling — together with its mode switch (`report` / `enforce`), its durable observer-channel event, its LIVE per-agent resolution, and the `turn_budget_exhausted` classification lane that tells the parent what happened.
**Audience:** operator / agent

---

## 1. Purpose & doctrine

**What it IS.** A per-turn graph-step budget. It counts the graph steps of ONE turn as the DELTA of `metadata.langgraph_step` against a baseline anchored at the turn's opening message, and — when the mode is `enforce` — ends that turn with the house's loud terminal (`[LOOP TERMINATION] turn step budget exceeded: …`; the loop class wears the same marker family, and the cause in the body plus the id prefix tell the two apart), a durable observer-channel event, and a parent report that names the cause and the recovery. The work done before the cut stays in the checkpoint; the turn ends **normally** (END), never as an ERROR.

**What it is NOT.** It is **not a wedge detector** — a wedge is a STALL (no progress, no time bound); this guard measures LENGTH. It is **not a loop breaker** — the existing `LoopDetector` already covers the *repeated-identical-signature* shape (consecutive identical `(tool, args)`, threshold 3) and the durable loop-repair rung owns that class's terminator. The budget owns the **OTHER** shape: one long **heterogeneous** turn — read → decide → edit → verify → re-read → decide again — in which **every step is a distinct `(tool, args)` pair** and no signature ever repeats. Measured on the three decoded victims of the class: the maximum consecutive identical-signature run was **1**, and there were **zero duplicate signatures** in the whole turn — the loop detector never fired once, by construction.

**The doctrine sentence:** *recursion_limit must never be the only terminator.* The house has held that rule for the attestation gate and the degenerate-re-invoke cap; the turn-step budget is its enforcement for the graph's own turn termination. A ceiling death is a DELIBERATE terminus with a named recovery, never an opaque `runtime_error` that reports nothing.

**The vocabulary (recognise it fired).** One marker family, one cause in the body:

- terminal body — `[LOOP TERMINATION] turn step budget exceeded: {used}/{budget} graph steps, ~{calls} tool calls, no end condition reached.` optionally followed by ` Work location: {pointer}.`, then `The work done before the cut is preserved in the checkpoint. Recovery: continue with a NARROWER scope, or with a larger step budget for this agent. Do not retry the same scope into the same wall.` The body MUST NOT end with a colon — `should_continue` routes colon-terminated content back to the agent node (the ghost promise), so a colon-terminated terminal would exist and never fire.
- terminal message id — `turn-budget-terminal-<uuid4>`. The loop class's `repair-terminal-` prefix belongs to the loop class; the two terminators are tellable apart in the checkpoint without reading the prose.
- daemon log lines — `[TURN-BUDGET] trip: instance=… lane=… steps=X/Y ceiling=Z calls=N` (WARNING, once per turn boundary) and `[TURN-BUDGET] report: … crossings=K` (INFO, once per threshold crossing).
- durable event kinds — `turn_budget_trip` (the cut) and `turn_budget_report` (a measurement). The sibling terminator's kind is `loop_termination`, defined so an operator can tell the two apart **without the daemon's logs**.
- parent-report lane — error type `turn_budget_exhausted`, guidance block `[TURN BUDGET EXHAUSTED]` (see §6).

**Scope note — the ruled contract is that the budget's unit is a RUN; the implementation currently bounds the EPISODE.** The contract: the budget is counted per run, the same unit as `recursion_limit`, which resets per run. The implementation does not yet measure that way: `daemon/graph.py::_turn_step_progress` anchors the baseline at the turn's OPENING message, so a resume that carries no new message (`is_retry=True`) continues the same measured span across the run boundary and the turn is measured against its ORIGINAL anchor. That gap is a NAMED OPEN ITEM — the F1 docstring fix that brings the remaining episode-framing docstrings onto the ruled contract (§9; the work has already begun and is partly committed, so the item is a matter of a commit of the two remaining sites, not of a decision) — and it is recorded here rather than smoothed over. What re-anchors today is a NEW turn-opening message at the tail: a real user message, a delegated task delivered through the enqueue lane as a new message, or a fresh-episode sentinel. What does NOT re-anchor is a **mid-turn injection** — `send_message` into a RUNNING instance — because it is drained inside the current run, not delivered as a new run (see §4.17 for the operator-facing trap).

## 2. States

Two orthogonal switches. The **budget** decides whether the guard exists; the **mode** decides whether it may cut. The **durable-events** switch decides whether a cut is written down as well as logged.

| State | How it is reached | What an operator sees | What is INERT in that state |
|---|---|---|---|
| **REPORT** (shipped) | budget > 0 (shipped default **240**) **and** `mode = report` (shipped default) | `[TURN-BUDGET] report:` INFO lines at the 25/50/75/100-percent crossings; the turn runs on | the CUT — no terminal, no trip event, no parent report. The guard only measures. **This is the mode that never cuts a turn**, and any unrecognised mode value falls back to it |
| **ENFORCE** | budget > 0 **and** `mode = enforce` | `[TURN-BUDGET] trip:` WARNING, the `[LOOP TERMINATION] turn step budget exceeded` terminal, the `turn_budget_trip` durable event (when the durable switch is on), and a `turn_budget_exhausted` parent report | nothing is inert except the report-mode observation (the cut replaces it) |
| **OFF** (kill-switch) | `limits.turn_step_budget` set to `0` | nothing — no counter, no scan, no log line, no event | the WHOLE guard: no measurement, no tool-call scan, no threshold crossing, no trip, no durable event. The per-turn counter channels are **cleared** on the next node entry (baseline `-1`), so a later ON re-anchors fresh instead of resuming against a stale baseline |

**Shipped state, stated plainly: the guard is ARMED and MEASURING.** The shipped default budget is **240** and the shipped default mode is **`report`**; `turn_step_budget_durable_events` ships **false**. A daemon running these defaults counts every turn's graph steps and emits a bounded observation at the crossings — it never cuts a turn until an operator flips the mode to `enforce`. A reader who takes "`report`" for "off" will never arm enforce, and the guard will then log forever without ever cutting a runaway — the exact failure the feature exists to prevent. The defaults are pinned by `tests/unit/test_turn_step_budget_wiring.py::test_defaults`.

**The OFF→ON trade-off, stated because it is deliberate.** Turning the knob OFF clears the turn's accumulated steps along with the idempotence marker. So a turn that was ALREADY over budget when the knob went OFF is **not** cut when the knob comes back — the cut is DEFERRED — and a second trip event in that same turn is possible. Both are the price of never tripping on a stale baseline, and both are bounded to the one turn that straddles the OFF window. **But the clearing only happens on a node entry that actually runs while the budget is `0`** — see the stale-baseline trap in §4.15.

```mermaid
stateDiagram-v2
    direction TB
    [*] --> REPORT
    REPORT: REPORT - budget set, mode report - measures and logs, never cuts
    ENFORCE: ENFORCE - budget set, mode enforce - ends an over-budget turn loudly
    OFF: OFF - budget set to 0 - no measurement, no cut, no event
    REPORT --> ENFORCE : operator flips the mode - restart required
    ENFORCE --> REPORT : operator flips the mode back - restart required
    REPORT --> OFF : operator sets the budget to 0
    ENFORCE --> OFF : operator sets the budget to 0
    OFF --> REPORT : operator sets a budget - restart required
    OFF --> ENFORCE : operator sets a budget and the mode - restart required
```

## 3. EXACT enablement steps

All three knobs live in the `LimitsConfig` class (`daemon/config.py`), whose env prefix is `LIMITS_`. **Restart is REQUIRED** for every one of them: they are installed ONCE at boot into module globals in `daemon/graph.py` (`TURN_STEP_BUDGET`, `TURN_STEP_BUDGET_MODE`, `TURN_STEP_BUDGET_DURABLE_EVENTS`), and the guard reads those globals on every node entry.

| Knob | Env key | Default | Meaning |
|---|---|---|---|
| `limits.turn_step_budget` | `LIMITS_TURN_STEP_BUDGET` | `240` | the per-turn graph-step budget; `0` = the guard is fully OFF (global kill-switch) |
| `limits.turn_step_budget_mode` | `LIMITS_TURN_STEP_BUDGET_MODE` | `report` | `report` measures and never cuts; `enforce` cuts the turn |
| `limits.turn_step_budget_durable_events` | `LIMITS_TURN_STEP_BUDGET_DURABLE_EVENTS` | `false` | whether the durable observer-channel append happens |

**Truth table**

- `LIMITS_TURN_STEP_BUDGET` **absent** → the field default **`240`** → the guard is **ON in report mode** and measuring every turn. This is the shipped state.
- `LIMITS_TURN_STEP_BUDGET` = `0` → OFF, identically (the knob is a kill-switch: `0` disables every path, including the report-mode observation AND every per-agent tier — the absolute meta knob, the class table and the multiplier).
- `LIMITS_TURN_STEP_BUDGET` = a positive integer → that many graph steps per turn.
- `LIMITS_TURN_STEP_BUDGET` = a negative number → **a validation error, not a clamp** (the field is bounded at `ge=0`). A non-integer value is likewise a pydantic validation error while the config is built. Neither is silently coerced — treat a bad value as a BOOT-TIME failure, never as a default.
- `LIMITS_TURN_STEP_BUDGET_MODE` **absent**, or any value other than `enforce` → `report`. An unknown mode is deliberately treated as the mode that never cuts a turn — a mis-set knob must never become a silent terminator.
- `LIMITS_TURN_STEP_BUDGET_DURABLE_EVENTS` absent or `false` → no durable append; `true` → the append happens.

**Restart requirement — read this next to the mode knob.** All three knobs are installed ONCE at boot through `daemon/graph.py::install_turn_step_budget_knobs(limits, log=…)`, which is called by BOTH boot entry points (`daemon/__main__.py` and `daemon/api.py`). The mode is also read per invocation from the runnable config first (`daemon/graph.py::_effective_turn_step_mode`), but **no dispatch site sets a per-run mode**, so the boot-installed global is the effective operator knob: flipping `LIMITS_TURN_STEP_BUDGET_MODE` without a restart does nothing.

**The OFF→ON stale-baseline trap (next to the knob, because it is a knob consequence).** The OFF branch clears the per-turn channels only when a node entry actually runs while the budget is `0`. If the knob goes OFF and back ON with **no node entry in between** (a quick toggle, or a restart whose first entry is already ON), the checkpoint still holds the pre-OFF baseline — and the first ON entry can measure against it. On a mid-turn resume (an AIMessage tail, `is_retry=True`) that means `steps_used` is computed from the pre-OFF anchor, so the first resumed turn can trip in `enforce` or over-count in `report` at a number that looks like the instance's lifetime. Mitigation: leave the knob OFF until the in-flight turn ends, or accept that the first resumed turn is measured against the old anchor; a NEW message re-anchors regardless.

**Order that must not be reordered**

1. **Promote the recursion multiplier with, or before, the guard** — see the promote-order trap in §4.14. The class budgets 1008/1200 require their class's ceiling to exceed them; the multiplier is what raises the ceiling. This is a release-ordering requirement, not a runtime one.
2. Set the env (or the yaml literal) — see the yaml-shadow trap below.
3. **Restart the daemon.** The install happens in BOTH boot entry points (`daemon/__main__.py` and `daemon/api.py`) through the shared helper `daemon/graph.py::install_turn_step_budget_knobs(limits, log=…)`, which returns the installed values for the caller's log line.
4. Confirm the boot line: `[Config] turn_step_budget=… mode=… durable_events=… (0 = the guard is OFF; 'report' records and never trips)`. With the shipped defaults it reads `turn_step_budget=240 mode=report durable_events=False`.
5. Confirm the budget is REACHABLE — the install also emits `[TURN-BUDGET] budget unreachable: turn_step_budget=… is at or above the graph recursion ceiling=…` when the budget is at or above `limits.graph_recursion_limit`. Both counters are graph steps, so a budget ≥ the ceiling can NEVER fire: the ceiling stops the run first and the turn dies as the opaque `GraphRecursionError` this guard exists to prevent. If you see that WARN, raise `limits.graph_recursion_limit` above the budget. The per-agent resolver emits the same WARN family at dispatch when a class budget is clamped (§3 below).

**The yaml-shadow trap.** The `limits:` section of `config.yaml` is handed to `LimitsConfig` as **init kwargs**, and in pydantic-settings init kwargs outrank the env tier. The shipped `config.yaml` carries a `limits:` section but NO `turn_step_budget` key, so the env key is effective today. If an operator adds `turn_step_budget:` to `config.yaml`, the **yaml literal then shadows the env var** — the same shadowing the file itself documents for `llm_concurrency`. Pick one tier and do not set both.

**The per-agent resolution model — LIVE, and it has FOUR precedence branches.** The resolver `daemon/registry.py::resolve_turn_step_budget(base_budget, agent_meta, *, ceiling, class_budgets, agent_class)` is wired at the dispatch site. The call chain, by symbol:

- `InstanceMessagingService._process_message_with_tracking` (`daemon/services/instance_messaging.py`; reached through `InstanceManager._process_message_with_tracking`, which delegates to it) resolves the agent metadata from the instance row;
- it calls `InstanceMessagingService._resolve_turn_step_budget_for_meta(agent_meta, *, ceiling, agent_class)`;
- that thin wrapper calls `daemon.registry.resolve_turn_step_budget` with `self._config.limits.turn_step_budget` (the base), `self._config.limits.turn_step_budget_by_agent` (the class table), `ceiling=config["recursion_limit"]` (the effective recursion ceiling for the run), and the agent-class label;
- the result is written into **`config["configurable"]["turn_step_budget"]`**, the same carrier `recursion_limit` uses, and the class label is written into `config["configurable"]["agent_id"]` (which the guard reads as the event's `lane`).

The class label is composed by `daemon.registry.compose_agent_space_key` from the instance row's `agent_id`/`agent_tag`, falling back to the resolved metadata's `id`/`version_tag`.

Precedence (first match wins), exactly as implemented:

1. **the agent's absolute `turn_step_budget`** — a positive int in `meta.json`;
2. **the operator class table** `limits.turn_step_budget_by_agent[label]` — a positive int keyed by agent class (the measured-band override; this is where `developer` = 1008 comes from);
3. **the multiplier** `base_budget × agent_meta.turn_step_budget_multiplier` — default multiplier `1.0`; non-positive / invalid → fall through;
4. **the base** `base_budget` unchanged.

Two guards bracket the four branches:

- **KILL-SWITCH FIRST:** a zero-valued base returns `0` for EVERY agent and overrides the absolute tier, the class table AND the multiplier — no per-agent budget can resurrect the guard once the base is `0`.
- **CLAMP LAST:** when `ceiling` is an int > 0 and the resolved budget is >= ceiling, the resolver returns `ceiling - 1` (`0` if ceiling == 1) and emits ONE `[TURN-BUDGET] budget unreachable` WARN naming the agent, budget, ceiling and clamped value. The clamp applies to the FINAL value on every path, including the base path.

A malformed value (non-positive multiplier, non-int absolute, missing attribute) falls through to the base — a malformed `meta.json` can never zero out the guard.

**The concrete live budget table — state it, do not describe it in the abstract.**

| Tier | Value |
|---|---|
| base (`limits.turn_step_budget`) | **240** |
| class table `developer` | **1008** |
| class table `developer[v2]` | **1008** |
| class table `wanderer` | **1200** |
| class table `architect` | **1200** |
| `limits.graph_recursion_limit` (shipped `config.yaml`) | **300** |
| effective ceiling for the four budget-table classes (`recursion_limit_multiplier: 7`) | **2100** |

Notes: the `LimitsConfig` field default for `graph_recursion_limit` is 100; the shipped `config.yaml` carries 300, and **300 is today's value**. The four budget-table classes each carry `recursion_limit_multiplier: 7` in `meta.json`, so 300 × 7 = **2100**. Other classes also carry a multiplier but sit at the base budget unless the class table names them.

**What NOT to do**

- Do not set the budget at or above the recursion ceiling — the guard becomes unreachable and the ceiling death returns (the boot WARN tells you).
- Do not promote the guard's class budgets without the recursion multiplier — see §4.14; on a release without it, `developer` clamps to a quarter of the intended budget.
- Do not expect a `meta.json` per-agent budget to be inert — the resolver is live at the dispatch site; an absolute knob or a multiplier takes effect.
- Do not set `LIMITS_TURN_STEP_BUDGET_MODE=enforce` while the budget is `0` — that is OFF with extra steps.
- Do not hand-edit the daemon's module globals to arm this; the install is a boot act and a restart reverts it.

## 4. The rules that bite

1. **Two entry points.** *Wrong move:* install the knob in `daemon/__main__.py` only. *Silent consequence:* the other entry point keeps the module default — a knob installed in one entry point is a **silent default** on the other (the measured precedent: `api.py` installed only `EMPTY_DEGENERATE_REINVOKE_CAP`). The module default for `TURN_STEP_BUDGET` is `0`, so the failure mode is a **silent OFF**, not a silent 240 — the guard disappears on that path without a boot-line discrepancy in the entry point you are watching. *Signal:* the boot line of the entry point that did not install it, and a guard that never fires on that path. **Both** entry points must call the shared helper.
2. **ONE channel directory.** *Wrong move:* put the durable events in a second location (the historical `<install_root>/data/observer_channel`). *Silent consequence:* the channel forks — the snapshot member and the event ledger live in different trees, and the operator reading one of them sees no history. The resolved path is **`<install_root>/.agents/shared/state/`** for every writer; the historical `data/observer_channel` name survives only as a deprecated constant and is **not** part of the resolved path. *Signal:* none from the code — the fork is invisible until someone goes looking for the events.
3. **The secret guard is conservative, never complete.** It refuses values whose SHAPE looks like credential material — a key-prefixed string, an opaque token, a base64 blob, a JWT, an auth header, an env assignment — whether the value stands alone or is EMBEDDED in a longer one, and whether or not it is padded with whitespace (a padded value is itself refused). A KEY whose own name is credential-shaped is refused too. *Documented limitations, stated by the code itself:* (a) a **numeric** secret (`int`/`float`) has no string shape and is NOT detected; (b) a **short** credential (a key-prefixed string with fewer than 16 characters after the prefix) is NOT detected; (c) a **bare 32-hex string** is ACCEPTED — it is indistinguishable from a uuid4 hex (the uuid exemption). A shape guard cannot see every secret; treat it as conservative, never as complete.
4. **The lock is fail-CLOSED.** *Wrong move:* treat the advisory lock as best-effort and write unlocked. *Silent consequence:* two writers racing a rotation can silently LOSE a fresh line — the second `os.replace` moves a file that already holds it. A writer that cannot take the lock **refuses** the operation with `io_failed`; it never proceeds unlocked. *Signal:* the refusal reason `io_failed` with the detail "the advisory lock is unavailable — refusing to append/snapshot unlocked".
5. **The classifier's `__module__ or ""` guard.** *Wrong move:* let the recursion matcher call `exc_type.__module__.split(".")` unconditionally. *Silent consequence:* an exception class carrying `__module__ = None` raises `AttributeError` **inside** the classifier — and the classifier runs BEFORE the first `try:` of the error handler, so the AttributeError escapes the whole handler and **the parent report is never sent**. A defensive helper that crashes and suppresses the report is worse than no helper. *Signal:* the parent simply hears nothing.
6. **The base-leg red set.** *Wrong move:* judge a change gate on ABSOLUTE green. *Silent consequence:* a red-heavy baseline makes every lane look broken, and re-pinning a pre-existing red launders pre-existing debt into the lane's diff. *Signal:* the house proof form — `red-at-base ≠ net-new`: record a red that is red at base on **BOTH** legs, compare the FAILED digests, and judge on **net-new reds** (never on absolute green). The recipes are `.agents/tester/skills/whole-tree-base-proven-diff/` and `.agents/tester/skills/failed-digest-equality-gate/`; the rule is `.agents/tester/rules/ensure.md`.
7. **Do NOT cite LINE NUMBERS for config values.** *Wrong move:* write "`limits.turn_step_budget` is at `daemon/config.py:1013`". *Silent consequence:* four readers give four different line numbers for the same setting, and the next edit moves it. *Signal:* none — the drift is invisible. Cite **the value and the file identity** (`LimitsConfig` in `daemon/config.py`, default `240`), never a line.
8. **The durable event write is behind its own switch.** *Wrong move:* assume a cut is always on disk. *Silent consequence:* with `turn_step_budget_durable_events` at its shipped default (`false`), a cut produces a log line and a parent report but **no durable event** — and an operator reading the channel sees an empty history and concludes nothing fired. *Signal:* the absence of `turn_budget_trip` in the channel is only meaningful when the switch is on.
9. **The trip is recorded once per turn boundary, but the terminal is returned on every re-entry.** *Wrong move:* count terminals to count trips. *Silent consequence:* the production chain re-enters the agent node inside one turn (the language-check retry, the injection-drain wrapper), so one logical trip can yield several terminals — while the log line and the durable event fire exactly once. *Signal:* the `[TURN-BUDGET] trip:` line count is the trip count; the terminal count is not.
10. **The loop class keeps precedence.** *Wrong move:* assume the budget terminal always wins. *Silent consequence:* when the durable loop-repair rung already holds a terminal, that terminal wins the branch — and there is deliberately **no budget trip log and no budget trip event** (a log claiming a trip that did not happen is worse than no log). *Signal:* the absence of a budget trip log next to a loop termination is correct behaviour, not a missing write.
11. **The budget counts the DELTA, never the absolute.** *Wrong move:* read `metadata.langgraph_step` directly. *Silent consequence:* that counter is ABSOLUTE across the instance's whole lifetime (the thread id never resets), so the raw value measures the instance's life, not the turn — and the guard would trip instantly on any long-lived thread. *Signal:* the baseline channel (`turn_step_baseline`) is what makes the number mean anything.
12. **The report-mode observation is bounded.** *Wrong move:* log an observation per step. *Silent consequence:* a long turn floods the log. *Signal:* at most four observations per turn (the 25/50/75/100-percent crossings, ceiled), each fired once.
13. **A mid-turn source-stamped message at the tail can silently UNDER-count the turn.** *Wrong move:* treat every source-stamped HumanMessage as a turn opener. *Silent consequence:* the drained injection FIFO and the drained child-report queue both stamp their messages with the enqueue lane's `source`, so either one retained at the tail would re-anchor the counter mid-turn — and the undercount that follows means a runaway is never cut. *Signal:* the drained-id set (recorded per node return) is what declines those tails; it covers BOTH mid-run writers, is capped with the NEWEST ids kept, and a truncation is LOUD (`[TURN-BUDGET] drained-id cap reached: dropping N OLDEST id(s) …`), never a silent loss.
14. **Promote order — the recursion multiplier must ride with, or before, the guard.** *Wrong move:* promote the class budgets (1008/1200) onto a release whose `developer` carries no `recursion_limit_multiplier`. *Silent consequence:* on the current live release `developer` resolves to the base ceiling **300**; the resolver clamps 1008 → **299** and emits the WARN on every dispatch — the guard still cuts, but at roughly a quarter of the intended budget, and the WARN is the only signal. *Signal:* `[TURN-BUDGET] budget unreachable: … agent=developer … clamped_to=299` at dispatch. The requirement: `recursion_limit_multiplier: 7` on `developer`, `developer[v2]`, `wanderer` and `architect` must ship with, or before, the guard.

    **The consequence of that requirement, stated CONDITIONALLY.** UNTIL the ×7 recursion multiplier has **landed** in the deployed release, the live recursion ceiling for those classes is 300 and their budget is clamped to 299 (the WARN fires on every dispatch). In the shipped `report` mode a turn that needs more than 299 steps then dies **on the ceiling** — the opaque `GraphRecursionError` this guard exists to prevent, classified `turn_budget_exhausted`, with NO `[LOOP TERMINATION] turn step budget exceeded` terminal and NO `turn_budget_trip` event; in `enforce` mode the guard cuts it at 299 instead, one step short of the ceiling, at a quarter of the intended budget. **CHECK WHETHER THE MULTIPLIER HAS LANDED BEFORE YOU RELY ON A TURN EXCEEDING 299 STEPS** — the CONDITION is checkable at read time (the deployed `agents/*/meta.json` multiplier, or the deployed `limits.graph_recursion_limit`); the STATE is not, and a flat assertion here would be a snapshot of a moving tree the moment the multiplier lands. Once it has landed, those classes resolve to a 2100 ceiling and this condition is satisfied.
15. **The mode knob is restart-required, and an OFF→ON flip with no node entry leaves a stale baseline.** *Wrong move:* flip the mode (or toggle the budget OFF→ON) and assume the next turn is measured fresh. *Silent consequence:* the OFF clearing only runs on a node entry while the budget is `0`; with no such entry the checkpoint keeps the pre-OFF baseline, and the first ON entry — on a mid-turn resume — measures against it, so the turn can trip at a step count that looks like the instance's lifetime. *Signal:* an immediate trip on the first resumed turn after the toggle; the `turn_step_baseline` channel carries the stale anchor. *Mitigation:* leave the knob OFF until the in-flight turn ends, or accept the one-turn mismeasure; a NEW message re-anchors regardless.
16. **The layout witness is the seam, not the guard suite.** Every guard-suite site reads the seam's public `channel_dir` (`ObserverChannel.channel_dir`) rather than hard-coding the path — a bad root is refused loudly and no site can silently miss. But that means the guard suite contributes **no independent evidence** that the resolved location is the new one: if `resolve_channel_dir` regressed to the retired `data/observer_channel` location, the guard suite would stay green because it asserts against whatever the seam resolved. The independent layout witness is `tests/unit/services/test_observer_channel.py::TestSharedStateDirResolution`, which asserts the production-shaped resolution lands in `<install_root>/.agents/shared/state/` and that `data` is not in the path. A seam regression would leave the guard suite green — run the witness.
17. **Turn semantics — the ruled contract is that the budget's unit is a RUN; the implementation currently bounds the EPISODE.** The contract: the budget is counted per run, the same unit as `recursion_limit`. The implementation's anchor logic still bounds the episode — the baseline is anchored at the turn's opening message, so a resume with no new message (`is_retry=True`) continues the same measured span across the run boundary — so the implementation and the contract differ, and that gap is a NAMED OPEN ITEM (the F1 docstring fix, §9 — the work has already begun and is partly committed, so the item is a matter of a commit of the two remaining sites, not of a decision), not a settled fact. The operator-facing consequence is the same under either reading: a mid-turn delegated task — `send_message` into a RUNNING instance, drained inside the current run — does **NOT** re-anchor the baseline (it is not a new run; the drain is protected by ordering — the injected messages are appended before the response, so the next entry sees the response as the tail — and by the drained-id set, which declines a retained injection at the tail); a delegated task delivered as a **NEW** message between runs DOES open a turn and re-anchor; and a resume with no new message continues the same measured span. *Wrong move:* read "a delegated task is a turn" as "every delegation resets the counter". *Silent consequence:* mis-predicting when the budget fires — a mid-turn injection will not save an over-long turn, and a resume will not reset it. *Signal:* the `turn_step_baseline` and `turn_step_boundary_id` channels, not the message's provenance alone.

## 5. Verification & probe

**The guard's decision path** (the ordering is load-bearing — the loop class keeps precedence, and a trip must not pay for the LLM call):

```mermaid
flowchart TD
    ENTRY["agent node entry"] --> BUDGET["effective budget = per-run config value resolved per agent at dispatch, else the boot-installed global"]
    BUDGET --> OFFQ{"budget is 0"}
    OFFQ -->|yes| OFFPATH["OFF - no measurement, no tool-call scan, no log, no event - counter channels cleared on this node entry"]
    OFFPATH --> LLM["normal LLM call"]
    OFFQ -->|no| DELTA["step delta against the turn-opening baseline"]
    DELTA --> TOOLCOUNT["count the tool calls emitted since the boundary"]
    TOOLCOUNT --> LOOPQ{"the durable loop-repair rung already holds a terminal"}
    LOOPQ -->|yes| LOOPWIN["loop terminal wins - no budget trip log, no budget trip event"]
    LOOPWIN --> TURNEND["turn ends at END"]
    LOOPQ -->|no| TRIPQ{"mode is enforce and steps_used is at least the budget"}
    TRIPQ -->|yes| EVT["write the durable event first - kind turn_budget_trip - once per turn boundary"]
    EVT --> TRIPLOG["log the WARNING line with instance, lane, steps, budget, ceiling and calls"]
    TRIPLOG --> TRIPMSG["return an AIMessage with truthy content, no tool_calls, and the id prefix turn-budget-terminal-"]
    TRIPMSG --> TURNEND
    TRIPQ -->|no| REPORTQ{"mode is report"}
    REPORTQ -->|yes| OBS["bounded observation at the 25, 50, 75 and 100 percent crossings - INFO log, plus an optional durable event of kind turn_budget_report"]
    REPORTQ -->|no| LLM
    OBS --> LLM
```

**What to check, in order.**

1. **Boot.** The daemon log carries `[Config] turn_step_budget=… mode=… durable_events=…`. With the shipped defaults it reads `turn_step_budget=240 mode=report durable_events=False`. A `0` there means the guard is OFF no matter what else you set.
2. **Reachability.** No `[TURN-BUDGET] budget unreachable: …` warning. If it is there, the ceiling stops the run first and the guard can never fire.
3. **Both entry points.** Whichever entry point you booted emitted its own `[Config] turn_step_budget=…` line. If the daemon you started is the other one, that line is missing — the knob is a silent default there.
4. **Report mode measures.** With the budget set and the mode `report`, a long turn produces `[TURN-BUDGET] report: … crossings=K` lines (at most four) and **keeps running** — the turn is not cut, and no `[LOOP TERMINATION] turn step budget exceeded` appears in the turn's final message.
5. **Enforce mode cuts.** With the mode `enforce`, the turn's final message starts with `[LOOP TERMINATION] turn step budget exceeded:`, its id starts with `turn-budget-terminal-`, it carries no `tool_calls`, and the turn ends at END (a returned state, not an exception).
6. **The durable event.** With `turn_step_budget_durable_events` on, the channel holds one `turn_budget_trip` event for the cut (`kind`, `steps_used`, `budget`, `ceiling`, `marker`, `evidence`, `instance_id`, `lane`, `ts`, `event_id` — and nothing else), and `turn_budget_report` events for the measurements.
7. **The parent report.** The parent receives error type `turn_budget_exhausted` with the `[TURN BUDGET EXHAUSTED]` guidance block, and the report says the instance's status is ERROR and it will not resume on its own.
8. **Per-agent resolution.** The dispatch config carries the resolved per-agent value: a `developer`-class instance resolves to `configurable["turn_step_budget"] == 1008` and `recursion_limit == 2100`; a class outside the table resolves to the base `240` and the base ceiling `300`. The pinned contracts are `tests/unit/test_turn_step_budget_wiring.py` (the dispatch-site capture, the clamp, the kill-switch) and `tests/unit/test_turn_step_budget_guard.py` (the guard itself).

**An unrun check is an open risk, not a pass.** With the shipped mode `report`, every ENFORCE probe is vacuous — nothing cuts until the mode is flipped; the REPORT probe is live and is the one that proves the guard is measuring.

### Operator runbook — what to do when you see the marker

1. **Read the durable event.** `turn_budget_trip` in `<install_root>/.agents/shared/state/events.jsonl` (see §6 for the exact read). It carries the instance id, the lane, `steps_used`, `budget`, `ceiling` and a work pointer. If no event is there, confirm the durable-events switch was on — and then read the `[TURN-BUDGET] trip:` log line, which carries the same numbers.
2. **Identify the lane.** The `lane` field is the agent class label (composed by `compose_agent_space_key`; it falls back to the instance id when no class is resolvable). The instance id tells you which turn to look at in the checkpoint — the work before the cut is preserved there.
3. **Decide between the two recoveries, and do not pick the third.**
   - **Re-dispatch a NARROWER scope** — the right move when the turn was doing too much. The budget is a statement about scope, not about failure.
   - **Raise that agent's budget** — the right move when the turn was doing legitimate work that the budget did not cover. The guard's own terminal says it: "continue with a NARROWER scope, or with a larger step budget for this agent. Do not retry the same scope into the same wall."
   - **Never:** revive the cut instance into the same scope with the same budget. That is the wall again — and the house's own type-specific guidance says so in-band: *the instance's status is ERROR and it will not resume on its own — re-dispatch a narrower scope.*
4. **Raise the ceiling with the budget.** If you raise the budget, raise `limits.graph_recursion_limit` above it, or the boot WARN fires and the guard stays unreachable.
5. **Check the base before you blame the knob.** If the trip fired at a step count far below the measured band, the likely cause is a scope that grew, not a budget that shrank.

## 6. Evidence discipline

**The durable channel — ONE directory, TWO record kinds.** The channel lives at a single fixed path on the install tree: `<install_root>/.agents/shared/state/` (on this host, `/home/nea/agents-ensemble/.agents/shared/state/`). Two members:

| Member | Semantics | Write discipline |
|---|---|---|
| `state.json` | the SNAPSHOT (the current state; the RAM guard's budget snapshot is the intended co-tenant of this member) | ATOMICALLY REPLACED — temp file in the same directory, written, fsynced, `os.replace`d, directory fsynced. Last write wins; a reader NEVER sees a partial file |
| `events.jsonl` | the EVENTS (append-only, one JSON object per line) | appended and **fsynced BEFORE the call returns**. Never truncated, never rewritten |

One generation of rotation: at the cap (10,000 lines by default — a line COUNT, overridable per channel so a test can force it cheaply) the ledger becomes `events.jsonl.1` and a fresh `events.jsonl` starts. There is exactly ONE retained generation: a second rotation overwrites `events.jsonl.1`; there is never an `events.jsonl.2`. Both generations are readable, **oldest first** (`events.jsonl.1` first, then `events.jsonl`).

**One directory, two record semantics — not two channels.** The snapshot member and the event ledger are the SAME directory. The historical `<install_root>/data/observer_channel` location is retired: the constants survive only as deprecated public names and are not part of the resolved path. (See §4.2.)

**The layout witness.** The guard suite reads the seam's public `channel_dir`; it does not independently pin the resolved location. The independent witness is `tests/unit/services/test_observer_channel.py::TestSharedStateDirResolution`, which asserts the production-shaped resolution lands in `.agents/shared/state/` and that `data` is not in the path. A seam regression would leave the guard suite green — run the witness when the layout is in question.

**How to read it — outside the daemon, with the standard library alone.** The reader half imports nothing from `daemon/`, reads no settings and touches no database:

```python
import json, pathlib
d = pathlib.Path("/home/nea/agents-ensemble/.agents/shared/state")
for name in ("events.jsonl.1", "events.jsonl"):        # oldest generation first
    p = d / name
    if not p.exists():
        continue
    for line in p.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("kind") == "turn_budget_trip":       # the cut
            print(rec)
```

The package also exposes `read_snapshot`, `read_events`, `find_events(channel_dir, kind)` and `read_channel` for in-tree use.

**The event record is an ALLOW-LIST.** A key that is not on the list is refused, which is what makes "never accept an env / command-line / payload field" structural rather than a convention. The schema floor: `ts` (ISO-8601 UTC), `kind`, `event_id` (uuid4 hex), `instance_id`, `lane`, `steps_used`, `budget`, `ceiling`, `marker`, `evidence`.

**Metadata only — content-free.** Every value that reaches a file is an id, a counter, a timestamp, a kind, a marker or an evidence pointer. The guard's evidence pointer carries the thread/instance identity and — if a dispatch site ever provides one — a work-location path (capped at 256 chars). It NEVER carries file contents, command lines, message text, tool arguments or environment values. The secret guard refuses a credential-shaped value (whole or embedded, padded or not) and a credential-shaped KEY, and reports the field path, the shape and a sha256 **prefix** — never the value. (Example shape, AWS's own documentation example — `AKIAIOSFODNN7EXAMPLE` — is REJECTED by the guard; it is not a real key.)

**What the guard writes, and when.** On a trip: the durable event is written **FIRST** (and fsynced) — it survives the daemon — and only then does the turn end; the in-daemon parent report rides the terminal's content. The event's `kind` is the turn-budget kind, so an operator tells this terminator from the loop class's without reading the daemon's logs. On a report-mode crossing: an observation event of kind `turn_budget_report`, whose marker is `turn step budget observed (report mode)`.

**Refusals are loud, never silent.** A refused, failed or unavailable write is logged (ERROR for "durable event SKIPPED — observer_channel unavailable" and "durable event FAILED", WARNING for "durable event refused: reason=… path=…") and the channel's own typed reason codes are stable and machine-readable: `ok`, `no_install_root`, `volatile_releases_path`, `volatile_tmp_path`, `conflicting_path_arguments`, `invalid_path`, `forbidden_field`, `unexpected_field`, `credential_shape`, `invalid_field_type`, `value_too_long`, `snapshot_too_large`, `io_failed`.

**Two refusals that are by design, not failures.** A path inside a `releases/` subtree is refused — a file under `releases/<v>/` is silently deleted by the retention sweep, and this house lost a tool-usage digest exactly that way. A path under `/tmp` or any other tmpfs is refused — it is volatile by definition. If no install root can be resolved (no ancestor of the module or the working directory contains a `releases/` directory), the writer REFUSES with `no_install_root` rather than guessing a location.

**The parent report is evidence too.** On the ceiling-death path the error classifier mints the distinct type `turn_budget_exhausted` (never the opaque `runtime_error`) and the parent's report carries the `[TURN BUDGET EXHAUSTED]` block, which REPLACES the generic recovery hint: the generic hint's ladder ("revive it AT MOST ONCE", then "spawn a replacement") is actively wrong for a budget cut, because a replacement with the same budget hits the same wall. That type stays OUT of the critical-error set — severity `warning`: a budget cut is a deliberate terminus, not a fault.

**The "nothing happened" path.** With the shipped mode `report` there is never a `turn_budget_trip` — report mode does not cut. If the channel is empty, first confirm the durable-events switch: it ships `false`, so the channel stays empty until an operator turns it on. With the switch off, the evidence is the `[TURN-BUDGET] report:` INFO lines (bounded to the crossings) and, on a cut in `enforce`, the `[TURN-BUDGET] trip:` WARNING plus the parent report. Absence of a durable event is only meaningful when the switch is on.

## 7. Rollback

- **Migration delta:** zero. No table, no column, no migration. The counter rides the existing `SessionState` channels (`turn_step_baseline`, `turn_step_boundary_id`, `turn_step_budget_reported`, `turn_step_budget_trip_recorded`, `turn_step_drained_injection_ids`), all of which carry defaults so old checkpoints deserialize unchanged.
- The old binary coexists with the schema unchanged, and with the channel directory unchanged.
- **What survives:** the durable events already written (they are on disk, in the shared state directory); the settings in `config.yaml` / the env.
- **What is lost:** nothing, if you roll back by setting the budget to `0` (the guard goes inert and the channel keeps its history). If you roll back the BINARY, the `turn_budget_exhausted` classification and the `[TURN BUDGET EXHAUSTED]` guidance go with it, and a ceiling death reverts to the opaque `runtime_error` report — fix-loss-only, as usual.
- **No operator act beyond the knob + a restart.** No data migration, no cleanup of the channel directory (the events are evidence; leave them).

## 8. First real use

**The guard has never CUT a production turn.** It ships armed at 240 in `report` mode, so a promoted daemon measures every turn but never truncates one; the `enforce` path is unit-pinned only and has not been exercised in production. The guard core is now committed in this lane (the observer channel, the `turn_budget_exhausted` classification and the recursion multiplier in `33f6e1e7a`; the guard's graph/config/registry/dispatch changes and its two test suites in `e3d7905be`), but it is not in a released, promoted tree — and the multiplier that raises the long classes' ceiling is committed here without having landed in production (§4.14). The lane must not be relied upon to cut until the enforce path has been exercised on a live daemon.

**The CLASS it closes has been measured, and the measurement is the reason the guard exists.** The diagnosis counted **11 occurrences across 11 distinct instances in 6 days** — roughly two a day, not bad luck — every one of them a turn in which the `(tool, args)` signature never repeated: the maximum consecutive identical run was **1**, with zero duplicate signatures in the whole turn, so the loop detector never fired for any of them. Three occurrences were decoded from their Postgres checkpoints: 110 tool calls / 103 tool calls / 168 tool calls, i.e. roughly 300 / 300 / 336+ graph steps, with the third running **legitimately past the 300-step ceiling** — the legitimate band sits ABOVE the ceiling that was killing it. One occurrence ended with the parent's mission abandoned and the work lost; another reported nothing at all.

**What surprised:** the band is *above* the ceiling. The obvious "just raise the ceiling" fix moves the cliff rather than removing it, and it is contradicted by the measurement — a ceiling big enough for the longest legitimate turn still ends the next one in the same opaque way. That is why the guard's first release measures before it cuts.

## 9. Status

**Draft.** The honest gap line, section by section:

- **§1–§3 (mechanism, states, enablement):** verified against the tree at the lane worktree (`fix/turn-step-budget`; the lane implementation is committed as `e3d7905be`, on top of the observer-channel and multiplier commit `33f6e1e7a`). Every knob name, default, env key, restart requirement and refusal code was read out of the code, not from a brief. The per-agent resolver's four branches and its dispatch-site wiring were read symbol by symbol (`resolve_turn_step_budget`, `_resolve_turn_step_budget_for_meta`, `_process_message_with_tracking`), and re-verified at `e3d7905be`. **A READER MUST RE-CHECK THE LOAD-BEARING FACTS OFF THAT COMMIT.** Four facts carry this document's operator conclusions: the shipped default budget (240), the shipped mode (`report`), the per-agent resolver's WIRING at the dispatch site, and the resolver's FOUR precedence branches. Each was read out of a MOVING tree — the guard's core now sits in `e3d7905be` and this lane keeps committing on top of it — so re-verify them at the commit you are actually reading, not at `e3d7905be` (the commit this document was last re-verified against) and not in this document: `LimitsConfig.turn_step_budget` / `turn_step_budget_mode` / `turn_step_budget_by_agent` in `daemon/config.py`, `resolve_turn_step_budget` in `daemon/registry.py`, and `_resolve_turn_step_budget_for_meta` plus the `config["configurable"]["turn_step_budget"]` assignment in `daemon/services/instance_messaging.py`. Their pinned tests travel with them: `tests/unit/test_turn_step_budget_wiring.py` (the defaults, the dispatch-site capture, the clamp, the kill-switch).
- **§4 (the traps):** every entry names a failure this lane paid for or a review caught; items 1, 3, 4, 5 and 6 are house rules re-stated for this feature (the two entry points, the secret guard's documented limits, the fail-closed lock, the `__module__` guard, the net-new-reds gate).
- **§5 (verification & probe):** the probes are derived from the pinned unit contracts; **none of them has been run against a live daemon** — the shipped mode is `report`, so every enforce probe is vacuous until the mode is flipped; the report probe is the live one.
- **§6 (evidence discipline):** the channel's shape, cap, rotation, refusals and secret-guard behaviour are read out of the seam; the RAM guard's snapshot co-tenancy is asserted by the seam's own docstrings and pinned by the channel's test, but the RAM-guard publisher module is **not present in this tree** (see Appendix A).
- **§8 (first real use):** the guard has never cut in production. The CLASS evidence is measured and reproduced; the guard's own enforce behaviour is unit-pinned only.
- **Open items:** (a) the measured per-turn step distribution is still being collected — that is what `report` mode is for, and it is why the base is a provisional measurement threshold rather than a claim about any class's band; (b) the classes whose legitimate band is not yet known are the majority — most classes sit at the base, and a later release is meant to raise each on its own measured distribution; (c) the durable-events switch is OFF by default, so the channel is empty until an operator turns it on; (d) the secret guard cannot see numeric secrets, short credentials or a bare 32-hex string (§4.3) — a residual, not a fix; (e) the enforce path has not been exercised on a live daemon; (f) **the F1 docstring fix — the guard's episode-framing docstrings vs the ruled run-unit contract.** The ruled contract: the budget's unit is a RUN. The implementation's anchor logic still bounds the EPISODE (the baseline is anchored at the turn's opening message, so a resume with no new message continues the same measured span across the run boundary). **STATUS — the work has ALREADY BEGUN and is PARTLY COMMITTED:** the lane implementation commit `e3d7905be` carries `_is_turn_opening_message` and the predicate half of `_turn_step_progress` stating the RUN unit, while the resume-asymmetry paragraph in `daemon/graph.py::_turn_step_progress` and the `LimitsConfig.turn_step_budget` field description in `daemon/config.py` still state the episode reading. This item is therefore a matter of a COMMIT of the two remaining sites, not of a decision — it stays named, with its re-read warning, until they land; re-read them at the commit you are reading.

## 10. Source-of-truth pointers

- **Primary source files:** `daemon/graph.py` (the guard, the terminal, the counter, the install helper, `_effective_turn_step_budget` / `_effective_turn_step_mode`), `daemon/config.py` (`LimitsConfig` — the three knobs and the class table), `daemon/registry.py` (`resolve_turn_step_budget` — wired; `compose_agent_space_key` — the class label), `daemon/services/instance_messaging.py` (`_process_message_with_tracking` and `_resolve_turn_step_budget_for_meta` — the dispatch site), `daemon/__main__.py` and `daemon/api.py` (the two installs), `daemon/services/observer_channel/` (`__init__.py`, `writer.py`, `reader.py` — the durable channel), `daemon/services/message_processing_errors.py` (the `turn_budget_exhausted` classification), `daemon/services/error_reporting.py` (the `[TURN BUDGET EXHAUSTED]` guidance).
- **Tests (the pinned contracts):** `tests/unit/test_turn_step_budget_guard.py` (the guard), `tests/unit/test_turn_step_budget_wiring.py` (the defaults, the dispatch-site wiring, the clamp, the kill-switch), `tests/unit/services/test_observer_channel.py` (the channel; `TestSharedStateDirResolution` is the layout witness), `tests/unit/test_recursion_error_classification.py`, `tests/unit/test_developer_recursion_multiplier.py`.
- **The measurement that justifies the feature:** `.agents/shared/diagnostics/2026-12-08-sonic-leader-recursion-ceiling-diagnosis.md` (the census, the three decoded victims, the loop-detector inventory, the guard recommendation).
- **The house rules this guideline leans on:** `.agents/tester/rules/ensure.md` (the `red-at-base ≠ net-new` proof form) and `.agents/tester/skills/whole-tree-base-proven-diff/`, `.agents/tester/skills/failed-digest-equality-gate/`.
- **The guidelines directory itself:** `docs/guidelines/README.md` (what a guideline is and its lifecycle), `docs/guidelines/TEMPLATE.md` (this file's shape).
- **Release / board / note refs:** none yet — the lane has no release cut, no board item and no critical note as of this draft; add them here when they land (the guideline is the index; it never duplicates board content).

---

## Appendix A — Known discrepancies (earlier draft / brief vs. code)

Recorded rather than smoothed over; **the code wins**.

1. **The earlier draft said the guard ships OFF with a budget of `0`. The code ships 240.** `LimitsConfig.turn_step_budget` is `Field(default=240, ge=0)` (`daemon/config.py`), and `tests/unit/test_turn_step_budget_wiring.py::test_defaults` pins `LimitsConfig().turn_step_budget == 240` and the class table. The mode ships `report` and the durable switch ships `false`. So the guard is ARMED and MEASURING, not inert; the only thing it does not do until an operator acts is CUT. Every "shipped OFF" sentence in the earlier draft was wrong.
2. **The earlier draft said the per-agent resolver was inert. It is wired.** `daemon/services/instance_messaging.py::_resolve_turn_step_budget_for_meta` calls `daemon.registry.resolve_turn_step_budget` from the production dispatch site (`InstanceMessagingService._process_message_with_tracking`) and writes the result into `config["configurable"]["turn_step_budget"]`. The pinned proof is `tests/unit/test_turn_step_budget_wiring.py`, which captures the dispatch config for `developer` (1008) and `leader` (240) and asserts the clamp and the kill-switch through the production path.
3. **The earlier draft described three precedence branches. There are four.** The fourth is the operator class table (`limits.turn_step_budget_by_agent`), which sits between the absolute value and the multiplier. The order is: absolute `meta.json` knob → class table → multiplier → base, with the zero-base kill-switch first and the ceiling clamp last.
4. **The earlier draft cited a proposed release-1 operating budget as if it were a live number. It is not shipped.** That figure exists only as a test-file proposal constant (`PROPOSED_BUDGET` in `tests/unit/test_turn_step_budget_guard.py`); no shipped config carries it. The shipped base is **240**, and the concrete class table is the one in §3.
5. **The ruled contract and the implementation differ on the budget's unit — the gap is a NAMED OPEN ITEM.** The RULED contract: the budget's unit is a RUN, the same unit as `recursion_limit`. The implementation currently bounds the EPISODE: `daemon/graph.py::_turn_step_progress` anchors the baseline at the turn's opening message, and a resume that carries no new message continues the same measured span across the run boundary, while `recursion_limit` itself resets per run. The guard's own docstrings carry both framings — the turn-opening predicate states the RUN unit, while the resume-asymmetry paragraph in `daemon/graph.py::_turn_step_progress` and the `LimitsConfig.turn_step_budget` field description in `daemon/config.py` still state the episode reading — and the F1 docstring fix, aligning the remaining episode-framing docstrings with the ruled contract, is tracked as an open item in §9 — the work has already begun and is partly committed (the lane implementation commit `e3d7905be`), so the item is a matter of a commit of the two remaining sites rather than of a decision. This document does not settle it: a committed assertion of a contract scheduled to change is a snapshot of a moving tree. The operator-facing consequence is unchanged under either reading, and is what §4.17 states: a mid-turn injection is not a new run and does not re-anchor, a delegated task delivered as a NEW message opens a turn, and a resume continues the measured span.
6. **The guard test file's own header still says "the resolver's three precedence branches".** That is a stale test-file comment (the resolver has four branches); the test bodies themselves exercise the four-branch precedence correctly. This lane may not edit tests, so it is recorded here rather than fixed in place.
7. **The `graph_recursion_limit` value is 300 today, but the field default is 100.** `LimitsConfig.graph_recursion_limit` defaults to 100; the shipped `config.yaml` carries `graph_recursion_limit: 300`. Cite the yaml value as today's value, and remember the four budget-table classes multiply it to 2100.
8. **There is no turn-budget marker constant in `daemon/constants.py`.** The marker vocabulary lives in `daemon/graph.py` (`TURN_BUDGET_TERMINAL_ID_PREFIX`, `TURN_BUDGET_REPORT_KIND`) and in `daemon/services/observer_channel/writer.py` (`KIND_TURN_BUDGET_TRIP`, `KIND_LOOP_TERMINATION`). The new import from `daemon/constants.py` in this lane is `is_internal_stamped_source` — the enqueue lane's canonical internal-stamped-source predicate, reused so the turn-opening classifier cannot drift from the stamper.
9. **The RAM guard's publisher is not in this tree.** The seam's docstrings name `daemon/services/ram_guard/publisher.py` as the co-owner of `state.json`; the `ram_guard` package in this tree has no publisher module (`__init__.py`, `ceiling.py`, `errors.py`, `events.py`, `guard.py`, `ladder.py`, `tree_reader.py`, `verdict.py`) and writes no `state.json`. The shared-directory contract itself is real and pinned — `STATE_SUBDIR` is `.agents/shared/state` and the channel's test asserts the production-shaped resolution lands there — but today the observer channel is the only writer of that directory.
