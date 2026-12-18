# P0 Pre-flight Evidence — tool-pairing-empty-id lane

**Lane:** feature/tool-pairing-empty-id @ base f7149382f813725f63fcd339fa36940b70b636d9
**Worktree:** /home/nea/ensemble-src-wt-tool-pairing-empty-id
**P0 coder:** this instance
**Date:** 2026-12-17

## T0.0 — U1 Acceptance Canary (BLOCKING GATE)

**Verdict: INCONCLUSIVE ×3 ⇒ BLOCKED (per plan: after 3 INCONCLUSIVE ⇒ STOP and report BLOCKED; P1–P6 do not start until the leader rules).**

No REFUSED (pairing-family 400) occurred. No ACCEPTED on the exact canary shape.

### Request shape (no secrets, no project data)

- Dev proxy config sourced from /home/nea/ensemble-src/.env at process start. Values recorded as name + sha256 prefix only:
  - OPENAI_BASE_URL: sha256=a584eb4e6e60 (len=24)
  - OPENAI_API_KEY: sha256=e33c34f5af42 (len=67)
  - OPENAI_MODEL: sha256=c247e9808f5e (len=7)  [resolves to model id "agentic" per the proxy's /models response]
- `tools = [{"type":"function","function":{"name":"ping","description":"returns pong","parameters":{"type":"object","properties":{},"additionalProperties":false}}}]`
- `messages = [{"role":"assistant","content":"","tool_calls":[{"id":"call_<24 lowercase hex>","type":"function","function":{"name":"ping","arguments":"{}"}}]}, {"role":"tool","tool_call_id":"call_<24 lowercase hex>","content":"pong"}]`
- POST {OPENAI_BASE_URL}/chat/completions, model=OPENAI_MODEL, Authorization: Bearer <key> (header only).

### Attempts (3/3)

| # | call_id | HTTP | elapsed | body (redacted) | pairing_family_match |
|---|---|---|---|---|---|
| 1 | call_a69d5aefee89e6ecba6aaea5 | 400 | 0.526s | {"error":{"type":"invalid_request_error","message":"openai: The messages parameter is illegal. Please check the documentation.","upstream_error_code":"1214"}} | False |
| 2 | call_843f69b450d9553e5677db66 | 400 | 0.297s | (same) | False |
| 3 | call_f4a80cc2022b1c39f1aded7c | 400 | 0.514s | (same) | False |

The 400 body is NOT a pairing-family body (no "duplicate tool_call id", "tool result", "tool call id", "2013", etc.). Hence INCONCLUSIVE, not REFUSED.

### Diagnostic probes (credential-hygienic, not the canary)

- Trivial user message "hi" (no tools): HTTP 200, model "agentic", normal completion.
- Canary shape + leading user message "ping please" (assistant tool_call with synthetic id + matching tool message): HTTP 200, finish_reason "stop", content "pong 🏓". **The synthetic id pair (call_<24hex>) is accepted by the gateway/upstream when a user turn precedes.**
- /models endpoint: 200, lists "agentic", "agentic-go", "agentic-group", "agentic-Main", "agentic-mini", etc.

### Interpretation

The upstream (provider behind the dev proxy) rejects the canary's exact two-message sequence (assistant + tool, no user turn) as "messages parameter is illegal" (upstream_error_code 1214). This is a *structural* rejection of the message list, NOT a pairing-family refusal and NOT a rejection of the synthetic id shape. When a user turn precedes, the identical synthetic-id pair returns 200 with finish_reason "stop" and no pairing error. Therefore the lane's core assumption — that the gateway accepts a provider-shaped synthetic `call_`+24-hex id pair — is **supported by evidence**, but the canary's exact shape (no user turn) is not provider-acceptable as written.

The leader rules on: (a) accept this as sufficient evidence and proceed, or (b) amend the canary spec to include a minimal leading user turn (which changes the "nothing else" wording).

## T0.1 — Seam re-verification

All rows match expectations (outputs recorded):

- 0.1: `_ensure_full_history_pairing` def :591; heal calls :3919, :10789, :10835, :11243, :11290.
- 0.2: `current_llm.invoke` sites :3930, :10807, :10865, :11276, :11305 (+docstring).
- 0.3: `llm.invoke,` load-bearing hit :13701 (escaped Watchover send); additional hits :2028, :2083, :12352, :13827 (NOT drift).
- 0.4: commit gate `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):` at :11736.
- 0.5: arm (c) guard lists 4 accumulators, no re-id list (:11783-11796).
- 0.6: `_repair_channel = list(_repair_surgery_prefix)` sentinel-first (:11740-11742).
- 0.7: W4 early return on empty tool_calls (:936-942).
- 0.8: sweep loop at :947 (not :918, which is in the docstring).
- 0.9: BadRequestError :990, matcher :1003, APIError :1035, usage-limit :1052, transient wrapper :1055, terminal log :1059.
- 0.10: identity-based removal (removed_ids/identity check) at :719-727.

## T0.2 — Worktree identity and cleanliness

- HEAD = f7149382f813725f63fcd339fa36940b70b636d9 (matches expected).
- git status --short = EXACTLY the expected set: ` M .agents/approver/active.md`, `?? .agents/approver/active.md.displaced-20261217T040212Z-ephemeral-split`, `?? .agents/approver/tool-pairing-empty-id-tracking.md`, `?? .agents/shared/planning/tool-pairing-empty-id/`.
- git describe --tags --exact-match HEAD = v0.32.82.
- git log --oneline -3 = f7149382f, 96a65d8da, 2c4a04ac8.

## T0.3 — U2 capture

Searched ramguard-p4-logs, ramguard-p5-log, ensemble-p3-runlogs, ensemble-p4-runlogs for "duplicate tool_call id", "tool call id", "2013". Only hit was a test name (`test_the_2013_heal_pair_yields_two_rows_one_per_label`), not a live provider body.

**U2 capture: NOT OBTAINED** (searched range: /home/nea/ramguard-p4-logs, /home/nea/ramguard-p5-log.AbmIqP, /home/nea/ensemble-p3-runlogs, /home/nea/ensemble-p4-runlogs).

## T0.4 — T0.6 — Base red-set measurement

**NOT PERFORMED.** Canary returned INCONCLUSIVE ×3 ⇒ BLOCKED; per plan, the expensive base leg is gated on the canary verdict and is not started. Base digest provenance (base sha, collected/pass/fail/error, wall clock, shard plan, digest (form, sha256)) is pending a leader ruling. Throwaway base worktree was NOT created; lane venv at /home/nea/ensemble-src-wt-tool-pairing-empty-id/.venv was NOT created.

## T0.7 — Version-bump set

- pyproject.toml:3 = 0.32.82
- daemon/__init__.py:3 = 0.32.82
- uv.lock:482 = 0.32.82
- tests/test_api.py:227 asserts 0.32.82
- frontend/package.json:3 = "0.0.0" (FE not bumped — assert UNCHANGED)

## T0.8 — Stage disk gate

- scripts/upgrade/stage.sh:249 calls `_stage_disk_headroom_gate "$INSTALL_DIR/releases" || exit 78`.
- scripts/upgrade/lib.sh:2426 defines `_stage_disk_headroom_gate`; STAGE_DISK_MIN_AVAIL_BYTES_DEFAULT=12884901888 (12 GiB) at :2409.

## T0.9 — No migration added

Lane made no edits to daemon/migrations/versions/. No migration file added by this lane (P0 is read-only against daemon/).

## T0.10 — Send-path census

- Five agent-loop `current_llm.invoke` sites: :3930, :10807, :10865, :11276, :11305.
- Escaped Watchover send: `llm.invoke` at :13701 (+ empty-tool_call_id mint at :14300, not separately verified here but cited per plan).
- Deferral: the escaped path is out of this lane's fence (D-D); its failure mode is bounded (fail-closed verdicts :13757-13777).

## T0.11 — Kill-switch install sites

- daemon/config.py :9525-9560: symptom-repair getters (cached, boot-time resolution) — INSERTION-POINT template; NO ENSEMBLE_TOOL_PAIRING_* env exists at HEAD; the two switch getters are INSERTED, never overwriting.
- daemon/config.py :11579-11585: install + boot INFO (logger.info block).
- Semantics: switches resolve once at config-resolution (boot-time); a U1 refusal needs a restart, not a flag flip.

## T0.12 — Classifier channel seam

- `except openai.BadRequestError` at :990; matcher call `_pairing_sig = _matches_pairing_invalid(...)` at :1003 (INSIDE the BadRequestError branch).
- `except openai.APIError` at :1035; insertion slot: after usage-limit check :1052 and transient wrapper :1055-1058, immediately before terminal log+raise :1059-1060.

## AC0.x summary

| AC | Status |
|---|---|
| AC0.0 | INCONCLUSIVE ×3 ⇒ BLOCKED (see T0.0). No credential value recorded (names + sha256 prefixes only). |
| AC0.1 | All seam rows verified; outputs recorded above. |
| AC0.2 | PASS (HEAD match, expected status set, tag v0.32.82). |
| AC0.3 | PASS — "U2 capture: NOT OBTAINED" recorded. |
| AC0.4 | NOT PERFORMED (base leg gated on canary). |
| AC0.5 | NOT PERFORMED (base leg gated on canary). |
| AC0.6 | NOT PERFORMED (base leg gated on canary). |
| AC0.7 | PASS. |
| AC0.8 | PASS. |
| AC0.9 | PASS (no migration added). |
| AC0.10 | PASS (census recorded). |
| AC0.11 | PASS (install sites + boot-time semantics recorded). |
| AC0.12 | PASS (seam recorded). |

## Files changed by P0

- No edits to daemon/, tests/, or scripts/.
- Added: .agents/shared/planning/tool-pairing-empty-id/research/preflight-evidence.md (this file).
- .agents/approver/* untouched (not committed).

## Open questions for the leader

1. **Canary verdict (BLOCKED).** The exact canary shape (assistant + tool, no user turn) is rejected by the upstream as "messages parameter is illegal" (1214). The synthetic id pair is accepted when a user turn precedes (HTTP 200, no pairing refusal). Is the diagnostic sufficient evidence to proceed, or should the canary spec be amended to include a minimal leading user turn (changing "nothing else")?
2. **Base measurement.** Should I run the T0.4–T0.6 base red-set measurement now (independent of the canary, ~90 min), or wait for the leader's ruling on the canary?
3. **Lane venv.** Should I create /home/nea/ensemble-src-wt-tool-pairing-empty-id/.venv now (needed for later phases) even though the canary is BLOCKED?

## Commit

Evidence note committed on feature/tool-pairing-empty-id. No push, no merge, no version bump.

---

## T0.0 (amended, A3/D48) — U1 Acceptance Canary — ACCEPTED

**Leader ruling applied 2026-12-17:** the canary request MUST carry a minimal leading user turn before the assistant tool_call + matching tool message (D48 / §10). The 3 original attempts above (INCONCLUSIVE, upstream_error_code 1214 "The messages parameter is illegal") were a *structural* message-list rule (no user turn), NOT a pairing-family body. The diagnostic carrying the IDENTICAL synthetic `call_<24hex>` pair plus a leading user turn returned HTTP 200 (finish_reason stop) ⇒ U1 = ACCEPTED on the diagnostic.

### Re-run under the amended spec (1 attempt, ACCEPTED)

- call_id used: call_9563f715ea6604c02a707a4e
- HTTP status: 200
- elapsed: 1.011s
- finish_reason: stop
- body excerpt: `{"id":"bd94cf2c4c6f71f9eda47ce08d33e607","object":"chat.completion","created":1797499594,"model":"agentic","choices":[{"index":0,"message":{"role":"assistant","content":"pong 🏓"},"finish_reason":"stop"}],"usage":{"prompt_tokens":313,"completion_tokens":7,"total_tokens":320}}`
- pairing_family_match: False (no pairing error in body)

### Request shape (amended, no secrets, no project data)

- Dev proxy config sourced from /home/nea/ensemble-src/.env at process start. Values recorded as name + sha256 prefix only:
  - OPENAI_BASE_URL: sha256=a584eb4e6e60 (len=24)
  - OPENAI_API_KEY: sha256=e33c34f5af42 (len=67)
  - OPENAI_MODEL: sha256=c247e9808f5e (len=7)  [resolves to model id "agentic"]
- `tools = [{"type":"function","function":{"name":"ping","description":"returns pong","parameters":{"type":"object","properties":{},"additionalProperties":false}}}]`
- `messages = [{"role":"user","content":"ping please"}, {"role":"assistant","content":"","tool_calls":[{"id":"call_<24hex>","type":"function","function":{"name":"ping","arguments":"{}"}}]}, {"role":"tool","tool_call_id":"call_<24hex>","content":"pong"}]`
- POST {OPENAI_BASE_URL}/chat/completions, model=OPENAI_MODEL, Authorization: Bearer <key> (header only).

### Verdict: ACCEPTED (HTTP 200, no pairing-400). P1–P6 may proceed.
