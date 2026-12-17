# Base-leg digest provenance — tool-pairing-empty-id (P0, 2026-12-17)

## Status: NOT COMPLETED (no digest)

The base red-set measurement (T0.5/T0.6) was NOT completed in this P0 turn.

### What was done
- Throwaway DETACHED worktree created at base f7149382f under /home/nea/.ens-scratch/tool-pairing-empty-id/base.
- Per-tree venv created (`uv venv --python 3.13` + `uv sync --frozen`); in-tree import assertion PASSED (`daemon` resolves inside the tree); `git check-ignore -v .venv` confirmed `.venv/` ignored.
- Collection-only run completed: **48603 nodes collected** (1318 deselected: tests/packs + tests/e2e/test_context_injection_hybrid.py), in 174.15s. Node list saved to `base-collected-nodes.txt` (48603 lines, bare node ids).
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
Node list is preserved in base-collected-nodes.txt (copy into the new worktree is not required; the command uses collection, not the saved list).

### Digest status: PENDING (not captured). No digest is claimed.
