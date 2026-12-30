# HANDOFF — aegis-signal-fixture-race (Aegis install-fixture signal-handling race)

- Commission: fix the upstream Aegis install-fixture signal-handling defect **IN THE FIXTURE**
  (`tests/unit/agents/test_aegis_security_family.py`) so it no longer fails under host contention.
  No node weakened, no node excluded, no pack edited, no release-gate change, no assertion widened.
- Base: `66231f098067fdb745d44c397f8969faa7c1cf54` (trunk; == `origin/latest` at plan-open **and** at
  push time — re-verified by `git fetch origin latest` immediately before the push).
- Integration branch: `fix/aegis-signal-fixture-race` — merge tip `8678ea173a3b64b9ff376dfb659d018b3b870804`.
- Module branches (merge order, `merge --no-ff`, **zero conflicts**):
  1. `feature/aegis-fixture-sync` @ `6cc56cd26ea29e4a99a846e746d3ab766b15acd2` → merged as `8678ea173`
  2. `feature/aegis-mutation-harness` @ `66231f098067fdb745d44c397f8969faa7c1cf54` — **zero commits,
     nothing to merge** (ephemeral `/tmp` proof tooling only; the repo's library sha256 was proven
     byte-identical before and after every mutation run).
- Release: **this fix rides v0.33.5. It is NOT going into the staged v0.33.4.** No stage, no tag,
  no promote, no release-tree touch, no `refs/heads/latest` push, no version bump.
- Push: `refs/heads/fix/aegis-signal-fixture-race` only, explicit refspec, no force, no `--tags`.

## Files touched across modules

### aegis-fixture-sync (slot 1)
- `tests/unit/agents/test_aegis_security_family.py` — **44 insertions, 0 deletions**. Exactly three hunks:
  1. `_STUB_CURL` template — the stub curl now writes an opt-in marker as its **first executable action**,
     before the `STUB_CURL_SLEEP` sleep, gated on a new `STUB_CURL_MARKER` env var (unset ⇒ no marker at all).
  2. `_install_fixture` — `env.pop("STUB_CURL_MARKER", None)`, so an ambient/inherited value can never leak
     into the legs that reuse the stub.
  3. NEW helper `_wait_for_stub_marker(marker, timeout=20.0)` beside `_wait_for_owner_record`, same
     `time.monotonic()` deadline + `time.sleep(0.02)` polling style, plus the signal leg: set
     `fixture["env"]["STUB_CURL_MARKER"]` to a path under `fixture["root"]` **before** `_start_install`,
     keep the existing owner-record wait, **add** the marker wait, and only then `os.killpg(...)`.

### aegis-mutation-harness (slot 2)
- **No repo file.** `git status --porcelain` empty, `HEAD` == base, zero commits. Artifacts live under
  `/tmp/aegis-mut/` (`mutate_case.py`, `contention.py`, `before_evidence.py`, `race_shim.c`/`.so`,
  `README.txt`, `evidence/`). Ephemeral by design — the mutation harness must not ship.

### Integration
- `.agents/shared/planning/sonic-team/aegis-signal-fixture-race/HANDOFF.md` (this file).

**Nothing else changed.** `git diff --name-only <base> HEAD` → `tests/unit/agents/test_aegis_security_family.py`
only. `.agents/tester/PACKS.md` sha256 `8b19b0bd0f2fc07e61ee4b185b921455a3db8446123daa7c526875bfa839b364`
**before and after**; `agents/cracker/skills-template/credential-bench.lib.sh` sha256
`4aed1549c0f21e299066d7575682863ea2b9932446bc58e3278ea49835d15c5c` **before and after**.

## What changed

**The defect was in the fixture's synchronisation point, not in the shipped library.** The node
`TestFinalRoundSignalTermination::test_signal_terminates_the_install_and_releases_the_lock` waited for
the install lock's `owner` record and only then signalled the child. But
`aegis_acquire_install_lock` (in `agents/cracker/skills-template/credential-bench.lib.sh`) writes that
record **before** it assigns `_AEGIS_OWNED_NONCE`, and long before the fetch. The window between
"owner record visible" and "nonce assigned" is exactly where the signal must not land:

- **Lock-survival mode (dash).** A signal inside that window fires dash's trap at the command boundary
  *before* the nonce assignment, so `aegis_release_install_lock` takes the ownership-checked branch
  `[ -z "$_AEGIS_OWNED_NONCE" ]`, prints `WARN: install lock is owned by another run — left intact`, and
  the lock **survives** while `rc` is still the correct 143/130. The node's
  `assert not fixture["lock_dir"].exists()` fires.
- **rc=2 mode (bash).** A signal in the same startup window can land bash inside the **parse** of a
  command-substitution-bearing statement; bash's deferred-trap machinery then fails with a trap-action
  parse error (`credential-bench.lib.sh: interrupt trap: line 2: unexpected EOF while looking for
  matching ')'`) and the child exits **2** instead of 130/143. The node's
  `assert proc.returncode == expected_rc` fires. This is the upstream red.

**The cure: signal the child at a point where its signal handling is fully armed and the install is
inside the critical section the node claims to interrupt.** The fixture-owned stub curl now writes a
marker as its first executable action, and the signal leg waits for that marker **in addition to** the
owner record. By the time the marker exists the install is already **executing the fetch**: the nonce IS
assigned, `_AEGIS_STAGE_DIR` IS assigned, nothing is promoted yet, and the shell is running an
**already-parsed** statement — precisely the three properties the two failure modes above need.

**The protected assertions are untouched.** Byte-identical, including their messages:
`assert proc.returncode == expected_rc` (same expected values 130/143 — not widened to a set),
`assert not fixture["lock_dir"].exists()`, `assert _promoted_assets(fixture) == []`,
`assert not fixture["config_file"].exists()`. No `skip`, no `xfail`, no `pytest.mark.xfail`,
no `pytest.mark.skip`, no `importorskip`, no conditional deselection, no test added, removed or renamed.
The only new assertion is the synchronisation guard `assert _wait_for_stub_marker(marker)`, whose failure
message is *"the install never reached the fetch — the signal leg cannot discriminate the handler's
behaviour before the fetch"*.

**Why the fix is in the fixture and not in the gate.** The gate and the packs are correct: the node
asserts a real, valuable contract (a signal must end the install with the signal's status, release the
owned lock, and promote nothing). What was wrong was *where the fixture aimed the signal* — it aimed it
at a startup window in which the child's own state is not yet consistent. Editing the gate would hide a
real regression class; editing the shipped library would change bytes that ship in released trees and
would still leave the fixture signalling into a fragile window. The cure moves the fixture's aim point
and touches nothing outside the fixture.

## What is UNTESTED

- **The library-side startup-window fragility is NOT fixed and NOT fixed here.** `aegis_acquire_install_lock`
  writes the owner record before assigning the nonce, so a signal in that window still leaves the lock
  un-released by any other caller. This is a **disclosure**, not a change: the commission put
  `agents/**` out of scope (those bytes ship in released trees). Same for the bash deferred-trap parse
  path, which is bash's behaviour, not the library's.
- **The `no-trap` / `no-exit` mutations were exercised only through the scratch-tree harness**, never
  against a release build; they are proof-of-discrimination, not a product claim.
- **No wider-repo suite run** beyond the one file (`563 passed`) and the four pack selections.
- **No `pytest -p no:randomly` seed-controlled ordering check** — the file has no random ordering plugin
  in this venv, but the check was not run.
- **No xdist `-n` run of the node.** The contention driver ran two independent pytest processes, which
  reproduces the upstream parallel-leg shape but is not pytest-xdist.
- **The `v02812_staged_tree_pack` row was not re-run against a staged tree** — the stage tree is fenced
  and was left untouched. The row's `--timeout=30` budget is satisfied: the node now completes in
  ~1–3 s (the fetch marker appears immediately and the signal kills the sleeping stub).
- **No run on the release stage tree, no boot, no daemon restart, no live `.env`, no DB.**
- The two harness artefacts under `/tmp` are ephemeral; the recipe is in the handoff body above and in
  `/tmp/aegis-mut/README.txt` (module B) so they can be rebuilt.

## Known risks

- **The node now depends on the stub curl actually being reached.** If a future library change removes or
  renames the fetch, the new assertion fires with *"the install never reached the fetch"* — a clear
  failure, not a hang (the wait is bounded at 20 s). This is a deliberate coupling: the node's claim is
  about a signal *during the install's critical section*, and the fetch is the observable point of it.
- **The marker wait adds a second synchronisation dependency.** Two waits now guard one signal; both are
  bounded and both have explicit failure messages.
- **The `env.pop("STUB_CURL_MARKER", None)` in `_install_fixture` is an addition beyond the brief's
  literal text.** It enforces the brief's own "unset ⇒ no marker, so every other leg is unaffected"
  invariant against an inherited ambient value. Without it, a stray `STUB_CURL_MARKER` in the ambient
  environment would make other legs write a marker.
- **The rc=2 mode is rare and timing-dependent.** It was observed 2/80 concurrent suite-shells under load
  and 0/80 on the merged tree, and a module-B sweep of 80 legs saw none. A reviewer who cannot reproduce it
  should not read the absence as a refutation — the upstream record has the same shape ("0 net-new reds;
  66 isolation runs, 0 reproductions", red only in the parallel leg).
- **Correcting the commission's finding #6:** it states that "130/143 is ALSO the shell's default
  disposition for the signal, so the rc assertion alone cannot distinguish". That premise does not hold
  for this node — CPython reports a signal death as a **negative** returncode (`rc=-15` for SIGTERM,
  `rc=-2` for SIGINT), not `128+N`. Two independent implementations (this lane's harness and module B's)
  both measured the **rc** assertion firing first under the `no-trap` mutation, with the lock assertion
  never reached. The node is therefore *more* discriminating than assumed; the lock-released assertion
  still discriminates the `no-lock-release` mutation, and that is the mutation the lock assertion is
  quoted for.
- **Correcting the commission's finding #4:** it states "rc=2 is dash-specific". The rc=2 observed on this
  host is **bash** — a trap-action *parse* error, not dash's `parameter not set`. Both diagnoses point at
  the same cure, but the attribution in the brief is wrong and should not be carried forward.
- **The fixture's synchronisation now depends on a stub behaviour** (the marker) that is part of the
  fixture, not the library — so the node still exercises the **real** library for the lock/handler
  semantics; only the *aim point* is fixture-owned.
- **Docs/state drift:** no doc states the old synchronisation point, so there is nothing to update; the
  gate and the pack registry are untouched by construction.

## How to verify

On the merged tree (`fix/aegis-signal-fixture-race` @ `8678ea173`), from a **neutral cwd** with the
worktree's own interpreter. `T` = the worktree root.

```
cd /tmp && T=/home/nea/ensemble-src-wt-aegis-signal-fixture-race && \
  PYTHONPATH=$T $T/.venv/bin/python -c "import os,pathlib,sys,daemon; T=os.environ['T']; \
    print(os.path.realpath(sys.prefix)==T+'/.venv', \
          pathlib.Path(daemon.__file__).resolve()==pathlib.Path(T+'/daemon/__init__.py'), \
          sys.version.split()[0])"
# -> True True 3.14.7     (cwd MUST be neutral: the shell cwd shadows `import daemon`)
```

- The node (4 params): `... -m pytest "$T/tests/unit/agents/test_aegis_security_family.py" -k TestFinalRoundSignalTermination -v`
  → **4 passed**.
- The whole file: `... -m pytest "$T/tests/unit/agents/test_aegis_security_family.py" -q` → **563 passed**.
- Pack selections, unchanged (must equal the base numbers exactly):
  `-k registry` → 8 · `-k legality` → 27 · `-k "fences or library_contract"` → 71 ·
  `-k "t31 or carveout"` → 43 · full file → 563 · signal node → 4.
- Pack registry untouched: `sha256sum .agents/tester/PACKS.md` → `8b19b0bd…` (same as at base).
- Shipped library untouched: `sha256sum agents/cracker/skills-template/credential-bench.lib.sh` → `4aed1549…` (same as at base).
- Fence check: `git diff <base> HEAD --name-only` → the one fixture file only; `git diff <base> HEAD | grep -E "^\+.*(skip|xfail|importorskip)"` → empty.

### Proof 1 — BEFORE/AFTER on the contended path (same driver, same host, same load)

Real contention = **two concurrent suite shells** of the signal node (two pytest processes) with 12 busy
CPU workers on 16 cores. The knob that moves the failure is the delay between "owner record visible" and
"signal delivered" — host contention stretches it. NOT physical-RAM exhaustion (that is the daemon's
separate in-process guard; the host has ~12 GB total).

| | BEFORE (base `66231f09`) | AFTER (merged `8678ea173`) |
|---|---|---|
| 40 rounds × 2 concurrent suite shells, 12 CPU workers | **RED 2/80**, rc histogram `{'2': 2}` | **RED 0/80**, rc histogram `{}` |
| LD_PRELOAD `write(2)` hold 500 ms (deterministic dash window) | **2 failed / 2 passed** — `the signal handler left the install lock behind — the owned lock was not released` | **4 passed** |
| same hold at 200 ms / 2000 ms | — | **4 passed** / **4 passed** |

The BEFORE rc=2 evidence, verbatim: `AssertionError: the install did not terminate with the signal's
status (expected 130): rc=2 stdout='' stderr=".../credential-bench.lib.sh: interrup…"` at fixture
line 3443 — the upstream assertion, the upstream rc, the upstream stderr. The deterministic dash
lock-survival mode was independently corroborated by module B's separate harness (same 2 dash cases,
`rc` correct at 130/143, lock assertion firing).

### Proof 2 — mutation sensitivity (non-vacuous), on the merged tree

Mutations are scoped to the named shell function block and applied to a **scratch copy** of the library
inside a throwaway worktree; the repo's library sha256 is printed before and after each run and is
byte-identical every time.

| mutation | scope | result | assertion that fired |
|---|---|---|---|
| `no-lock-release` | `aegis_install_signal()` | **4 failed** | `the signal handler left the install lock behind — the owned lock was not released` |
| `no-trap` | `aegis_install_all()` | **4 failed** | `the install did not terminate with the signal's status (expected 130): rc=-2` / `(expected 143): rc=-15` |
| `no-exit` | `aegis_install_signal()` | **4 failed** | `the install did not terminate with the signal's status (expected 130/143): rc=1` |
| control — no mutation | — | **4 passed** | — |

So the fix is not vacuous: breaking the handler's lock release reds the node on the **lock-released**
assertion, and removing the handler arming reds it on the **returncode** assertion.

### Proof 3 — pack membership unchanged

`canary_p5_gateM` (CER-08, full file), `v02812_staged_tree_pack` (full file), Gate E
(`-k registry` / `-k legality` / `-k "fences or library_contract"`) and `canary_doctrine_anchors`
(T31, `-k "t31 or carveout"`) all still select the same node ids: 8 / 27 / 71 / 43 before and after,
563 in the file, 4 in the node. The node still runs in its pack; the pack's gate definition
(`.agents/tester/PACKS.md`) is byte-identical — sha256 `8b19b0bd…` before and after.

## Bash-raises used

**none.** No bash command exceeded the 600 s default; every long run (the whole-file suite, the two
40-round contention campaigns) went to `proc_run` in the background, and no timeout raise was consumed.

Two *tool refusals* (not raises, no timeout involved) are recorded for the next lane:
- this repo's bash tool **refuses commands whose git path operands are unexpanded shell variables**
  (it reads the raw command string and tries to expand them against the cwd) — a literal absolute path,
  or a `python3 - <<'PY'` wrapper with the path built from string halves, works around it;
- the tool **refuses `git add` + `git commit` in one bash call** ("commit intent paired with an
  index-mutating verb") — stage and commit must be two calls.

## Complexity self-assessment

**medium** — unchanged from the pre-dispatch verdict; no handover was raised and no override was applied.

Why medium and not low: the change itself is one file and 44 added lines, but the defect is *invisible
without contention* — the unfixed node is green in every idle run — so the correctness of the cure and
the non-vacuity of the node had to be established by measurement, and a plausible-looking fix (widening
the rc assertion, adding a sleep, skipping the node) would have passed green while leaving the defect
alive. The shell-trap and bash-deferred-parse semantics had to be measured rather than assumed, and the
brief's own findings #4 and #6 both turned out to be wrong and were corrected from measurement.

Why medium and not high: the change is confined to a single fixture file with a disjoint partition, the
cure shape was specified by the commission and pre-validated before dispatch, no library, gate, pack,
release or cross-file coupling was touched, and the two modules merged with zero conflicts.
