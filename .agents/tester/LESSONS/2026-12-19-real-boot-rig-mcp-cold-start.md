# Fresh-HOME real-boot rigs: MCP builtin cold start stalls MAIN >60 s (harness POST timeouts)

Date: 2026-12-19 · RED harness `tests/e2e/live_view_notify_real_creator.py`

## What happened
Run 1 of the official RED evidence died pre-verdict: `UNEXPECTED ERROR: TimeoutError: timed out` at 122 s — the mappings POST (60 s client default) fired while MAIN was stalled by the `webfetch`/`context7` MCP builtins' uvx/npx cold start. Under a fresh fake HOME the package cache is empty and the MCP default spawn env carries no `UV_CACHE_DIR`, so the STDIO connection times out (`STDIO connection timed out after 30.0s`), readiness degrades, and the spawn executes ~40 s later. Builder smokes had passed only because their boots happened to be faster.

## Fix applied (harness env, 12 lines, `137f943f2`)
`base_env` sets the documented `MCP_DISABLE_BUILT_IN_WEBFETCH=true` and `MCP_DISABLE_BUILT_IN_CONTEXT7=true` — bootstrap deactivates the two unused builtins, warmup/preload skip them; a later normal boot re-activates the shared dev-DB rows (self-healing, `daemon/manager.py:3989`). Official run 2: 178 s, no degradation.

## Lesson
A fenced rig with an empty HOME pays the MCP cold-start tax on every boot. Fence unused builtins off in the rig env (not in product code), keep client timeouts ≥ the expected boot tail, and treat a pre-verdict harness crash as a rig defect — never as evidence.
