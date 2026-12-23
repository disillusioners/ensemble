# TEST RESULTS — sonic-brace-expansion-execstart-escape (RE-VERIFY WAVE 2, revision #1)

**Verdict: TEST: PASS**
**Run:** 2026-12-23 00:30–00:47 UTC · tester: sonic-tester (fresh instance, wave 2) · worktree `/home/nea/ensemble-src-wt-brace-int` @ `9edc74600`
**Range:** `0e941e678..9edc74600` · **Tip:** `9edc74600` · **Revision under test:** `f6c5329ca..9edc74600` (HANDOFF-v2 revision #1)
**Purpose:** prove the DOCUMENTATION-ACCURACY revision disturbed NOTHING and that the mechanism proof still holds. All runs are INDEPENDENT re-runs; the handoff transcript and the wave-1 RESULTS file were used as INPUTS only, never as proof.

## What the revision actually changed (scope proof)

`git diff --name-only f6c5329ca..9edc74600` → **4 files**: the HANDOFF (docs), the wave-1 RESULTS file (folded/tracked), `daemon/services/ram_guard/platform/systemd_bus.py`, `tests/unit/tools/test_promote_cgroup_survivorship_python.py`.

- **The two mechanism files are UNTOUCHED by the revision**: `git diff --stat f6c5329ca..9edc74600 -- daemon/services/ram_guard/platform/linux_cgroup.py daemon/tools/upgrade_journal.py` → empty.
- **R2 is docstring-only, proven by AST**: parsing both revisions with docstrings stripped → `ast.dump(old) == ast.dump(new)` → **True**; the docstring text itself changed (1775 → 2185 chars). Zero code lines changed.
- **`.agents/tester/PACKS.md` untouched by the revision** (diff empty) — the pack row (line 8, tagged `sonic/brace-m2-proof`) still registers `ram_guard_execstart_brace_escape_unit_test` → gate-verifiable.

## Runs (all independent re-runs)

| # | Run | Result |
|---|-----|--------|
| 1 | Pack `test/packs/ram_guard_execstart_brace_escape_unit_test.sh` (`PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python`, `timeout 600` outer) | **LEG 1: PASS** — `23 passed, 1 skipped` (2.52 s); **LEG 2: PASS** — `2 passed` (9.23 s); **`RESULT: PASS`**, rc=0 |
| 2 | Pure pins — the handoff's 8-file pytest invocation | **203 passed, 1 skipped** (10.87 s) |
| 3 | Live two-leg proof, `-s` (the verbatim record) | **2 passed** (9.94 s) |
| 4 | Sensitivity control — the SAME live file vs base `0e941e678` (`git archive` → `/tmp/brx2-base`, import-path proven) | **1 failed, 1 passed** (9.20 s), rc=1 — RED, as designed |
| 5 | Mutant — fixed `daemon/` copy with the escape narrowed to brace-forms only (`/tmp/brx2-mut`) | **1 failed, 1 passed** (8.88 s), rc=1 — RED on the `$$` leg only |
| 6 | Positive control — the unmodified tip tree | **2 passed** (runs #1 LEG 2 and #3) |
| 7 | M1's opt-in live probes (`ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1`) | **24 passed** (7.31 s) |
| 8 | `%` probe, USER bus (tester-authored `/tmp/brx2_pct_probe.py`, house seam `LinuxCgroupEnforcer.arm`) | **RESULT: PASS** |
| 9 | `%` probe, **SYSTEM** bus (tester-authored `/tmp/brx2_pct_probe_system.py`, house seam `LinuxCgroupEnforcer(bus="system")`, run as root) | **RESULT: PASS** — NEW: the system bus was NOT measured by wave 1 |
| 10 | NOT-VERIFIABLE contract (fake pytest driver → simulated skip) | `RESULT: NOT-VERIFIABLE (live leg skipped: …)`, **rc=1** |
| 11 | VACUOUS contract (fake driver → rc=0, no summary) | `RESULT: FAIL (VACUOUS — the live leg produced NO pytest summary…)`, **rc=1** |
| 12 | Pre-existing red — tip file standalone | `ImportError: cannot import name 'SYSTEM_DEFAULT_PROJECT_NAME' from 'daemon.constants' (unknown location)` |
| 13 | Pre-existing red — the **FULLY BASE** tree (`0e941e678` archive + its own base file, same relative path) | **the IDENTICAL ImportError** → the red is fully pre-existing |
| 14 | `pytest --collect-only` on that file | `no tests collected` (0 nodes, no error) → the 203-pin count is unaffected |
| 15 | Dependent shell pack `tests/test_promote_cgroup_survivorship.sh` @ tip | **PASS=34 FAIL=11**, rc=1 |
| 16 | The SAME shell pack @ the **BASE** tree | **PASS=34 FAIL=11**, rc=1 — identical counts, identical failure list |
| 17 | R5 expectations vs the **REAL** builder (no stub) | **RESULT: PASS** — the `$`-bearing reason comes back doubled; `$`-free inner argv stays byte-identical |
| 18 | Leak gate | `git diff --quiet 0e941e678..9edc74600 -- daemon/services/ephemeral_leak_gate.py` → **byte-identical**; the three refusal codes present at base **and** at HEAD |

No failing node ids in any green run. The two reds (runs #4 and #5) are the DESIGNED controls; the red in #15/#16 is pre-existing and is NOT counted against the commission.

## LEG (a) — THE STORED FORM (verbatim, run #3, one transient user-bus unit)

```
ExecStart     : { path=/bin/sh ; argv[]=/bin/sh -c exec > /home/nea/.ens-scratch/pytest-brace/session-20261223T003328-485408-6c7a15/test_the_payload_after_the_das0/execstart-payload.out 2>&1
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
 ; ignore_errors=no ; start_time=[Wed 2026-12-23 00:33:29 UTC] ; stop_time=[n/a] ; pid=485926 ; code=(null) ; status=0/0 }
client argv   : systemd-run --user --unit=ensemble-exec-t-brx-execstart-proof.service --wait --pipe --quiet --property=MemoryMax=67108864 --property=MemorySwapMax=0 --property=OOMPolicy=stop --property=KillMode=control-group --working-directory=/home/nea/.ens-scratch/pytest-brace/session-20261223T003328-485408-6c7a15/test_the_payload_after_the_das0 --setenv=ENSEMBLE_BASH_TRACKING_ID=t-brx-execstart-proof --setenv=HOME=/home/nea/.ens-scratch/pytest-brace/session-20261223T003328-485408-6c7a15/test_the_payload_after_the_das0/unit-home --setenv=LANG=C.UTF-8 --setenv=PATH=/home/nea/.local/bin:/home/nea/.nvm/versions/node/v24.23.0/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/snap/bin --setenv=TMPDIR=/tmp -- /bin/sh -c exec > … 2>&1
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
```
⇒ ESCAPED forms present (`$${X}`, `$${#X}`, `$$$$`, `$${HOME}`, `$$n`) in BOTH the stored `ExecStart` and the client's own `/proc/<pid>/cmdline`; NO bare `${X}` / `${#X}`; the `--setenv=` values (HOME/LANG/PATH/TMPDIR) NOT escaped (the escape covers the argv after `--` ONLY).

## LEG (b) — THE SHELL'S VIEW (verbatim, SAME unit, run #3)

```
a=[abc]
len=[3]
plain=[abc]
dd=[485926]
h=[/tmp/brx-home]
pct=[%n]
guard=TRUE
cgroup=[0::/user.slice/user-1000.slice/user@1000.service/app.slice/ensemble-exec-t-brx-execstart-proof.service]
client_rc=0
```
⇒ `a=[abc]` (X set INSIDE), `len=[3]`, `plain=[abc]` (the `$X` POSITIVE CONTROL), `dd=[485926]` (a real PID = MainPID), `h=[/tmp/brx-home]` (the shell's OWN assignment, NOT the unit's HOME — the Rule-2 leg), **`guard=TRUE` at rc=0** — the false-pass shape is CLOSED.

## SENSITIVITY CONTROL — PRE/POST PAIR

| Tree | Result | LEG (a) | LEG (b) |
|------|--------|---------|---------|
| **BASE `0e941e678`** (pre-fix) | **1 failed, 1 passed** (9.20 s), rc=1 | stored ExecStart carries the RAW `${X}` / `${#X}` / `$$`; the client argv likewise | `a=[]`, `len=[]`, `plain=[abc]`, `dd=[$]`, `h=[the UNIT's HOME]`, **`guard=FALSE` at client_rc=0** (the dangerous false-pass) |
| **TIP `9edc74600`** | **2 passed** (9.94 s) | the escaped forms | `a=[abc] len=[3] plain=[abc] dd=[485926] h=[/tmp/brx-home] guard=TRUE` |

First base failure line 410 (`LEG (a): the unit's stored ExecStart does NOT carry the escaped $${X} form`). The leg GOES RED before and GREEN after — it does not pass both ways.

## MUTANT + POSITIVE CONTROL

- **Mutant (must go red):** `/tmp/brx2-mut` — the fixed `daemon/` copy with `escape_execstart_argv` narrowed from every `$`→`$$` to `${`→`$${` only. Import proof: `linux_cgroup.__file__` = `/tmp/brx2-mut/daemon/services/ram_guard/platform/linux_cgroup.py`. Result **1 failed, 1 passed** (8.88 s) — LEG (a) GREEN (`a=abc len=3 h=/tmp/brx-home guard=TRUE`, the `$${X}` / `$${#X}` forms present) but **`dd='$'`**, failing exactly `LEG (b): $$ did not reach the shell as a shell PID (systemd rendered $$ to $)`. ⇒ the proof pins the FULL "every `$` becomes `$$`" contract, not just braces.
- **Positive control (must stay green):** the unmodified tip tree → 2 passed (twice: pack LEG 2 and the `-s` run); the in-test `plain=[abc]` control is green at base, mutant AND fix.

## `%` CLAIM — VERIFIED on BOTH BUSES (systemd 255.4-1ubuntu8.18)

**USER bus** (run #8): the stored `ExecStart` AND the client argv hold `%n %N %h %t %m %H %%` VERBATIM; the shell prints them VERBATIM (`n=[%n] N=[%N] h=[%h] t=[%t] m=[%m] H=[%H] pct=[%%]`); the practical controls WORK (`date_inline=[00]` from `date +%H`, `printf_ok` from `printf "%s"`). ⇒ `%` is NOT expanded at this seam; not escaping it is correct.

**SYSTEM bus** (run #9 — NEW; wave 1 did NOT measure it): the same house seam (`LinuxCgroupEnforcer(bus="system")`, run as root), stored `ExecStart` + client argv + shell view all carry `%n %N %h %t %m %H %%` VERBATIM; `printf_ok` present; `date_inline=[00]`. ⇒ the R2 docstring's "bus-INDEPENDENT BY CONSTRUCTION … EXPECTED to match on the system bus" is now **MEASURED, not expected**. The system-bus path emitted the daemon's own legacy warning (`the over-broad polkit grant … is being revoked and this path will FAIL CLOSED once it is`) — that path is on a deprecation path, unrelated to this fix.

The `%`-bearing `$(date +%H)` also proves the doubling is an EXACT INVERSE: `$(` → `$$(` in the stored `ExecStart` → systemd renders `$$`→`$` → the shell receives `$(date +%H)` and runs the command substitution.

## LEAK GATE (the OPEN class — unchanged)

`git diff --quiet 0e941e678..9edc74600 -- daemon/services/ephemeral_leak_gate.py` → **byte-identical**. The three refusal codes are present at base **and** at HEAD, at the SAME lines: `git_path_unexpanded` (:1155), `git_root_unverified` (:1178), `git_commit_paired_index_mutation` (:1634) — 3 occurrences each. Nothing in the range alters that class; it stays a SEPARATE, fail-closed, STATE-DEPENDENT, **UNEXPLAINED** class and remains OPEN.

## THE PRE-EXISTING RED (reproduced; NOT counted against the commission)

- The tip file dies at import: `ImportError: cannot import name 'SYSTEM_DEFAULT_PROJECT_NAME' from 'daemon.constants' (unknown location)` (the stub `daemon.constants` carries only `is_reserved_source`; `daemon/services/__init__.py` now pulls the real package chain).
- **PROVEN pre-existing at the BASE COMMIT, not merely at `f6c5329ca`:** the FULLY BASE tree (`git archive 0e941e678` → `/tmp/brx2-base`, its OWN base version of the file at the same relative path, same depth) fails with the **IDENTICAL ImportError** and the identical traceback chain (`daemon/services/__init__.py:3` → `job_lock_manager.py:52` → `daemon/repositories/__init__.py:4` → `project/repository.py:36`).
- `pytest --collect-only` on that file → **`no tests collected`** (0 nodes, NO error) → the published 203-pin count is unaffected.
- **The R5 case is SOURCE-LEVEL only today.** Its only executor is `tests/test_promote_cgroup_survivorship.sh:143` (`env_scrub_python tests/unit/tools/test_promote_cgroup_survivorship_python.py`), and that executor dies at import before any assertion runs. The R5 expectations were verified INDEPENDENTLY against the REAL builder (no stub): the `$`-bearing `--reason "reboot ${TARGET}"` comes back as `reboot $${TARGET}`, the `$`-free inner argv stays byte-identical, and no un-doubled `$` survives.
- The dependent shell pack is **RED today** — and **identically red at the base**: tip `PASS=34 FAIL=11` (rc=1) vs base `PASS=34 FAIL=11` (rc=1), the SAME 11 failure names (`1 Python helper exited nonzero` + the 10 needles on its empty output). ⇒ the revision did not change the pack's shape. The needle `2 build_scope_argv inner argv byte-identical` remains a SUBSTRING of the revised PASS line (verified) → it keeps matching once the stub is repaired.

## REVISION HYGIENE

- Worktree clean at `9edc74600`: `git status --porcelain` → EMPTY; `--untracked-files=all` → EMPTY; HEAD = `9edc746005866469db8db00f6c2a62d8fc2683d1`.
- The wave-1 RESULTS file is **folded and tracked** (`git ls-files` → present; added in `9edc74600`).
- No leftover transient units from MY runs: user bus `systemctl --user list-units 'ensemble-exec-t-brx*' --all` → EMPTY; system bus `systemctl --system list-units 'ensemble-exec-t-brx*' --all` → EMPTY; `ensemble-upgrade-*` → EMPTY on both buses.
- All my scratch artefacts lived under `/tmp` (never inside the repo) and were **removed at the end of the step** (per the operator's sandbox directive): `/tmp/brx2-base` (~460 MB), `/tmp/brx2-mut` (~130 MB), `/tmp/brx2-pct`, `/tmp/brx2-pct-sys` (root-owned — removed via `sudo -n`), every `/tmp/brx2-*.log`, every `/tmp/brx2_*.py`, and my three pytest scratch sessions under `/home/nea/.ens-scratch/pytest-brace{,-base,-m1}` (other runners' sessions in those roots were LEFT IN PLACE). **Every piece of evidence quoted above is transcribed verbatim into this file, so the removal costs no reproducibility.** The only remaining artefact of this wave is this RESULTS file.

## VERIFIED vs NOT VERIFIED

**Verified:** the pack (both legs, rc=0); the no-degraded-green contract (NOT-VERIFIABLE → rc=1; VACUOUS → rc=1); 203 pure pins (203 passed, 1 skipped); both live legs on ONE user-bus unit with the verbatim stored form and the shell's view; the pre/post sensitivity pair (base RED 1 failed/1 passed → tip GREEN 2 passed); a discriminating mutant (RED on the `$$` leg) plus the positive control; `%` non-expansion on the USER bus **and the SYSTEM bus** (measured, not expected); the leak-gate class byte-identical with all three refusal codes at base and HEAD; the pre-existing red reproduced from the FULLY BASE tree and proven identical in the dependent shell pack; the R5 expectations verified against the real builder; revision hygiene (scope = 4 files, the two mechanism files untouched, R2 docstring-only by AST).

**NOT verified (named, volunteered):**
1. **The production behaviour change** — the running daemon is still PRE-fix; until the Emperor's promote, a live agent command carrying `${...}` is still eaten. Not measurable without the promote.
2. **The upgrade lane live-minted** — `upgrade_journal.build_service_argv:7021` is proven by PURE pins + the real-builder check only, never by a real mint.
3. **A non-`/bin/sh` payload and a LIST argv** — the live legs drove `/bin/sh -c <string>` only (the list form is covered by M1's pure tests).
4. **The satellites mint site** — out of scope by the commission's own decision; a `$`-bearing operator install/release path is still mangled and not refused (`_validate_unit_inputs` checks non-empty only).

**Defects found:** none new in the change. The one pre-existing red (`tests/unit/tools/test_promote_cgroup_survivorship_python.py` → its dependent shell pack) is **NOT BLOCKING for this commission** — it predates the range, the pin count is unaffected, and the revision did not alter it; the one-line stub repair remains the leader's call.
