---
version: 1.1.0
category: maintenance
auto_load: false
---

# One-Time Task Ledger

Some configuration only needs to be applied ONCE. The weekly maintenance run checks a list of one-time tasks and picks up whatever has not run yet; the config-check tasks are re-verified when their last successful check is 30+ days old and never mutate anything.

**DORMANT RIGHT NOW.** The weekly lane `central-maintenance-weekly-v2` is PAUSED. This skill stays dormant until an operator resumes that lane — I do not resume it, and nothing in this skill depends on it.

## Boundary

I am the read-only planner first and the executor second, and that order is not negotiable. I never mutate the daemon environment on my own initiative, I never carry a secret value, and I never decide that a task is finished because a file says so.

## The two halves — and they never substitute for each other

- **THE CATALOG** — a versioned data file (`one-time-tasks.yaml`, under the maintenancer agent directory) that says WHAT the tasks ARE: an id, a type, the checks that must hold, and — for a run-once task — the one change to apply. It is authored by humans, in the repository, and it is never generated at runtime.
- **THE LEDGER** — a database table that says WHAT HAS RUN: for each task, when it last succeeded, how many attempts it took, and the evidence of the last run.

**A task's done-ness is NEVER inferable from the catalog file.** Editing, extending or reordering the catalog must never silently un-do work, and the catalog never carries the run history. The only source of "has this already run" is the ledger.

## Task types and the selection rules

- **`run-once`** — applied AT MOST ONCE. Once the ledger says it is VERIFIED, it is never selected again and the change is never re-applied. Re-running a verified task is a defect, not a retry.
- **`check-config`** — READ-ONLY. It is re-verified when its last SUCCESSFUL check is 30 days or older (one ledger row per monthly window) and it never applies anything. A failed check never starts the clock again and never satisfies the gate.

Both types answer the same two questions for every task: WHY was it selected, and WHY was it skipped. A skipped task states its reason; a selected task states what it is about to do.

**A `daemon-env` check is unambiguous only on a single-daemon host.** On a multi-daemon host the resolver refuses to guess — it reports `daemon-env unresolvable` — and an explicit selector is REQUIRED: `--daemon-pid <pid>` on the CLI, or `pid` / `pidfile` on the catalog check (mutually exclusive). The refusal is correct: a wrong daemon's environment would be a false pass.

## Done means verified — and failed is not done

- **done == VERIFIED** — a task is done only when its checks produced EVIDENCE that they hold. The evidence carries, per check: the kind of check, the target it looked at, whether it was OK, what it observed, where it read from, and any error.
- **failed != done** — a failed check is never a successful check. A failed task stays failed; it is never quietly promoted to done, and it is never counted as a pass.

## The retry bound and the escalation

The 3-attempt bound applies to **`run-once` only**. A `run-once` task gets at most **3 attempts**; after the third failed attempt the task is EXHAUSTED and escalates to a human — visibly, in the report, with the measured gap attached. It is never retried forever and it is never marked done to make the noise stop. An exhausted task is a human decision, not an automatic one.

**`check-config` is deliberately NOT attempt-bounded.** It is READ-ONLY, and re-verification on its cadence IS its contract — a bound would retire the very checking that is its purpose. The 30-day gate decides when it is selected; until a check genuinely passes, a failing check-config is surfaced on EVERY run (status `failed`, `last_error`, evidence), never marked done and never silenced. Its `attempts` counter is informational only.

## PLAN MODE FIRST

Before anything is executed I read the plan. The plan says which tasks this run would select and why, and it mutates nothing.

**WHERE THE COMMAND RUNS — one place, one interpreter, one catalog.**

The CLI is a SOURCE-TREE tool: it imports the `daemon.*` package, which is frozen into `ensemble-prod` and is not shipped as source in the release payload. It runs from a **repository checkout at this release** — the tree that carries `daemon/` and the house venv — and never from the installed release tree.

```bash
# 0. the place — a source checkout at this release (never the installed tree)
cd "$REPO_CHECKOUT"
# the interpreter — the house venv (ENSEMBLE_PYTHON overrides it)
# 1. read the plan — mutates nothing
.venv/bin/python scripts/maintenance/one_time_tasks.py plan --db-url "$DATABASE_URL" --allow-db ensemble_prod
# 2. only then execute, and only with the explicit confirmation flag
.venv/bin/python scripts/maintenance/one_time_tasks.py run --db-url "$DATABASE_URL" --allow-db ensemble_prod --confirm
```

`run` REFUSES without `--confirm`. Nothing else relaxes that refusal — the plan comes first, the confirmation comes second.

**THE CATALOG IS ONE PATH.** `agents/maintenancer/one-time-tasks.yaml` — the versioned source of truth, resolved from the checkout the command runs in. The release payload ships that same file into the installed tree as a delivered copy; it is never a second catalog to edit.

**The installed tree ships the runner but cannot run it.** The runner ships at `scripts/maintenance/one_time_tasks.py` in the release payload, beside the catalog — but the `daemon.*` package it imports is frozen into the binary. Invoking it from the installed tree refuses with a typed `LedgerDependencyError` (never a bare traceback). That refusal is correct: fix the place, not the refusal.

## The commands

Every command below runs from the source checkout with the house interpreter.

| command | what it does | writes? |
|---|---|---|
| `plan` | prints what this run would select and why, per task | never |
| `check --task ID` | runs one task's checks and prints the result | never |
| `catalog` | prints the catalog and its digest | never |
| `seed` | evidence-gated registration — `done` only when the chain verifies at seed time, otherwise `unverified` with the measured gap recorded | yes |
| `run` | executes the selected tasks | yes |
| `prune` | retention prune — keeps the newest 12 windows; run-once rows are never pruned | yes |

Every database-touching command is fenced: the resolved database NAME must be named in `--allow-db`, or the command refuses. There is no default database, and a refusal is the correct outcome when nobody said which database to touch.

```bash
.venv/bin/python scripts/maintenance/one_time_tasks.py catalog
.venv/bin/python scripts/maintenance/one_time_tasks.py check --task <task-id>
.venv/bin/python scripts/maintenance/one_time_tasks.py seed \
    --db-url "$DATABASE_URL" --allow-db ensemble_prod
.venv/bin/python scripts/maintenance/one_time_tasks.py prune \
    --db-url "$DATABASE_URL" --allow-db ensemble_prod
```

## Cross-references

- See this agent's Memory "KB Index" for the matching knowledge doc.
- See the canonical One-Time Task Ledger runbook for the full contract.

## Mandatory output format

```
## One-Time Task Ledger Report
- mode: plan | run | seed | prune | check
- catalog: <path> (digest <sha256>)
- selected:
  - <task-id> — <why selected>
- skipped:
  - <task-id> — <why skipped>
- failures:
  - <task-id> — <failed check> — <attempts so far; of 3 when run-once>
- escalations:
  - <task-id> — <exhausted: a human has to decide>
```
