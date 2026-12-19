# Port 9850 is not "free" on the prod host — the daemon's port-ownership guard keys on the port NUMBER

Date: 2026-12-19 · Lane `fix/sidecar-notify-live-creator-refused`

## What happened
The dispatch assigned the fenced sidecar `:9850` ("`:9850` is yours"). Address-level checks agreed (`ss -ltn` shows only `192.168.1.151:9850`, held by the live prod sidecar pid 941855), so a `127.0.0.1:9850` bind looked legal. But the daemon refuses the boot itself:
`PORT OWNERSHIP REFUSED (socket-holder): port=9850 host=127.0.0.1 holder_install=/home/nea/agents-ensemble self_install=<worktree> … evidence=positive-install-mismatch` → exit 78.
The lane's e2e wrapper (fixed default sidecar port 9850) therefore FAILS at sidecar boot on this host after a 240 s `/views/livez` wait — before any assertion. `ENSEMBLE_PORT_CLAIMS_DIR` only moves the claims directory; there is no sanctioned override for the socket-holder path.

## Fix applied (test-side only)
- The new RED harness keeps `--sidecar-port` defaulting to 9850 but FAILS LOUD within ~15 s when the sidecar exits 78 with the guard line (suggests `--sidecar-port <free>`); it never kills by port.
- Baseline e2e legs run with `--sidecar-port 19850`; the RED rig on 19851 (main 8077, mock LLM 11500 — no overlap).

## Lesson
On a host where a prod sidecar runs, treat the port NUMBER as owned, not the socket address. Any real-boot harness should (a) pre-flight for the guard, not just LISTEN state, (b) fail fast on exit 78, and (c) accept a port override. Suggested durable fix for the lane's e2e wrapper: default to a dynamically allocated sidecar port or fail loud on exit 78.
