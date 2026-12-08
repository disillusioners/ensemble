# Runbook — the one-time / config-check task ledger

> **Status:** the delivery half (operator CLI + skill + acceptance pack) is
> committed on `sonic/otl-delivery`. The catalog, the engine and the ledger
> land in their own branches and merge separately — see
> [§10 Delivery](#10-delivery) for what exists and what does not.
>
> **Read this first:** the weekly lane `central-maintenance-weekly-v2` is
> **PAUSED**. Nothing in this feature resumes it, and nothing in this
> feature depends on it.

---

## 1. Purpose

The Emperor's intent: **some configuration only needs to be applied ONCE.**

Not every piece of configuration is a standing concern. Some of it is a
one-shot setting — a value that must be present, that nobody will change
afterwards, and that must not be re-applied every week (re-applying is
either noise or a silent undo of an operator's later change). The weekly
maintenance run therefore needs a list of one-time tasks it can check
against a durable record of what has already run, and pick up whatever
has not run yet.

The config-check half is the mirror image: those settings must not be
re-applied, but they must still be **re-verified** — a configuration that
somebody else changed months later needs to be looked at again. So they
are re-checked (when their last successful check is 30 or more days
old), read-only, and never applied.

Two rules follow from the intent and they are the whole design:

1. **A task runs at most once.** After it is verified, it is never
   selected again and its change is never re-applied.
2. **A task that has not run is picked up.** The weekly lane asks "what
   has not run yet?" and runs exactly that.

## 2. The two halves

| | CATALOG | LEDGER |
|---|---|---|
| **what it is** | a versioned data file in the repository | a table in the Postgres database |
| **what it answers** | WHAT the tasks ARE | WHAT HAS RUN |
| **who writes it** | humans, in the repository | the engine, at run time |
| **shape** | `agents/maintenancer/one-time-tasks.yaml` | `maintenance_task_ledger` |

**The rule that makes the pair safe: a task's done-ness is NEVER
inferable from the catalog file.**

The catalog says nothing about history. It carries no "already applied"
flag, no timestamp, no attempt counter, and no run log. The ledger says
nothing about intent — it records what happened, not what should happen.
Because the two never substitute for each other:

- **editing the catalog must never silently un-do work.** Adding a task
  does not re-run an existing task; renaming a task does not re-run it;
  reordering the file does not re-run it. Only the ledger decides what
  has run, and a task whose id is new to the ledger is a task that has
  not run.
- **the catalog is never generated at runtime.** It is authored, reviewed
  and versioned like code.

## 3. The catalog: format, path and the secret rule

**Path:** `agents/maintenancer/one-time-tasks.yaml` — repo-relative, and
shipped in the release payload (`scripts/upgrade/stage.sh` copies the
whole `agents/` tree into `releases/<ver>/agents/`, so an installed tree
reads it at `<install>/current/agents/maintenancer/one-time-tasks.yaml`).
The loader resolves the frozen-vs-source path fork itself; the operator
never passes a path to the catalog unless they are testing a draft.

**Format** (version `1`; a reader that understood a newer version would
misinterpret new fields, so the version is pinned and a newer file is
refused):

```yaml
version: 1
tasks:
  - id: agent-browser-idle-timeout-2h      # ^[a-z0-9][a-z0-9-]{2,63}$
    type: run-once                          # run-once | check-config
    title: "agent-browser idle timeout = 2h"
    description: >
      What the task is for, in prose.
    checks:                                  # >= 1 check; a check NEVER mutates
      - kind: json_key                       # json_key | env_var | ini
        path: ~/.agent-browser/config.json   # the TARGET FILE
        key: idleTimeout                     # the KEY inside it
        expected: "7200000"                  # a non-secret expected value
        expected_present: true
      - kind: env_var
        name: AGENT_BROWSER_IDLE_TIMEOUT_MS   # the ENV VAR NAME
        source: daemon-env                   # daemon-env | process-env | unit-environment | env-file
        expected_present: true
    apply:                                   # run-once tasks only
      kind: json_key_write
      path: ~/.agent-browser/config.json
      key: idleTimeout
      value: "7200000"
```

The `ini` kind reads a key out of an INI-style file (a systemd-style
`[Section]` file) by PATH + SECTION + KEY NAME:

```yaml
      - kind: ini                            # json_key | env_var | ini
        path: /etc/systemd/journald.conf     # the INI FILE
        section: Journal                     # the SECTION inside it
        key: SystemMaxUse                    # the KEY inside the section
        expected: "1G"                       # a non-secret expected value
        expected_present: true
```

Like the other kinds, the `ini` check carries the ADDRESS of the setting
and a harmless expected value — never a secret, never a hash of one. The
`ini` kind is what the journald cap check of ENTRY #2 (§9) uses.

Two structural rules the loader enforces mechanically:

- a `checks` entry NEVER mutates anything — it only observes; a mutating
  action is the separate `apply` block;
- a `check-config` task may NOT carry an `apply` at all.

### The secret rule

**No secret value, and no hash of one, may appear anywhere in the
catalog — not even a sha256 digest.**

The catalog is copied, quoted and summarised by every lane that reads it,
so copying it must be harmless. The loader's secret lint rejects
secret-shaped field *names* (in addressing fields only — mapping keys,
`key`, `name`, `unit`, `path`) and secret-shaped *values* (a provider
`sk-…` key, a PEM private-key block, a URL with embedded credentials, and
any opaque run of 32+ base64/hex-class characters, which is also what
catches a bare sha256 digest).

Two carve-outs, both deliberate:

- **prose is exempt from the name scan.** `title` and `description` are
  labels *about* a task, not addresses of material. The shipped entry
  itself says "no value here is a secret" — prose that documents the
  rule must pass the rule.
- **non-secret expected values are allowed** when demonstrably harmless:
  timeouts, sizes, booleans, enum names. The shipped `"7200000"` idle
  timeout constant is exactly that.

**A secret is read from the secret store at RUN TIME, never from the
catalog.** The catalog references a configuration by PATH + KEY NAME (or
by ENV VAR NAME) and never carries the value it expects to find.

## 4. The ledger: schema and the retention bound

**Table:** `maintenance_task_ledger` — the ledger module owns it
(`daemon/repositories/maintenance_task_ledger/`), with its own migration
(`daemon/migrations/versions/20261206_013000_create_maintenance_task_ledger.sql`).
The composite primary key is `(task_id, window_key)`: one row per task per
cadence window.

A ledger row carries:

| field | meaning |
|---|---|
| `task_id` | which catalog task this row is about |
| `window_key` | the cadence window: `once` for a `run-once` task, `YYYY-MM` for a `check-config` task |
| `task_type` | `run-once` or `check-config` |
| `status` | `pending` / `unverified` / `failed` / `done` — `done` is the ONLY status that means "verified" |
| `attempts` | how many times the task has been tried — bounded (3) for `run-once`, informational only for `check-config` (§6) |
| `first_attempted_at` / `last_attempted_at` | when the tries happened |
| `completed_at` | stamped ONLY on a verified success |
| `last_error` | the error of the last failure, when there was one |
| `evidence_json` | what the checks observed (§7) |
| `created_at` / `updated_at` | the row's own timestamps |

### The retention bound

- **one row per run-once task** — a run-once task has exactly ONE row
  (`window_key = 'once'`), written once and updated, never accumulated.
- **one row per check-config task per monthly window** — the monthly
  window is the unit of retention, not the calendar day.
- **prune keeps the newest 12 windows** — `prune --keep-windows N`
  defaults to `12`. The ledger's history is bounded at twelve monthly
  windows.
- **run-once rows are NEVER pruned.** A run-once row is the durable
  statement "this has been done" — deleting it would re-arm the task and
  re-apply a change that must never be re-applied. The prune ALSO never
  deletes the newest successful row of a `check-config` task: the
  proven-good history of every check-config task survives even when its
  window falls out of the retained set.

**The bound is OPERATOR-ENFORCED — nothing invokes `prune`
automatically.** The bounded shape is real in the repository
(`prune()` in `daemon/repositories/maintenance_task_ledger/repository.py`:
the newest 12 windows survive, run-once rows are never pruned, each
`check-config` task's newest successful row is protected), but no code
path calls it on its own: the engine's `run()` and `seed()` never
prune, and the weekly maintenance lane is PAUSED by design — this
feature must not depend on it. The operational consequence: the bound
holds when an operator runs `one_time_tasks.py prune` (the command
exists and is documented in §8). Until then the ledger grows one
check-config row per task per monthly window, with run-once rows
bounded by the catalog size. This feature does NOT claim automatic
pruning.

## 5. Task types and the selection algorithm

### The types

- **`run-once`** — applied AT MOST ONCE. While the ledger carries no
  `done` row for it, the task is selected; once the ledger carries one,
  the task is never selected again and its `apply` is never executed.
- **`check-config`** — READ-ONLY. It carries no `apply` at all. It is
  selected when its last SUCCESSFUL check is 30 or more days old (or
  when it has never succeeded) — see the algorithm below.

### The algorithm

For every task in the catalog:

1. look the task up in the ledger;
2. **`run-once`** — if a `done` row exists, the task is SKIPPED
   ("already verified — never re-applied"); otherwise the task is
   SELECTED;
3. **`check-config`** — the gate is the LAST SUCCESSFUL CHECK, not the
   newest row. The engine reads `latest_success(task_id)` — the
   `status='done'` row with the greatest `completed_at` — and:
   - no successful check yet → SELECTED (`never-checked`);
   - age = now − that success's `completed_at` < 30 days → SKIPPED
     (`checked-recently`, the age in the detail);
   - age ≥ 30 days → SELECTED (`check-due`); the selected task's window
     key is the current month (`YYYY-MM`, UTC).
   Three consequences, stated plainly:
   (a) **age is measured from the last SUCCESSFUL check** — a row that
       is not `done` does not start the clock;
   (b) **a row for the current window does NOT by itself skip the
       task** — a `failed` or `unverified` row for this month leaves
       the task due, because it is not a success;
   (c) **a FAILED check never counts as a successful check**, so a
       broken config can never silence itself: the task stays selected
       on every run until a check genuinely passes.
4. for a selected task, the engine runs its checks, then — for a
   `run-once` task only — applies its `apply` block once, then records
   the outcome.

### The 30-day gate, as implemented

A `check-config` task is re-verified when its last SUCCESSFUL check is
at least 30 days old (`CHECK_INTERVAL_DAYS = 30` in
`daemon/services/maintenance_task_engine.py`). The gate is the ledger's
newest `status='done'` row (`latest_success`), compared against the run
instant: no success yet selects the task (`never-checked`); an age
under 30 days skips it (`checked-recently`); an age of 30 days or more
selects it again (`check-due`), and the selected attempt is recorded
under the current `YYYY-MM` window.

The window key is the BOOKKEEPING UNIT — one row per task per month,
the unit the retention bound keeps (§4) — not the skip condition.
"Checked within the last 30 days" is a question about the newest `done`
row's age, not about whether a row exists for the current month: a
`failed` or `unverified` row, including one written this month, is not
a success and never satisfies the gate.

### Why selected / why skipped — every task, every time

Every selection decision carries its own reason, so the plan is
readable without cross-referencing the ledger by hand:

- the task id and its type;
- **selected** (yes/no);
- the **reason** — the one-line "why selected" / "why skipped";
- the **detail** — the evidence or the condition behind the reason;
- the window key, the attempts so far, the last success and the next
  action.

## 6. Failure semantics

**failed != done.** A failed check is never a successful check.

- A task whose checks fail is recorded as **failed**. It is never
  recorded as done, never counted as a pass, and never quietly promoted
  later because the ledger happened to contain a row for it.
- A failed check does not "count" as one successful check in any window:
  the window is only satisfied by a verified run.
- **The retry bound applies to `run-once` ONLY.** A `run-once` task
  gets at most **3 attempts** (`MAX_RUN_ONCE_ATTEMPTS = 3`; the
  `retry-exhausted` branch in the engine's `plan()`). **After the third
  failed attempt the task is EXHAUSTED and escalates to a human** —
  visibly, in the run report, with the measured gap attached. An
  exhausted task is:
  - never retried forever (the bound is a bound);
  - never marked done to make the noise stop;
  - a HUMAN DECISION, not an automatic one.
- **`check-config` is deliberately NOT attempt-bounded.** It is
  READ-ONLY, and re-verification on its cadence IS its contract — a
  3-attempt bound would retire the very checking that is its purpose.
  The 30-day gate (§5) governs when it is selected; until a check
  genuinely passes, a failing check-config is surfaced on EVERY run —
  status `failed`, `last_error`, and the evidence — and it is never
  marked done and never silenced. Its `attempts` counter is
  informational only.

## 7. Evidence

**done == verified.** A task is done only when its checks produced
evidence that they hold. The evidence is per check:

| field | what it carries |
|---|---|
| kind | which check kind ran (`json_key`, `env_var`, `ini`) |
| target | what was looked at (the path + key, or the env var name + source) |
| ok | whether this check held |
| observed | what was actually seen |
| source | where it was read from (the daemon env, a process env, a unit environment, an env file) |
| error | the error, when there was one |

Stored in the ledger's `evidence_json` column.

An evidence record is what turns "the task says it is done" into "here
is what was observed, and here is where it was observed". Without it,
`done` would be an assertion; with it, `done` is a reading.

## 8. Plan / dry-run mode

**PLAN MODE FIRST.** The operator reads the plan before anything is
executed.

The `plan` command answers exactly one question — *what would this run
select, and why* — and **mutates nothing**:

- no ledger write (no row is created, updated or deleted);
- no file write (no task's target file is touched);
- no apply (the apply path is not reachable from the plan handler).

`run` **refuses without `--confirm`**, and it refuses before the database
target is even resolved — a refused run cannot touch a database at all.

```
python3 scripts/maintenance/one_time_tasks.py plan \
    --db-url "$DATABASE_URL" --allow-db ensemble_prod

python3 scripts/maintenance/one_time_tasks.py run \
    --db-url "$DATABASE_URL" --allow-db ensemble_prod --confirm
```

Every database-touching command is fenced: the resolved database NAME
must be named in `--allow-db`, or the command refuses. There is no
default database, and the fence is fail-closed in both directions (no
`--allow-db` at all is a refusal; a name that is not in the list is a
refusal).

### The command surface

| command | what it does | writes? |
|---|---|---|
| `plan` | prints what this run would select and why, per task (`--json` for a machine-readable document) | never |
| `check --task ID` | runs one task's checks and prints the result | never |
| `catalog` | prints the catalog and its sha256 | never |
| `seed` | evidence-gated registration — `done` only when the chain verifies at seed time, otherwise `unverified` with the measured gap | yes |
| `run` | executes the selected tasks (needs `--confirm`) | yes |
| `prune` | retention prune — keeps the newest 12 windows; run-once rows are never pruned | yes |

## 9. ENTRY #1 — the worked example

**Entry #1** is the shipped catalog task `agent-browser-idle-timeout-2h`:
register the agent-browser 2h idle timeout — the key `idleTimeout` in
`~/.agent-browser/config.json` AND the daemon env var
`AGENT_BROWSER_IDLE_TIMEOUT_MS` present in the daemon process
environment. Configs are referenced by PATH + KEY NAME only.

It is the worked example because it is a genuine three-link chain:
**config file → daemon env → browser idle timeout.** A chain is only
proof when every link is observed.

### The measured state on this host — and the discrepancy

```
Measured on this host on 2026-12-06 (read-only):
   - /home/nea/.agent-browser/ EXISTS (browsers/chrome-154.0.8037.57, default.config, wp5/wp6 files) but config.json is ABSENT — the file the task references does not exist.
   - AGENT_BROWSER_IDLE_TIMEOUT_MS is present in NO process environment on the host (a full /proc/*/environ scan), in NO systemd unit Environment (ensemble-main.service, ensemble-demo.service), in NO unit file under /etc/systemd/system or ~/.config/systemd/user, in NO .env file, and NOWHERE in the repository.
   - The live daemon is /home/nea/agents-ensemble/current/ensemble-prod (pid 3217783; the unit MainPID 3217646 is the launcher shell); the demo daemon is /home/nea/agents-ensemble-demo/current/ensemble-prod.
=> The three-link chain (config file -> daemon env -> browser idle timeout) is NOT reproducible on this host. The claimed proof may have run on another host, in a transient shell, or the state was lost. Therefore entry #1 is NOT seeded as 'done': the seed is evidence-gated, and on this host it lands as 'unverified' with the measured gap recorded.
```

**The discrepancy, stated plainly:** the claim was "the idle timeout is
registered", and the measurement says otherwise on this host — the
config file the task references does not exist, and the env var is
nowhere in any process environment, unit environment, unit file, `.env`
or the repository. The three-link chain is therefore **not reproducible
here**: the proof may have run on another host, in a transient shell, or
the state may have been lost.

### daemon-env is unambiguous only on a SINGLE-daemon host

The `env_var` check's `daemon-env` source reads a daemon's live
environment. Its resolution is only unambiguous when exactly one
`ensemble-prod` process exists on the host. When it cannot be
unambiguous, the resolver **REFUSES to guess** — the check reports
`daemon-env unresolvable` (with the candidate list) and FAILS rather
than reading some daemon's environment at random. That refusal is the
correct outcome: the environment of the WRONG daemon would turn a
broken config into a false pass.

On a multi-daemon host — this one carries the main daemon AND the demo
daemon — an explicit selector is therefore REQUIRED:

- **`--daemon-pid <pid>`** on the CLI command, or
- **`pid`** / **`pidfile`** on the catalog check (the two are mutually
  exclusive).

Without an explicit selector on such a host, the check does not
silently pick a process: it refuses. Fix the selector, not the
refusal.

### The rule: the seed is EVIDENCE-GATED

`seed` registers a task as `done` **only if the chain verifies at seed
time**. Otherwise it lands as **`unverified`, with the measured gap
recorded** — never quietly `done`.

This is the general rule, not a special case for entry #1:

- a seed that cannot prove the chain does not manufacture a proof;
- `unverified` is a real, reportable state — it says "this has not been
  demonstrated", not "this failed";
- the gap travels with the row, so the next reader sees WHY it is
  unverified instead of having to re-derive it;
- **entry #1 on this host is `unverified`**, with the measured gap above
  recorded against it.

### ENTRY #2 — the journald cap, re-verified READ-ONLY

**Entry #2** is the catalog task `journald-vacuum-keep-1GiB`: a
`check-config` task that re-verifies that systemd-journald's
`SystemMaxUse` cap is `1G` in `/etc/systemd/journald.conf`, read through
the `ini` kind (§3) — PATH + SECTION + KEY NAME:

```yaml
      - kind: ini
        path: /etc/systemd/journald.conf
        section: Journal
        key: SystemMaxUse
        expected: "1G"
        expected_present: true
```

**It is READ-ONLY and it carries NO `apply` block.** The cap was applied
ONCE, live, on 2026-12-08T03:52Z — before the task existed. This task
only OBSERVES the applied value; it never touches `journald.conf`, and
the loader rejects an `apply` on a `check-config` task mechanically
(§3). Its cadence is the monthly re-verification of §5: it is selected
when its last SUCCESSFUL check is 30 or more days old, and a failing
check is surfaced on every run (§6).

The live evidence of the applied cap (the receipt's raw evidence file):

```
raw evidence: .agents/maintenancer/RESULTS/evidence/journald-cap-20261208T035155Z/journald-cap-evidence.txt
   - MUTATING LEG B (the edit) — leg header at :165, the mutating command at :166
       command: sudo sed -i 's/^#SystemMaxUse=.*/SystemMaxUse=1G/' /etc/systemd/journald.conf
   - the applied value, in the config AFTER the edit — :198  SystemMaxUse=1G
```

MUTATING LEG B is the only leg of that receipt that changed anything;
the task's `ini` check is the standing, read-only re-reading of the very
same line. **What the task verifies is the LIVE file, not the receipt** —
the receipt is the history (what was applied, once, and when); the `ini`
check is the standing verification (what the file says now, every
month). The expected value `"1G"` is a size — a non-secret expected
value, which the secret rule allows (§3).

## 10. Delivery

| artifact | path | pin |
|---|---|---|
| the task CATALOG | `agents/maintenancer/one-time-tasks.yaml` | catalog `version: 1` — the loader refuses any other |
| the operator CLI | `scripts/maintenance/one_time_tasks.py` | — |
| the maintenancer SKILL | `agents/maintenancer/skills-template/one-time-task-ledger.md` | frontmatter `version: 1.0.0`, `category: maintenance`, `auto_load: false` |
| the skill registration | `agents/maintenancer/skill-set.yaml` | entry `one-time-task-ledger`, version `"1.0.0"`, `auto_load: false` |
| the CLI unit tests | `tests/unit/test_maintenance_task_ledger_cli.py` | — |
| the skill pins | `tests/unit/test_maintenance_task_ledger_skill_pin.py` | — |
| the acceptance pack | `test/packs/maintenance_task_ledger_unit_test.sh` | registered in `.agents/tester/PACKS.md` |

**The skill is a shipped artifact, not a description.** A skill that is
not delivered is not a rule — it is a document. The shipped body teaches:
the catalog vs the ledger; the selection rules (run-once at most once and
never re-applied once verified; check-config re-verified when its last
successful check is 30+ days old, read-only); done == verified and failed != done; the 3-attempt retry
bound — run-once only; check-config is never attempt-bounded — and the
escalation to a human; PLAN MODE FIRST; the exact CLI
commands; and that the weekly lane is currently PAUSED, so the skill
stays dormant until an operator resumes it.

**The acceptance pack** (`test/packs/maintenance_task_ledger_unit_test.sh`)
proves, on the merged tree:

- **L0** — the per-variable env scrub is not vacuous (a discriminating
  pair: the same child with the scrub must not see `POSTGRES_DB`, the
  control without it must);
- **L1** — the CLI unit tests, the skill pins, and the sibling modules'
  own suites;
- **L2** — the plan-mode no-mutation proof: the ledger row count and row
  content hash are unchanged, no file in the scratch tree changed, and
  the plan handler structurally references no `run`/`seed`/`prune`/`apply`;
- **L3** — the two negative controls, end to end through the CLI on an
  isolated SQLite DB: a done task is never re-selected, and a failed
  task is never recorded as done.

**The pre-merge posture** is explicit: the catalog / engine / ledger
modules are not in the delivery worktree, so the pack's sibling-dependent
legs report a **VISIBLE SKIP with the missing path named** — never a
PASS. A sibling module file that EXISTS but whose IMPORT fails is a
**FAIL**, never a skip.

## 11. What this feature does NOT do

- **It does not resume the paused weekly lane.** The lane
  `central-maintenance-weekly-v2` is PAUSED. This feature does not
  resume it, does not edit its schedule rows, and does not depend on it
  running — the CLI is an operator command, driven by a human.
- **It never mutates the daemon environment.** No env var is written, no
  unit is touched, no service is restarted, no promotion is armed. The
  CLI reads the environment; it does not change it.
- **It never carries a secret value.** The catalog holds no secret and
  no digest of one; the skill body holds no secret-shaped string; the CLI
  prints task ids, verdicts and reasons — never a DSN or a credential.
- **It never infers done-ness from the catalog file.** The catalog is the
  WHAT; the ledger is the WAS-RUN. Only the ledger can say a task is
  done, and a `done` that is not backed by evidence does not exist.
- **It does not re-apply a verified change.** A `run-once` task whose
  ledger row says `done` is never selected again.
- **It does not mark a failed task as done.** Failure is a recorded
  state — bounded at three attempts for `run-once` (then it is a
  human's problem), never silenced for `check-config`.
- **It does not prune automatically.** The retention bound (§4) is
  enforced only when an operator runs `one_time_tasks.py prune`; no
  code path — not `run`, not `seed`, not the paused weekly lane —
  invokes it on its own.

### Known breadth: the mutating commands create tables BROADLY

The three MUTATING commands — `seed`, `run`, `prune` — open the ledger
repository with `create_tables=True`, and the repository factory
(`daemon/repositories/factory.py`) responds by running
`SQLModel.metadata.create_all(engine)` — which creates EVERY table in
the SQLModel metadata, not just the ledger. This is a disclosed,
bounded behaviour:

- on a live, already-migrated database it is a NO-OP — every table
  exists and creation is check-first, so nothing is altered;
- on a brand-new database it is BROAD — the first mutating command
  materialises the whole schema, not one table.

The READ-ONLY commands (`plan`, `check`, `catalog`) avoid this
entirely: they open with `create_tables=False`, never issue DDL, and —
when the ledger table is absent — answer from a null ledger that
refuses every write. A read-only command cannot create anything,
including an empty SQLite file.
