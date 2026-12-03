# Canonical env fence must scrub ALL ambient ENSEMBLE_AUTH_* vars — and a fence gap SILENTLY SHRINKS the declared set (2026-12-03)

**Found during:** learning-engine Phase 1 regression gate (Tier 1 dual-side leg), HEAD and BASE legs identical.

**Symptom 1 — collection errors.** Under the standard per-variable scrub (`POSTGRES_*`, `DATABASE_URL*`, `ENSEMBLE_CONFIG`), `tests/test_daemon_settings_api.py` produced 5 setup ERRORs (pydantic `AuthConfig` rejects the ambient issuer vs the test issuer) and `tests/unit/services/test_plane_settings.py` 4 reds (`302 == 200`).

**Symptom 2 — the dangerous one.** The ambient environment carries **SEVEN** `ENSEMBLE_AUTH_*` names, not two:
`ENSEMBLE_AUTH_DISCOVERY_URL` · `ENSEMBLE_AUTH_ISSUER` · `ENSEMBLE_AUTH_ENABLED` · `ENSEMBLE_AUTH_CLIENT_ID` · `ENSEMBLE_AUTH_CLIENT_SECRET` · `ENSEMBLE_AUTH_ALLOWED_ORIGINS` · `ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE`.
Scrubbing only the first two still leaves `tests/unit/services/test_metrics_api_wiring.py` and `tests/unit/services/test_ram_guard_platform_gate.py` **erroring at collection** — and a collection error does not fail a gate, it **deletes nodes from the declared set**: the collect-only count silently dropped by **24 nodes** (6753 instead of 6777), so the shards were **mis-sized** and the executed set no longer matched the declaration. The gate still "passed" its own bookkeeping because the declaration was taken from the same broken collection.

**Rule:** every fenced pytest/pack run must unset **all seven** by name —
`env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG -u ENSEMBLE_AUTH_DISCOVERY_URL -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_CLIENT_ID -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 HOME=$FAKE_HOME …`
(`$FAKE_HOME` = a `mktemp -d` dir — never resolve the real HOME in a test. `env -u ENSEMBLE_AUTH_*` is a **silent no-op**: bash does not glob env names.)

**Checks that pay for themselves:**
1. **Compare the collect-only count against the expected count** (base + new nodes). A drop means a collection error, not a small change — investigate before trusting the slicing proof.
2. **Read the collection errors**, not just the FAILED lines: a file that errors at collection contributes **zero** nodes, so its absence is invisible in the FAILED digest.
3. Before trusting a red in a settings/plane/auth test, diff the FAILED digest with and without the auth vars scrubbed.

**Follow-up:** extend the recipe bodies under `.agents/tester/skills/blast-radius-leg/` and `whole-tree-base-proven-diff/` with all seven vars, and add a "declared count == expected count" assertion to the slicing-proof step (tester-owned).
