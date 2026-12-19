# Role suite runs in its OWN invocation; the QA fixture needs a FRESH workdir per boot

Date: 2026-12-19 · Lane `fix/sidecar-notify-terminated-refusal` · GREEN run

## 1. `tests/unit/test_standalone_public_role.py` must not share a pytest process with the router file
Bundling the role file with `tests/unit/routers/test_live_view_interactive_router.py` reds exactly one node: `test_standalone_public_role.py:1078 test_import_graph_does_not_reach_daemon_api_or_daemon_manager` (`daemon.api is in sys.modules`). The router tests import `daemon.api` in-process (`:1450`, `:1485`, `:1799`) and the role test asserts `daemon.api not in sys.modules` ABSOLUTELY (not as a delta). Base-identical (`73af09dff` and HEAD both red the same node in the combined run; role alone 57/57; router+role combined 132/1 at both) — this is the already-quarantined order-dependent test (QUARANTINE.md Active, 2026-12-18). Gate shape: lane + router in one invocation (108/108) and the role file in its OWN invocation (57/57). My dispatch bundled all three — the resulting red was a test-isolation artefact of MY invocation, not a product regression; always check QUARANTINE.md for order-dependence before grouping files.

## 2. `serve_qa_fixture.py` workdir must be a fresh `mktemp -d` per boot
Reusing a previous boot's SQLite workdir raises `ViewPasscodeRotationRequired`: the stored passcode row is Fernet-encrypted under the first boot's random `SYSTEM_ENCRYPTION_KEY`, so the second boot cannot verify it. Always pass a new `--workdir "$(mktemp -d)"`. Also: `GET /` on the fixture is a designed 404 — probe the PAGE URL for readiness. And a fixture launched with bash `&` dies with the tool shell; use the background-process tool or `setsid`.

## 3. Harness housekeeping that made the GREEN clean
Copy the wave root's raw logs (`logs/{main,sidecar,ensemble,mock}.log`, `llm.log`, `state.json`) into the evidence dir BEFORE removing the wave root — the RED run's raw sidecar log was lost by cleaning first.
