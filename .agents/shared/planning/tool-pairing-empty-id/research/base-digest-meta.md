# Base-leg digest provenance — tool-pairing-empty-id (P0, 2026-12-17)

## Status: NOT COMPLETED (no digest)

The base red-set measurement (T0.5/T0.6) was NOT completed in this P0 turn.

### What was done
- Throwaway DETACHED worktree created at base f7149382f under /home/nea/.ens-scratch/tool-pairing-empty-id/base.
- Per-tree venv created (`uv venv --python 3.13` + `uv sync --frozen`); in-tree import assertion PASSED (`daemon` resolves inside the tree); `git check-ignore -v .venv` confirmed `.venv/` ignored.
- Collection-only run completed: **48603 nodes collected** (1318 deselected: tests/packs + tests/e2e/test_context_injection_hybrid.py), in 174.15s. Node list is NOT committed in this planning dir (untracked 2026-12-18 — see 'Base node list' pointer below).
- Collection-ignore proof: `--ignore=tests/packs --ignore=tests/e2e/test_context_injection_hybrid.py` ⇒ 48603 collected / 49921 total.

### What failed
- Execution run (full suite, -n 8) was killed by the execution RAM guard (cgroup-oom-kill): summed RSS exceeded the ~2.7 GiB ceiling. No test output was flushed (base-run.log is 0 bytes). No partial digest exists.
- The digest is therefore ABSENT. "A partial digest is NOT a digest" — no digest is claimed.

### Exact command for P5 to re-run (canonical fence, ONE line, no `#`)

```
timeout 1790 env -u POSTGRES_HOST -u POSTGRES_PORT -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_URL -u DATABASE_URL -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD -u PGSERVICE -u PGOPTIONS -u ENSEMBLE_SELF_ENV -u ENSEMBLE_UPGRADE_LIVE -u ENSEMBLE_UPGRADE_SCRIPTS_DIR -u ENSEMBLE_RESTART_UNIT -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_DISCOVERY_URL -u ENSEMBLE_AUTH_CLIENT_ID -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE -u PORT OPENAI_BASE_URL=http://127.0.0.1:9/v1 OPENAI_BASE_URL_BACKUP=http://127.0.0.1:9/v1 OPENAI_REQUEST_TIMEOUT=5 QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS=1 QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS=1 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1 .venv/bin/pytest -q --tb=short -p no:randomly -n <N> --ignore=tests/packs --ignore=tests/e2e/test_context_injection_hybrid.py
```

Run in a DETACHED worktree at base f7149382f with its own venv. Recommended: lower parallelism (e.g. -n 2 or -n 4) to stay under the RAM ceiling, and/or shard by top-level directory; per-shard timeout 1750s. Digest in BARE-ID form: capture `^(FAILED|ERROR)`, strip ` - <msg>`, record (form, sha256); sets, not counts; `cmp` + `comm -13` must be EMPTY on the fix leg.

### Base side preconditions (per test-plan §4.9)
- Pristine git-archive export of f7149382f PLUS the repo-root conftest.py (POK base-leg-01/02).
- Every corpus file byte-identical at base and HEAD (sha256 recorded per file).

### Base worktree disposition
The throwaway base worktree + venv were REMOVED to reclaim disk (~1.5 GiB) after the digest was not captured. Recreate with:
```
git -C /home/nea/ensemble-src-wt-tool-pairing-empty-id worktree add --detach /home/nea/.ens-scratch/tool-pairing-empty-id/base f7149382f813725f63fcd339fa36940b70b636d9
cd /home/nea/.ens-scratch/tool-pairing-empty-id/base && uv venv --python 3.13 && uv sync --frozen
```
Base node list (regenerate, do not commit): re-collect at base f7149382f per the command in this file; the tester's scrubbed evidence copy lives at `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/nodes.txt` (written WITHOUT the retired env-flag name).

### Digest status: PENDING (not captured). No digest is claimed.

---

## T0.5/T0.6 — BASE LEG: TIME-BOXED, NOT COMPLETED (2026-12-17, orchestrator ruling)

### Status: NO DIGEST — base red-set measurement NOT captured.

### Attempts (probe levels, NPAR values, observed rates, peak RSS)

| Level | NPAR | Shard shape | Nodes | Duration | Rate (nodes/min) | Peak RSS | Result |
|---|---|---|---|---|---|---|---|
| 1 (whole-tree) | 8 (xdist) | whole tree (48603 nodes) | 48603 | — | — | — | OOM-killed by the execution RAM guard (summed RSS exceeded ~2.7 GiB ceiling). No output. |
| 2 (shard) | 2 (xdist) | shard_000 (3300 nodes) | 3300 | 826 s | ~240 | ~245 MB | Completed (rc=1): 3167 passed / 70 failed / 11 errors. |
| 3 (shard) | 4 (xdist) | shard_001 (3300 nodes) | 3300 | 293 s | ~675 | 500 MB | Completed (rc=1): 3138 passed / 61 failed / 6 errors. |
| 4 (shard) | 4 (xdist) | shard_000 (3300 nodes) | 3300 | ~300 s (partial) | — | 717 MB | Killed by orchestrator time-box; shard_000.out stopped at ~37%; no progress.tsv row written. |

### Shard_000 death evidence (level 4 run, 2026-12-17 ~11:00Z)
- `progress.tsv`: EMPTY (0 completed shards) after ~1.5 h of wall clock.
- `shard_000.out`: stopped at ~37% (no summary line; no rc recorded).
- Peak RSS tracked: 717 MB (memory is NOT the blocker).
- Blocker: wall clock — 16 shards × ~16 min ≈ 4 h vs the Tier-2 ≤ 90 min advisory budget.

### Projection (at level-4 rate, ~675 nodes/min, 3300-node shards)
- 16 shards × ~5 min/shard ≈ 80 min for the base leg alone — within the 90-min advisory IF sustained; but the observed shard_000 death (37% in 6 min) and fleet budget saturation (budget-reservation-saturated refusals from the execution RAM guard) prevented completion.

### Blockers encountered (not code defects)
1. Fleet RAM budget saturation: the execution RAM guard (daemon/tools/bash.py:1462-1467 internal per-call ceiling seam, ~2.7 GiB) refused bash calls with `budget-reservation-saturated` whenever the fleet's reserved bytes exceeded the ceiling. The biggest holder was this lane's own proc reservation (1.5–1.7 GB), plus other lanes' processes (sidecar-notify-fix etc.).
2. Wall-clock: 48603 nodes at the measured rates exceeds the Tier-2 ≤ 90 min advisory budget; the orchestrator time-boxed the effort before completion.
3. The `budget-reservation-saturated` refusal also prevented running the final aggregation and cleanup commands in some cases.

### Artifacts preserved
- Base node list (NOT committed): regenerate via the collection command in this file; tester's scrubbed copy at `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/nodes.txt` (written WITHOUT the retired env-flag name).
- `shards/` (scratch, under /home/nea/.ens-scratch/.../shards/): 16 shard files (shard_000..shard_015) totalling 48603 lines — the id→shard mapping for P5 re-run. NOTE: these are in scratch, NOT committed; the lane worktree's `.venv` and the base worktree are removed. The shard files can be regenerated from the re-collected base node list (or the tester's scrubbed copy at `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/nodes.txt`) via the `mkshards.py` script (also in scratch) — but P5 should re-collect at base to be safe.
- `digest-full.txt`: partial — contains ONLY shard_000's 92 lines (70 FAILED + 11 ERROR node ids + 11 daemon LOG lines) from the level-2 run. NOT a complete digest.
- `digest-bare.txt`: partial — 81 node-id lines from shard_000 only.
- `progress.tsv`: EMPTY (no completed shards recorded across the time-boxed runs — the level-2 shard_000's progress was cleared when re-running at level 4).

### What the base leg requires (P5 / follow-up)
- Re-collect at base f7149382f (or use the tester's scrubbed copy `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/nodes.txt` if still valid): 48603 nodes, ignoring `tests/packs` and `tests/e2e/test_context_injection_hybrid.py`.
- Re-run the whole-tree base leg per test-plan.md §4.2 with the canonical per-variable env fence (ONE line, no `#`), both switches pinned =1, `--basetemp` set, `ENSEMBLE_PYTEST_SCRATCH_ROOT` outside the tree.
- Recommended parallelism: -n 4 (peak RSS 500 MB, ~660 nodes/min) — safe under the ~2.7 GiB ceiling; avoid -n 8 (OOMs on collection). Run in the background via proc_run with no timeout; aggregate FAILED/ERROR ids in BARE-ID form (strip ` - <msg>`), both grep-full and bare forms.
- Save the digest + provenance to research/ (base-digest-raw.txt, base-digest-meta.md, base-shards/) and commit.
- Then run the fix leg (HEAD) with the IDENTICAL command shape and id→shard mapping; compare with sweep_digest_verdict.sh (LC_ALL=C, both forms, fail-loud on empty).

### Digest status: NOT CAPTURED. No digest is claimed. No digest values are reported.
