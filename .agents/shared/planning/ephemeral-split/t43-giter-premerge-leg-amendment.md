# T4.3 — the giter pre-merge credential leg: PREPARED AMENDMENT TEXT (NOT applied)

**Status:** TEXT ONLY — prepared by the Phase-4 developer lane (2026-12-07, HEAD `90c5cd523`).
**Owner of the APPLY step:** the Phase-3 sealed-prompt ceremony (CG-3 / L7 — `agents/giter/workflow.md` is a SEALED, BASELINED prompt artifact; the developer lane must NOT edit it). **Fallback:** if the ceremony has not landed when this lane merges, the giter runs the pre-merge credential leg MANUALLY under the leader's dispatch (the script invocation below), and the release brief names the dependency.

## Where it goes

`agents/giter/workflow.md`, the landing-order paragraph (the "Chained cleanup AFTER merge" line, currently `:97`) — ONE pre-merge obligation inserted BEFORE the `merge --no-ff` verb.

## The exact amendment text

> **PRE-MERGE CREDENTIAL LEG (fail-closed)** — immediately BEFORE the `merge --no-ff` verb, in the LANE TREE (the worktree being merged, not `latest`), run the credential-literal scan pack:
>
> `cd <lane-worktree> && timeout 900 env PYTHON_BIN=<canonical-venv>/bin/python bash test/packs/credential_literal_scan_test.sh`
>
> (a worktree has no `.venv` ⇒ `PYTHON_BIN` is honoured; the canonical interpreter is the fallback; the pack locates the repo root from its own path). The pack is HERMETIC and read-only — no DB, no daemon, no network, no live secret source (the gate pins DIGESTS, never values).
>
> The leg PASSES only on the pack's own `RESULT: PASS` line. On `RESULT: FAIL` **or** `RESULT: TIMEOUT` (exit 124) **or** any non-zero exit: REFUSE the merge — do not run `merge --no-ff`, do not push; report `pre-merge-credential: path=<path> rc=<rc> verdict=<FAIL|TIMEOUT>` and stop the landing sequence. The merge IS the commit point — a credential that reaches `latest` is unrecallable at the next stage, so this leg does not downgrade to a warning.
>
> Scope (SE-1): this leg is the giter PRE-MERGE runner of the credential sweep — the pytest pack + this leg are the v1 runners, and NOTHING else. The stage-time credential sweep is a NAMED FOLLOW-UP, NOT part of this leg; the ONLY `stage.sh` change in the ephemeral-split lane is the Phase-7 `.ephemeral`-tracked exit-78 leak-gate leg.

## What the ceremony must carry with it

The workflow.md edit is a prompt-versioning change: regenerate the prompt-artifact baseline (`python3 scripts/protection/generate_prompt_artifact_baseline.py`) and re-pin the giter row in `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`) in the SAME act — the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED (house rule, design §7.7).

## Reference evidence

- Pack registration + documented invocation: `.agents/tester/PACKS.md` (`credential_literal_scan_test`, `timeout 900`, PYTHON_BIN fallback; last run 🟢 GREEN).
- v0.32.23 sweep architecture (test-time only; no daemon hook/schedule/boot pass/commit hook): design.md §6.1; decisions.md §1 R5.
- SE-1 ruling: design.md §7.5A; plan-overview.md T4.3; test-strategy.md T7 negative-control row.
