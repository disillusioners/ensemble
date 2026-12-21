# RAG dependency health probe — proof runbook

This directory holds the mutation-proof evidence for the RAG-dependency-health-probe
instrument.  The harness is `scripts/maintenance/rag_health_probe_proof.py`; the
receipts it writes land here as `mutation-proof.json` (machine-readable) and
`mutation-proof.md` (the human receipt).

## Regeneration

Run from the repository root, with the project's Python (the venv that carries
httpx and the rest of the daemon's dependencies):

```bash
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/rag_health_probe_proof.py \\
  --evidence-dir .agents/shared/planning/sonic-team/rag-dependency-health-probe/evidence \\
  --env-file /home/nea/agents-ensemble/.env \\
  --bad-host http://127.0.0.1:9 \\
  --threshold 3 \\
  --fidelity-every 3
```

The defaults are exactly the above, so the bare invocation is equivalent:

```bash
/home/nea/ensemble-src/.venv/bin/python scripts/maintenance/rag_health_probe_proof.py
```

Expected: exit code 0, `SUMMARY pass=6 fail=0 not_proven=0 safety=PASS proof_complete=True`,
and the two receipt files `mutation-proof.json` + `mutation-proof.md` in the
evidence directory.  Wall clock is a few seconds (the bad-host legs are
connection-refused and return instantly; the good-host legs make 3 read-only
requests in total).

The `--env-file` is ALWAYS passed through to the runner on every leg and defaults
to the LIVE environment (`/home/nea/agents-ensemble/.env`, which carries
`LIGHTRAG_HOST=https://rag.mtri.app` and `RAG_IS_REQUIRED=true`).  The harness
refuses to fall back to a `<repo-root>/.env` default, which on this host is the
DEVELOPMENT environment.  Do NOT point `--env-file` at the dev `.env` for a proof
run — the dev database has no chat-bound ari instance and no registered discord
source, so the capture run would resolve nothing.

Every leg runs the runner with `--capture-only`, and every state file and capture
file lives under a throwaway `tempfile.mkdtemp` directory.  The live state file,
the live capture file (`/tmp/rag-health-capture.jsonl`) and the live state file
(`/tmp/rag-health-state.json`) are never touched, and no notification is ever
sent.  The good host is only ever read from (the runner's own read-only health
probe).  Pass `--keep` to retain the throwaway state/capture files for
inspection.

## What each leg proves

- LEG 1 — bad host -> the alert fires: the consecutive-failure count climbs
  1, 2, 3, ... and the `alert` transition happens EXACTLY ONCE, at the
  threshold; the alert payload carries the dependency name, the host, the
  consecutive-failure count, the first-failure timestamp, the last-failure
  timestamp and the sanitised last-failure reason; it carries NO api key, NO
  bearer token and NO raw response body.
- LEG 2 — negative control / flap resistance: ONE cycle against the bad host
  yields count == 1, transition == "none" and NO capture line at all.
- LEG 3 — good host -> silence: one cycle against the good host leaves both
  streaks at 0, transition == "none", no capture line, and the state file shows
  the streak RESET.
- LEG 4 — recovery note exactly once: after the alert, ONE good-host cycle
  yields transition == "recovery", a recovery timestamp and EXACTLY ONE
  recovery capture line; the NEXT good-host cycle yields silence.
- LEG 5 — durability across a restart: two bad-host cycles in TWO processes
  against the SAME state file leave the counter at 2 — the streak is on disk,
  not in memory.
- LEG 6 — fidelity-streak independence: a health-OK / fidelity-FAIL cycle
  resets the health streak to 0 (the health probe passed; the fidelity failure
  did not touch it) and the fidelity streak is what climbs.  The two streaks
  are independent: each is reset only by its own probe's success, and a failure
  on one never leaks into the other.
- LEG 7 — partial-outage anti-oscillation (the F1 leg): against a PARTIAL
  outage — the local stub answers `GET /health` with 200 and fails
  `POST /query/data` — the alert fires ONCE and then HOLDS for 12 more cycles:
  no second alert, no recovery, `alert_active` stays true, the still-failing
  fidelity streak never resets to 0 and the notification count does not grow.
  Only when the host is fully healthy again does exactly ONE recovery fire,
  and the cycle after it is silent.  This leg is the F1 discriminator: it
  FAILS against the pre-fix core and PASSES against the fixed one (see
  "Reproducing the pre-fix failure" below).

## The min-gap and the exit code

Every runner invocation carries `--interval 0`, `--capture-only`, an explicit
`--env-file`, a throwaway `--state-file` and a throwaway `--capture-file`.
`--interval 0` defeats the runner's own min-gap guard
(`min_gap = max(0, interval * (1 - 0.1))`), which otherwise skips every cycle
that follows a probe inside the interval — without it only the FIRST cycle of
each burst probes and no streak ever climbs.  The min-gap itself is untouched
in the instrument: it is a feature (a systemd timer firing early, or a
catch-up burst, must never hammer the RAG host); the harness only defeats it
for the proof.

The runner exits 4 when a notice was due, the capture is OFF and no surface
delivered it.  With `--capture-only` that can never happen, so every
invocation must exit 0 — and the harness asserts it (per leg and in the
safety audit), so a silent exit-code change cannot mask a dead surface.

## Reproducing the pre-fix failure (the F1 discriminator)

LEG 7 is only meaningful if it FAILS against the pre-fix core.  To reproduce
that, check out the pre-fix core in a throwaway tree and run the harness
there (the tree is disposable — restore the core afterwards):

    git checkout 29d7845e4 -- daemon/rag/health_probe.py     # the pre-fix core
    /home/nea/ensemble-src/.venv/bin/python scripts/maintenance/rag_health_probe_proof.py \
      --evidence-dir /tmp/proof-evidence-prefix
    git checkout HEAD -- daemon/rag/health_probe.py           # restore the fixed core

Against the pre-fix core LEG 7 reports 23/41 checks and FAILS with exactly
the F1 symptom: the alert fires, the very next health-OK cycle fires a
`recovery` (disarming the alert and wiping the still-failing fidelity
streak), the fidelity streak restarts from 0 and a SECOND alert fires nine
cycles later — the alert -> recovery -> alert oscillation.  LEGs 1-6 pass in
BOTH trees, so LEG 7 is the discriminator.

## LIVE vs SIMULATED

The good-host legs are proved LIVE against the real RAG host
(`https://rag.mtri.app`, read from the live env file).  The bad-host legs are
proved SIMULATED against a closed local port (`http://127.0.0.1:9`, which
refuses every connection) — no live outage is induced.  LEG 6 additionally
uses a throwaway local loopback stub that answers like a healthy RAG but
without the expected content, so the fidelity check fails while the health
check passes.

Per-leg classification, as recorded in the receipts:

- LEG 1 — SIMULATED (closed local port).
- LEG 2 — SIMULATED (closed local port).
- LEG 3 — MIXED: the priming cycle is SIMULATED (closed local port); the
  good-host cycle is LIVE (real RAG host).
- LEG 4 — MIXED: the priming cycles are SIMULATED (closed local port); the
  recovery and silence cycles are LIVE (real RAG host).
- LEG 5 — SIMULATED (closed local port, two processes).
- LEG 6 — SIMULATED (closed local port + local loopback stub).
- LEG 7 — MIXED: the stub cycles (the partial outage) are SIMULATED against a
  local loopback stub; the healthy-host cycles are LIVE against the real RAG
  host.

The receipts state the classification per leg (`proof:` line in
`mutation-proof.md`, `proof` object in `mutation-proof.json`), together with
the list of LIVE cycle labels and SIMULATED cycle labels.

## Safety invariants (enforced by construction, audited per run)

- `--capture-only` on every runner invocation.
- every state file and capture file under a throwaway tmp dir.
- no live state file, no live capture file, no real notification.
- nothing written to the RAG host (read-only health probe only).
- the good host sampled at most once per leg (3 good-host cycles in total).
- the env file passed explicitly on every leg (no silent fall-back to the dev env).

The safety audit is recorded in `mutation-proof.json` under `safety_audit` and
in the `safety:` line of `mutation-proof.md`.  A failed audit makes the
harness exit non-zero.

## Notes for the integrator

The harness is written against the FROZEN runner contract (flags `--host`,
`--env-file`, `--state-file`, `--capture-file`, `--threshold`,
`--fidelity-every`, `--capture-only`; receipt keys `ok`, `skipped`,
`transition`, `check`, `host`, `checked_at`, `consecutive{health,fidelity}`,
`reason`, `alert_active`, `state_file`, `delivered[]`; exit codes 0/2/3).  It
resolves the runner's flag names from `--help` at runtime and tolerates the
common aliases, so a sibling module that names a flag slightly differently
still works.  If the runner exposes none of the required flags (`--capture-only`,
`--env-file`, `--state-file`) the harness refuses to run (exit 3) rather than
guess — that is the safe behaviour.

The harness was developed and exercised against a local stand-in runner (now
deleted from the worktree) and passed all six legs with zero failures.  LEG 7
was then added and the whole harness re-run against the CORRECTED tree (core
fix1 + runner fix1 + delivery fix1 + docs fix1 merged into a disposable test
tree): 7/7 legs, zero failures.  When
the sibling modules land, re-run the regeneration command above against the
merged tree and commit the produced `mutation-proof.json` + `mutation-proof.md`.
If a leg comes back `not_proven` or `fail`, the receipt says so explicitly —
do not paper over it.
