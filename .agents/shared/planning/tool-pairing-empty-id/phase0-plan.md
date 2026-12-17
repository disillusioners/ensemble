# Phase 0 — Pre-flight (U1 canary FIRST + seam re-verification + base red-set) — **v6 (REVISED IN PLACE)**

**Status:** **v6 (in place) — anchor correction only: boot INFO `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD). No design change.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) | T0.11 | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **INCONCLUSIVE retry bound (W1 note 3)** — T0.0/AC0.0: INCONCLUSIVE is retried **max 3 attempts**; after 3 ⇒ **STOP and report to the leader as BLOCKED** (a terminal third state — neither REFUSED nor ACCEPTED; P1–P6 do not start until the leader rules); the dev proxy config is sourced from the lane's dev env fence at process start and never echoed (name + sha256 prefix only) | T0.0 (the INCONCLUSIVE taxonomy + hygiene sentence) · AC0.0 | W1 note 3 |
| 2 | **AC0.2 expected set (W1 note 7)** — `git status --short` must tolerate the untracked planning dir **AND** the approver-lane artifacts: the untracked `.agents/approver/tool-pairing-empty-id-tracking.md`, any untracked `.agents/approver/active.md.displaced-*` copies, and the tracked `.agents/approver/active.md` carrying approver-lane modifications (it shows as `M`, not `??`) — the exact expected set is stated in AC0.2 and T0.2 | AC0.2 · T0.2 | W1 note 7 |
| 3 | **T0.11 insertion-point template (W2 note 1)** — `daemon/config.py:9525-9560` is the symptom-repair getters' range at HEAD (no `ENSEMBLE_TOOL_PAIRING_*` env exists there); the switches are INSERTED, never overwriting | T0.11 | W2 note 1 |

## Changelog v4

**No v4 body change in this file.** The v4 delta (BLK-1 L1b + BLK-1b rows M41-M45, BLK-2 T-16 corpus, W1 dropped_stray_ids, W2 disjoint switch ranges, W3 D44, S1 carried-TM uuid4, S2 :548 anchor, S3 sibling field in the OFF column, S4 M16 full condition, the ledger closure) lands in the files named per row in `plan-overview.md` Changelog v4. This file's v3 content is unchanged and is NOT regressed.

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F15** — the U1 canary now declares a **minimal `tools` array** whose single function's name matches the tool_call's name (`ping` / `{}` args / the matching `tool` message), and the **verdict taxonomy** is fixed: **ACCEPTED** (2xx, no pairing-400) · **REFUSED** (400 whose body matches the **pairing family**) · **INCONCLUSIVE** (anything else ⇒ **retry, NEVER stop**). **Only a pairing-body refusal stops the lane** | T0.0 · AC0.0 | F15 |
| 2 | **F19** — the scheduling-freedom paragraph: once the canary is **ACCEPTED**, **P2 and P3 MAY be implemented and unit-tested during T0.5's base measurement**; the **base leg never runs concurrently** with an implementation; P1/P4/P5/P6 stay gated; **REFUSED** ⇒ STOP; **INCONCLUSIVE** ⇒ retried | the F19 paragraph under "Nothing in this phase may modify `daemon/`…" | F19 |
| 3 | **F14** — the `:918` sweep anchor is corrected to **`:947`** in the seam checklist this phase runs (`test-plan.md` §0.8); `:918` is inside the W4 docstring | T0.1 (the seam re-verification) · exit-evidence greps | F14 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **T0.0 — the U1 acceptance canary is now the FIRST task of the whole lane**, and P1–P6 are **gated** on it | U1 was under-weighted: no synthetic `tool_call_id` has ever shipped from this fleet, and the plan's entire risk mitigation ("the kill-switch bounds it") is retrospective. A one-call canary converts the lane's single flipping assumption into evidence **before** any code is written | leader U1 gate; A-M2 |
| 2 | **T0.3 records "U2 capture: NOT OBTAINED"** unless a live body is actually captured | Zero hits for the three literals across six daemon log files (Dec 15–16 window); the plan must not imply otherwise | A-M8 / U2 / U14 |
| 3 | **T0.10 added** — record the five-site census as the **agent-loop** census and the Watchover send as the escaped path | The census was true for `current_llm.` but presented as a *send* census | D-D, A-M7 |
| 4 | **T0.11 added** — confirm both kill-switch install sites and that the switches are **boot-time** | A U1 refusal needs a restart, not a flag flip | A-M1 / D5 |
| 5 | Choke-point citation corrected to `graph.py:696` | v1 cited `:677`; the heal call is `:696` (probe short-circuit `:689-690`) | A-M10 |

**Objective:** before a single line of daemon code changes — (i) prove the gateway accepts the id shape the whole lane depends on; (ii) re-verify EVERY seam this plan touches at HEAD; (iii) record honestly that the provider literals were not captured; (iv) MEASURE the baseline red-set so the later "net-new = 0" claim rests on a real measurement.

**Depends on:** —
**Owns:** no production file edits. Produces: the canary verdict, a pre-flight evidence note, and the base FAILED-digest artifacts.

**Nothing in this phase may modify `daemon/`, `tests/`, or `scripts/`.** Read-only against the lane worktree, plus one throwaway detached worktree for the base measurement, plus the one canary call.

**F19 — scheduling freedom inside the canary gate (v3).** Once the canary verdict is **ACCEPTED**, **P2** (the W4 hunks) and **P3** (the classifier hunks) **MAY be implemented and unit-tested during T0.5's base measurement** (up to ~90 min) — those hunks are id-shape-independent and do not depend on the base measurement's result. The **base leg itself never runs concurrently with any implementation** (D28: base first, never concurrent); **P1, P4, P5, P6 stay gated** on the canary **and** the base measurement. On **REFUSED** the lane STOPS at P0 — no phase starts, no strip-mode pre-build. An **INCONCLUSIVE** verdict is **retried**, never treated as REFUSED.

---

## 1. Tasks

| ID | Task | Exact action (no code) | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| **T0.0** | **U1 ACCEPTANCE CANARY (BLOCKING GATE for P1–P6)** | **LEADER AMENDMENT A3 / D48 (2026-12-17): the request MUST carry a minimal leading user turn** (the real wire shape) before the assistant tool_call + matching tool message — the user-less two-message list is provider-illegal (400 `upstream_error_code 1214`, structural ⇒ INCONCLUSIVE, not REFUSED). Make **one** minimal, credential-hygienic call through the **dev** proxy config proving the gateway accepts a `call_`+24-hex pair: a leading `{"role":"user","content":"<short>"}` message, an assistant message carrying ONE `tool_call` with id `call_<24 lowercase hex>` and a matching `tool` message carrying the same `tool_call_id`, no project data. **The request MUST declare a minimal `tools` array** whose single function's name matches the tool_call's name (a gateway that validates tool_call names against a declared `tools` array rejects for an UNRELATED reason otherwise — a false REFUSED/ACCEPTED): `tools = [{"type":"function","function":{"name":"ping","description":"returns pong","parameters":{"type":"object","properties":{},"additionalProperties":False}}}]`, the tool_call `{"id":"call_<24hex>","type":"function","function":{"name":"ping","arguments":"{}"}}`, and the tool message `{"role":"tool","tool_call_id":"call_<24hex>","content":"pong"}`. **Verdict taxonomy (exact):** **ACCEPTED** = HTTP **2xx** and no pairing-400; **REFUSED** = HTTP **400** whose body matches the **pairing family** (the `ToolPairingInvalidError` family strings); **INCONCLUSIVE** = **anything else** (a 4xx/5xx that is not a pairing body, a timeout, a connection error) ⇒ **RETRY, NEVER STOP — with a bound (v5): max 3 attempts; after 3 INCONCLUSIVE verdicts ⇒ STOP and report to the leader as BLOCKED, a terminal third state that is neither REFUSED nor ACCEPTED (P1–P6 do not start until the leader rules)**. **Only a pairing-body refusal (REFUSED) stops the lane.** Record: the id used, the status, the response's finish/stop reason, and the time. Hygiene: the dev proxy config is **sourced from the lane's dev env fence (`ENSEMBLE_SELF_ENV=dev`) at process start and is NEVER echoed** (no bare `env`; values recorded as name + sha256 prefix only), payload minimal. **If the gateway REFUSES ⇒ STOP and report; P1–P6 do not start; do NOT pre-build strip-mode** — the leader rules on the fallback | dev proxy config | — | R1 | AC0.0 |
| T0.1 | Re-verify the seam inventory at HEAD | Run the pasteable greps/seds of `test-plan.md` §0 and record their OUTPUT (not a summary). Any drift ⇒ STOP and report before any edit | read-only | T0.0 | R5 | AC0.1 |
| T0.2 | Confirm worktree identity and cleanliness | `git rev-parse HEAD` (expect `f7149382f…`); `git status --short` (expect EXACTLY the v5 set: the untracked planning dir `.agents/shared/planning/tool-pairing-empty-id/` **plus the approver-lane artifacts** — the untracked `.agents/approver/tool-pairing-empty-id-tracking.md`, any untracked `.agents/approver/active.md.displaced-*` copies, and the **tracked** `.agents/approver/active.md` modified by the approver lane; **nothing else**); `git describe --tags --exact-match HEAD`; `git log --oneline -3` | read-only | T0.0 | — | AC0.2 |
| T0.3 | Capture live 400 bodies for U2 (**best-effort; expected to fail**) | Search the daemon's own logs (`ens_system_log_search`) across the **six** files in the Dec 15–16 window for the 2013 family (`duplicate tool_call id`, `tool result`, `tool call id`, `2013`). Record every distinct body verbatim (redacted). **If nothing is found — which is the expected outcome — record the literal sentence `U2 capture: NOT OBTAINED` and the file range searched.** Never paraphrase an inferred body as a live one | read-only | T0.2 | R14 | AC0.3 |
| T0.4 | Build the throwaway DETACHED base worktree + per-tree venv | `uv venv --python 3.13` THEN `uv sync --frozen` (a bare `uv sync --frozen` uses the DEFAULT interpreter — POK `uvsync-01-default-interpreter-drift`); assert the import resolves INSIDE the tree; probe `git check-ignore -v .venv` (a shared `.venv` symlink is IGNORED — POK `bind-mut-02`) | `/tmp` scratch | T0.2 | — | AC0.4 |
| T0.5 | MEASURE the base red-set (Tier 2 whole-tree, BASE LEG FIRST) | Whole-tree collection + execution in the BASE worktree exactly as `test-plan.md` §4.2 specifies (identical command both legs, `--collect-only` slicing proof, collection ignoring `tests/packs` and `tests/e2e/test_context_injection_hybrid.py`, node list via `grep '::'`). Capture the FAILED/ERROR digest in **BARE-ID** form and record `(form, sha256)` | base worktree | T0.4 | — | AC0.5 |
| T0.6 | Record the base leg's provenance | base sha; merge-base == BASE; collected/pass/fail/error; wall clock; shard plan; per-shard timeout; digest path + sha; collection-ignore proof | pre-flight note | T0.5 | — | AC0.6 |
| T0.7 | Confirm the version-bump set | `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482` carry `0.32.82`; `tests/test_api.py:227` ASSERTS it; `frontend/package.json:3` is `"0.0.0"` (FE does not carry the project version) | read-only | T0.2 | R10 | AC0.7 |
| T0.8 | Confirm the stage disk gate already ships | `scripts/upgrade/stage.sh:249` calls `_stage_disk_headroom_gate` and exits 78 on refusal; `lib.sh:2426` defines it with `STAGE_DISK_MIN_AVAIL_BYTES_DEFAULT=12884901888` | read-only | T0.2 | R12 | AC0.8 |
| T0.9 | Confirm no migration is added | The plan's file table lists no `daemon/migrations/versions/*.sql` ⇒ the tag-to-tag delta is EMPTY ⇒ `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate at P6 | read-only | T0.2 | — | AC0.9 |
| T0.10 | Record the send-path census honestly | Assert the **five** `current_llm.invoke` sites (agent-loop census) AND the **escaped** Watchover `llm.invoke` at `daemon/graph.py:13701` (+ the empty-`tool_call_id` mint at `:14300`). State that the escaped path is out of this lane's fence (D-D) and that its failure mode is bounded (fail-closed verdicts `:13757-13777`, not a brick) | read-only | T0.2 | — | AC0.10 |
| T0.11 | Confirm both kill-switch install sites | Assert the two switches resolve at **config-resolution** time (boot-time) and install once — `daemon/config.py` `:9525-9560` (**an INSERTION-POINT template: those ranges are the symptom-repair getters at HEAD — `get_symptom_repair_ladder_enabled` starts at `:9525`; NO `ENSEMBLE_TOOL_PAIRING_*` env exists at HEAD; the two switch getters are INSERTED, never overwriting**) and `:11579-11585` (install + boot INFO). Record that **a U1 refusal needs a restart, not a flag flip** | read-only | T0.2 | — | AC0.11 |
| T0.12 | Confirm the classifier channel seam | Assert the matcher call at `:1003` sits INSIDE `except openai.BadRequestError` (`:990`), and that the bare-`APIError` branch (`except openai.APIError` `:1035`) has the insertion slot after the usage-limit check (`:1052`) and the transient wrapper (`:1055-1058`), immediately before the terminal log+raise (`:1059-1060`) | read-only | T0.2 | R14 | AC0.12 |

---

## 2. Acceptance criteria

| ID | Criterion |
|---|---|
| **AC0.0** | The canary was executed on the dev proxy config, minimally and credential-hygienically, **with a minimal leading user turn (A3 / D48) and a declared `tools` array whose function name matches the tool_call**; the result is recorded as **ACCEPTED** (2xx, no pairing-400), **REFUSED** (400 whose body matches the pairing family) or **INCONCLUSIVE** (anything else ⇒ retry, NEVER stop). **Only a pairing-body refusal (REFUSED) ends the phase** with a STOP report and no further phase starts. No credential value appears anywhere in the record (names + sha256 prefixes only) |
| AC0.1 | Every seam row in `plan-overview.md` §5.3/§6 has a recorded, pasteable verification output at HEAD; any drift is reported BEFORE an edit |
| AC0.2 | HEAD == `f7149382f813725f63fcd339fa36940b70b636d9`; `git status --short` shows **EXACTLY this expected set (v5)**: (1) the untracked planning dir `.agents/shared/planning/tool-pairing-empty-id/`; (2) the approver-lane artifacts — the untracked `.agents/approver/tool-pairing-empty-id-tracking.md`, any untracked `.agents/approver/active.md.displaced-*` copies, and the **tracked** `.agents/approver/active.md` carrying approver-lane modifications (an `M` line, not `??`); **anything ELSE untracked or modified ⇒ STOP and report**; the tag-exact-match result is recorded |
| AC0.3 | The note states either captured live bodies (verbatim, redacted) or the literal **`U2 capture: NOT OBTAINED`** plus the searched file range — never an inferred body presented as live |
| AC0.4 | The base worktree is DETACHED and throwaway, has its OWN `.venv` (`uv venv --python 3.13` + `uv sync --frozen`), and the in-tree import assertion passed |
| AC0.5 | A BASE-LEG digest exists in BARE-ID form with a recorded `(form, sha256)`, plus collected/pass/fail/error counts and the collection-ignore proof |
| AC0.6 | The base record contains everything P5 needs to re-run the IDENTICAL command on the fix leg |
| AC0.7 | The version set is confirmed as exactly the five files; the FE files are recorded as assert-UNCHANGED |
| AC0.8 | The 12 GiB gate is confirmed present at `stage.sh:249` / `lib.sh:2426`; no second gate is added |
| AC0.9 | No migration file is added by the lane |
| AC0.10 | The send census names the five agent-loop sites **and** the escaped Watchover send, with the deferral stated |
| AC0.11 | Both kill-switches' install sites are recorded, and the boot-time semantics are stated |
| AC0.12 | The classifier channel seam is recorded with its precise insertion slot (after `:1052`/`:1055-1058`, before `:1059`) |

---

## 3. Tests owned

None. P0 PRODUCES: the canary verdict (consumed by P1-P6's start gate), the base-leg digest (consumed by P5), and the "U2 NOT OBTAINED" record (consumed by P3's PROVISIONAL labels).

## 4. Risks carried

- **R1** — the canary IS the mitigation; a REFUSED verdict stops the lane.
- **R12** — T0.8 only confirms the mechanism's presence; actual headroom is measured at P6.
- **R14** — T0.3's failure is expected and recorded, not worked around.

## 5. Exit evidence (pasteable)

```
git -C /home/nea/ensemble-src-wt-tool-pairing-empty-id rev-parse HEAD
git -C /home/nea/ensemble-src-wt-tool-pairing-empty-id status --short
grep -n "_ensure_full_history_pairing(" daemon/graph.py
grep -n "current_llm.invoke(\|llm.invoke," daemon/graph.py
grep -n "_w2_report\|_w2_compact_report\|pairing_synthesized_msgs\|pairing_remove_sentinels\|outgoing = \[" daemon/graph.py
grep -n 'if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):' daemon/graph.py
sed -n '11780,11796p' daemon/graph.py
grep -n "if not tool_calls:\|for tc in tool_calls" daemon/tool_pairing_history.py
grep -n "except openai.BadRequestError\|except openai.APIError\|_pairing_sig = _matches_pairing_invalid\|if _matches_usage_limit\|wrapper = classify_transient_apierror_body\|Non-retryable API error" daemon/llm_error_classifier.py
grep -n "0\.32\.82" pyproject.toml daemon/__init__.py uv.lock tests/test_api.py
grep -n "_stage_disk_headroom_gate" scripts/upgrade/stage.sh scripts/upgrade/lib.sh
```

The pre-flight note must carry the OUTPUT of each, not a summary of it — plus the canary receipt and the literal `U2 capture: NOT OBTAINED` (or the captured bodies).
