# TEST RESULTS — sonic-brace-expansion-execstart-escape

**Verdict: TEST: PASS**
**Run:** 2026-12-22 23:23–23:31 UTC · tester: sonic-tester · worktree `/home/nea/ensemble-src-wt-brace-int` @ `f6c5329ca`
**Range:** `0e941e678..f6c5329ca` · **Commission commits:** `864ec2963` (fix), `0dd24bfa1` + `fb0b10342` (live proof + pack + PACKS row), `3433fa4e1` (satellites pin)
**Sibling base advances in the range (NOT this commission):** RAG-probe lane (`026872384`), loop-starve fix + v0.32.135 (`6bc4bde7d`), docs-only addendum (`01b9b033a`). Verified: only `864ec2963` touched the three fix files in the range.

## Runs (all independent re-runs; handoff transcript NOT used as proof)

| # | Run | Result |
|---|-----|--------|
| 1 | Pack `test/packs/ram_guard_execstart_brace_escape_unit_test.sh` (`PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python`) | **LEG 1: PASS** — `23 passed, 1 skipped` (2.44 s); **LEG 2: PASS** — `2 passed` (8.89 s); **RESULT: PASS**, rc=0 |
| 2 | Pure pins (handoff "How to verify" pytest invocation, 8 files) | **203 passed, 1 skipped** (8.68 s) |
| 3 | Live two-leg proof, `-s` (fix tree) | **2 passed** (9.20 s) |
| 4 | Sensitivity control — SAME live file vs base `0e941e678` (`git archive` → `/tmp/brx-base`, import-path proven) | **1 failed, 1 passed** (11.90 s) — RED, as designed |
| 5 | Mutant — fixed copy with escape narrowed to `${` only (`/tmp/brx-mut`) | **1 failed, 1 passed** (12.66 s) — RED on the `$$` leg only |
| 6 | Positive control — fix tree (same live file, in-tree run) | **2 passed** (8.88 s) |
| 7 | `%` probe (tester-authored `/tmp/brx_pct_probe.py`, user bus) | **1 passed** (10.13 s) |
| 8 | M1 opt-in probes (`test_ram_guard_execstart_escape.py` with `ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1`) | **24 passed** (7.31 s) |
| 9 | NOT-VERIFIABLE contract (fake pytest driver → simulated skip) | `RESULT: NOT-VERIFIABLE (...)`, **rc=1** — no degraded green |
| 10 | VACUOUS contract (fake driver → rc=0, no summary) | `RESULT: FAIL (VACUOUS ...)`, **rc=1** |

No failing node ids in any green run. Quarantine ledger: not consulted for reds — no reds in the fix tree.

## LEG (a) — THE STORED FORM (verbatim, fix tree, run #3)

```
ExecStart     : { path=/bin/sh ; argv[]=/bin/sh -c exec > <tmp>/execstart-payload.out 2>&1
X=abc
HOME=/tmp/brx-home
echo "a=[$${X}]"
echo "len=[$${#X}]"
echo "plain=[$$X]"
echo "dd=[$$$$]"
echo "h=[$${HOME}]"
echo "pct=[%n]"
n=$${#X}; if [ -n "$$n" ]; then echo guard=TRUE; else echo guard=FALSE; fi
echo "cgroup=[$$(cat /proc/self/cgroup)]"
sleep 8
 ; ignore_errors=no ; start_time=[Tue 2026-12-22 23:23:02 UTC] ; stop_time=[n/a] ; pid=395471 ; code=(null) ; status=0/0 }
client argv   : systemd-run --user --unit=ensemble-exec-t-brx-execstart-proof.service --wait --pipe --quiet
  --property=MemoryMax=67108864 --property=MemorySwapMax=0 --property=OOMPolicy=stop
  --property=KillMode=control-group --working-directory=<tmp> --setenv=ENSEMBLE_BASH_TRACKING_ID=t-brx-execstart-proof
  --setenv=HOME=<tmp>/unit-home --setenv=LANG=C.UTF-8 --setenv=PATH=… --setenv=TMPDIR=/tmp -- /bin/sh -c <same escaped script>
```
⇒ ESCAPED forms present (`$${X}`, `$${#X}`, `$$$$`, `$${HOME}`, `$$n`), NO bare `${X}`/`${#X}` in EITHER the stored `ExecStart` or the client's own `/proc/<pid>/cmdline`; `--setenv=` values NOT escaped (all `$`-free in this run; the `$`-bearing case is pinned by `test_head_flags_are_untouched_including_setenv_values`).

## LEG (b) — THE SHELL'S VIEW (verbatim, same unit, run #3)

```
a=[abc]
len=[3]
plain=[abc]
dd=[395471]
h=[/tmp/brx-home]
pct=[%n]
guard=TRUE
cgroup=[0::/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-t-brx-execstart-proof.service]
client_rc=0
```
⇒ `a=[abc]` (X set INSIDE), `len=[3]`, `plain=[abc]` (the `$X` POSITIVE CONTROL), `dd=[395471]` (real PID = MainPID), `h=[/tmp/brx-home]` (the shell's own assignment, NOT the unit's HOME), **`guard=TRUE` at rc=0** — the false-pass shape is closed.

## SENSITIVITY CONTROL — PRE/POST PAIR

| Tree | Result | module (import proof) | LEG (a) | LEG (b) |
|------|--------|----------------------|---------|---------|
| **BASE `0e941e678`** (pre-fix) | **1 failed, 1 passed** (11.90 s) | `/tmp/brx-base/daemon/.../linux_cgroup.py` | RAW `${X}`/`${#X}`/`$$` in stored ExecStart AND client argv | `a=[]`, `len=[]`, `plain=[abc]`, `dd=[$]`, `h=[the UNIT's HOME]`, **`guard=FALSE` at client_rc=0** |
| **FIX `f6c5329ca`** | **2 passed** (9.20 s) | `/home/nea/ensemble-src-wt-brace-int/daemon/.../linux_cgroup.py` | escaped forms | `a=[abc] len=[3] plain=[abc] dd=[395471] h=[/tmp/brx-home] guard=TRUE` |

The leg GOES RED before and GREEN after — it is not a leg that passes both ways. First base failure line 410 (`LEG (a): the unit's stored ExecStart does NOT carry the escaped $${X} form`).

## MUTANT + POSITIVE CONTROL

- **Mutant (must go red):** copy of the fixed `daemon/` with `escape_execstart_argv` narrowed from every `$`→`$$` to `${`→`$${` only (the plausible "optimize to braces" regression). Result **1 failed, 1 passed** — LEG (a) GREEN (`a=abc len=3 h=/tmp/brx-home guard=TRUE`, `$${X}`/`$${#X}` present) but **`dd='$'`**, failing exactly `LEG (b): $$ did not reach the shell as a shell PID (systemd rendered $$ to $)`. ⇒ the proof pins the FULL "every `$` becomes `$$`" contract, not just braces.
- **Positive control (must stay green):** the unmodified fix tree → 2 passed; and the in-test `plain=[abc]` control is green at base, mutant AND fix (the harness itself is not broken).

## `%` CLAIM — VERIFIED on the user bus (systemd 255.4-1ubuntu8.18)

Tester-authored probe (`/tmp/brx_pct_probe.py`, same public seam `LinuxCgroupEnforcer.arm`): stored `ExecStart` holds `%n %N %h %t %m %H %%` VERBATIM; the systemd-run client argv too; the shell prints `n=[%n] N=[%N] h=[%h] t=[%t] m=[%m] H=[%H] pct=[%%]` verbatim, and the practical controls still WORK: `date=[23]`, `printf=[x]`. M1's opt-in probes extend this to the LIST-argv form (`/bin/echo list_pct=[%n]` → `list_pct=[%n]`). ⇒ **`%` is NOT expanded at this seam; not escaping it is correct.**

## OPEN-CLASS GUARD (item 7)

`git diff --quiet 0e941e678..f6c5329ca -- daemon/services/ephemeral_leak_gate.py` → **byte-identical**. The three refusal codes (`git_root_unverified` :1178, `git_path_unexpanded` :1155, `git_commit_paired_index_mutation` :1634) are present 3× at base and 3× at HEAD. Nothing in the range alters that class — it remains OPEN/UNEXPLAINED. (The only diff mentions are the HANDOFF prose, a hunk-header context line in `ephemeral_bash.py`, and the RAG lane's test fixtures.)

## VERIFIED vs NOT VERIFIED

**Verified:** the pack (both legs + the NOT-VERIFIABLE/VACUOUS contracts), 203 pure pins, both live legs on one user-bus unit, the pre/post sensitivity pair, a discriminating mutant, the `%` non-expansion (string + list argv, user bus), the leak-gate class untouched, no leftover transient units, worktree clean of code edits.

**NOT verified (named):**
1. **The production behaviour change** — the running daemon is still PRE-fix. Demonstrated live: `X=abc; echo "live_brace=[${X}]"` through the agent bash lane printed `live_brace=[]` (eaten) at 23:31Z. Until the Emperor's promote, no live agent command benefits from the fix.
2. **The system bus** (`ENSEMBLE_TRANSIENT_BUS=system`) — only the user bus was driven live; the argv shape is pinned for both buses (pure).
3. **The upgrade lane live-minted** — `upgrade_journal.build_service_argv:7021` is verified by pure pins only (`test_agent_restart.py`, `test_promote_cgroup_survivorship_python.py`), never by a real mint.
4. **`%` on the system bus** — the user-bus measurement does not transfer automatically.

**Residuals (documented, not defects of this change):** a `$` in a satellites operator install/release path is still mangled and not refused (`_validate_unit_inputs` checks non-empty only; pinned NOT-AFFECTED for the static template by `tests/unit/satellites/test_start_unit_execstart_dollar_free.py`); payloads that intended systemd-side `${...}` expansion now get shell semantics (correct; zero in-tree callers).

**Defects found:** none new. No file:line to name.
