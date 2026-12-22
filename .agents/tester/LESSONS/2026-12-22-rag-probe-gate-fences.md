# Lessons — RAG health probe engine migration, fresh-tester gate (2026-12-22)

Tip tested: `ae9ce51e66e969cea4ac523f0c417e2bd20da8a4` (branch `feature/rag-health-probe-engine-migration`, base `e877d238d`).

Four reusable traps this lane exposed. Each cost real verification time; each will recur.

## 1. A pack that restores by BACKUP + trap, not by `git checkout`

`test/packs/rag_health_probe_engine_migration_unit_test.sh` plants mutations, backs each file up as `<file>.packbak`, and restores through an embedded `restore.py` under `trap restore_all EXIT INT TERM` — **not** through git.

**Rule**: after ANY pack run in this repo, verify BOTH `git status --porcelain` **and** `find . -name '*.packbak' -not -path '*/.git/*'`. A `trap` on EXIT/INT/TERM fires for SIGTERM, but a hard kill (SIGKILL) skips it — and then a *mutated source file* is left behind with only a `.packbak` next to it. A leftover `.packbak` names the file it shadows; that file is suspect until `git checkout --` restores it. Green "RESULT: PASS" is not proof the tree is clean.

## 2. systemd DOES expand `${VAR}` in `ExecStart` from `EnvironmentFile=` — and an UNSET var becomes the EMPTY STRING, silently

**Retracted claim** (it circulated in this lane before the follow-up): "`${VAR}` in `ExecStart` is not expanded from `EnvironmentFile=` contents, so a literal string reaches the runner." **False.** systemd.exec(5): variables used in command-line expansion "may be defined through `Environment=` **and `EnvironmentFile=`**" — upstream `exec-invoke.c` merges the file env into the expansion environment (`exec_context_load_environment` → `accum_env` → `replace_env_argv`). The var IS expanded.

**The real trap**: when the referenced variable is **not set** in the environment actually used by the unit, systemd expands it to an **empty string** (and only logs "Referenced but unset environment variable evaluates to an empty string" at debug level). So `ExecStart=... --state-file "${RAG_HEALTH_STATE_FILE}"` with the var absent from the `EnvironmentFile=` yields `--state-file ""` — which is falsy for the program (`args.state_file or resolve_state_path()`) and **silently falls back** to a default path. A default path computed from `$HOME`/`$XDG_STATE_HOME` agrees between the daemon leg and the timer leg only if both run with the SAME identity — it diverges under a SYSTEM-bus unit without `User=` + `Environment=HOME=` + `Environment=XDG_STATE_HOME=` (root's default ≠ the daemon user's) ⇒ the shared latch splits ⇒ the design's F3 double-alert mode.

**Rules**:
- Before trusting `--flag "${VAR}"` in an `ExecStart`, check that `VAR` is actually **set** in the `Environment=`/`EnvironmentFile=` the unit uses. "Expanded" ≠ "non-empty".
- Make an empty required path **fail loud** in the program, or don't pass it via `${VAR}` at all.
- A SYSTEM-bus unit that writes state MUST carry the identity block (`User=`, `HOME=`, `XDG_STATE_HOME=`); a header comment documenting it is not a deployment.
- Never trust a recalled man-page fact over the man page: the correction here came from quoting systemd.exec(5) + the upstream C code.

## 3. `Path.with_suffix` REPLACES the suffix — derived file names must be documented

`daemon/rag/health_probe_ownership.py` derives the owner sidecar with `Path(state).with_suffix(".owner.json")` ⇒ `rag-health-state.json` → `rag-health-state.owner.json`. The `.json` suffix is replaced, not appended, so a naively guessed `rag-health-state.json.owner.json` reads as **missing** → `lease_unreadable` → **fail-open** (the runner probes while the daemon leg believes it holds the lease).

**Rule**: any file whose name is DERIVED rather than configured must be named verbatim in the operator docs. A wrong guess here fails open, which is the dangerous direction: it turns a quiet, correct stand-down into a duplicate alert.

## 4. Under fleet RAM saturation, bash dies but the read surface lives

Measured 2026-12-22T06:24:31Z: `budget-reservation-saturated`, fleet_limit 4,055,509,401 B vs fleet_reserved 4,558,231,142 B ⇒ **−502,721,741 B** remaining, admission floor 268,435,456 B, 6 foreign `ensemble-exec-*` holders, `budget_kind=projection` (reserved > measured, so it can clear without any process exiting). Every bash call was refused **before start** — even `echo`.

**Rule**:
- Read-only legs survive the refusal: the filesystem tools (read_file/grep/glob) do not pass through the process-admission gate, so a worker can still complete diff/grep/citation legs and deliver a real report.
- **Mutation and execution legs do not.** A worker that needs pytest or `git checkout` gets nothing — and a refused session can burn the whole budget of the worker, leaving the leg NOT RUN.
- Do **not** kill the foreign `ensemble-exec-*` holders to make room: they belong to other lanes.
- Budget the fleet as a shared resource: a 16-leg mutation ceremony and a concurrent read-only worker compete for the same admission. Sequence tree-mutating legs strictly, one at a time.
- When a commissioned leg is blocked this way, report it **NOT RUN with the reason** — an unproven leg is not a passing leg.
