# sonic-tester RESULTS — RAG (LightRAG) dependency health probe + alert (RE-VERIFY)

**TEST: PASS**

- **Commission:** `sonic-team/rag-dependency-health-probe` — RE-VERIFY leg (the previous tester instance died on its step budget without a verdict; no verdict carries across tips).
- **Tip under test:** `19e0572d08945ae2a00b82e145ba092a80bd3e56` (`origin/latest` at dispatch; the canonical checkout was on a STALE detached HEAD `bf4bfde6e` and was NOT tested).
- **Test tree:** scratch worktree `/tmp/sonic-rag-reverify/wt` (created for this lane, closed through the Close Gate — receipt below).
- **Interpreter:** `/home/nea/ensemble-src/.venv/bin/python` (the project venv), with the worktree as cwd/PYTHONPATH. Import isolation proven: `import daemon` → `/tmp/sonic-rag-reverify/wt/daemon/__init__.py` (NOT the canonical checkout).
- **Ambient env:** no `POSTGRES_*` / `EMBEDDING_*` / `BLUEPRINT_*` / `SYSTEM_ENCRYPTION_KEY` / `ENSEMBLE_NOTIFY_USER_*` / `OPENAI_*` / `LIGHTRAG_*` / `RAG_*` variable was present in the lane's environment (name-only scan) — nothing could leak into or out of the runs.

## 1. Unit suites — PASS

```
.venv/bin/python -m pytest tests/unit/rag/ tests/unit/services/test_rag_health_delivery.py \
  tests/unit/scripts/test_rag_health_probe_env.py tests/unit/test_notify_user_tool.py -q
→ 235 passed in 41.46s   (exit 0)
```

**235 passed / 0 failed** — exactly the HANDOFF's expected figure. Re-run inside the registered pack: `235 passed in 38.01s`.

## 2. Proof harness — PASS (own scratch evidence dir; committed receipts untouched)

```
.venv/bin/python scripts/maintenance/rag_health_probe_proof.py --evidence-dir /tmp/sonic-rag-reverify/evidence
→ exit 0
```

| Leg | Proves | Checks | Result |
|---|---|---|---|
| 1 | bad host → the failure streak climbs and the alert fires EXACTLY ONCE | 39/39 | PASS |
| 2 | negative control: one bad-host cycle notifies nobody | 4/4 | PASS |
| 3 | good host → silence, and the failure streak RESETS | 8/8 | PASS |
| 4 | recovery → EXACTLY ONE recovery note, then silence | 9/9 | PASS |
| 5 | durability: the streak survives the PROCESS boundary | 6/6 | PASS |
| 6 | fidelity independence: a fidelity failure does not reset the health streak | 4/4 | PASS |
| 7 | **F1 anti-oscillation**: a PARTIAL outage (health 200 / fidelity down) holds the alert — one alert, ZERO recoveries, the failing streak never resets | 27/27 | PASS |

`SUMMARY pass=7 fail=0 not_proven=0 safety=PASS proof_complete=True` — **97 checks** (39+4+8+9+6+4+27).

Machine-readable evidence (`mutation-proof.json`): `summary={total:7, pass:7, fail:0, not_proven:0, safety_ok:true, proof_complete:true}`; `safety={capture_only_on_every_invocation:true, real_notification_sent:false, live_state_file_touched:false, live_capture_file_touched:false, kept:false}`; hosts = good `https://rag.mtri.app` / bad `http://127.0.0.1:9`; every state/capture file under `/tmp/`. The real `~/.local/state/ensemble/rag-health-state.json` was NOT created (only a pre-existing `disk-inflight-state.json` from 2026-12-10 is there).

## 3. Sensitivity — the mutant MUST go RED, and it DID

**Mutant (a) — the F1 fix reverted in `daemon/rag/health_probe.py`** (`_advance_state`): the OK branch was changed from "reset only the OK'd streak, and recover ONLY when BOTH streaks are 0" back to the pre-fix defect — **ANY OK outcome resets BOTH streaks and fires recovery while `alert_active`**.

Planted in the scratch copy only (original bytes snapshotted first — `sha256 1663ae0905ccdfd80ca7023902635e63d345d61a416bb4263087ee40d89294b3`; restore was a byte copy, NEVER `git checkout`).

**RED output (harness caught it):**

```
rag-health-probe-proof: WARNING — LEG 6 NOT PROVEN
rag-health-probe-proof: LEG 1 ... -> PASS (39/39 checks)
rag-health-probe-proof: LEG 2 ... -> PASS (4/4 checks)
rag-health-probe-proof: LEG 3 ... -> PASS (8/8 checks)
rag-health-probe-proof: LEG 4 ... -> PASS (8/8 checks)
rag-health-probe-proof: LEG 5 ... -> PASS (6/6 checks)
rag-health-probe-proof: LEG 6 ... -> NOT_PROVEN (0/0 checks)
rag-health-probe-proof: LEG 7 partial outage: the alert holds and never oscillates while one check stays down
    -> FAIL (0/2 checks — failed: the alert fires against the partial outage (health OK, fidelity down);
                              the partial outage holds the alert)
rag-health-probe-proof: SUMMARY pass=5 fail=1 not_proven=1 safety=PASS proof_complete=False
→ exit 1
```

**LEG 7 FAILED with the exact F1 defect named**, and the harness refused to certify (`proof_complete=False`, `not_proven=1`) — a green leg that cannot distinguish a broken instrument from a working one does not exist here. LEG 6 also degraded to NOT_PROVEN because this mutant is BROADER than the historical defect (ANY OK wipes both streaks, so the fidelity-independence premise no longer holds) — a stronger discrimination, not a weaker one. LEGs 1–5 stayed green, matching the HANDOFF's claim that LEG 7 is the discriminator.

**Revert:** the original bytes were restored and verified — `sha256 1663ae09…` on both the restored file and the snapshot, `git status --porcelain` empty, `git diff --stat` empty (whole worktree clean).

## 4. Positive control — the UNMODIFIED merged tree passes

```
.venv/bin/python scripts/maintenance/rag_health_probe_proof.py --evidence-dir /tmp/sonic-rag-reverify/evidence-positive-control
→ exit 0
→ LEG 1 PASS (39/39) · LEG 2 PASS (4/4) · LEG 3 PASS (8/8) · LEG 4 PASS (9/9)
  LEG 5 PASS (6/6) · LEG 6 PASS (4/4) · LEG 7 PASS (27/27)
→ SUMMARY pass=7 fail=0 not_proven=0 safety=PASS proof_complete=True
```

Green again after the revert (and green a third time inside the registered pack: `RESULT: PASS`).

## 5. Fence check — PASS

| Check | Result |
|---|---|
| `git diff 76fdca5d5..19e0572d0 -- daemon/api.py daemon/rag/config.py` | **EMPTY** (the dispatch's required check) |
| broader boot-path list (`daemon/api.py`, `daemon/rag/config.py`, `daemon/rag/__init__.py`, `daemon/manager.py`, `daemon/config.py`, `config.yaml`, `daemon/services/maintenance.py`, `daemon/tools/notify_user.py`, `daemon/tools/room.py`) | **EMPTY** — every daemon boot-path file byte-unchanged |
| new dependency manifests in the instrument diff | **NONE.** `pyproject.toml` and `uv.lock` appear in the merged range but the diff is a VERSION STRING ONLY (`0.32.116` → `0.32.117`, same in `daemon/__init__.py`) from the sibling blueprint-token-cost lane — no dependency added by anything in the range |
| `RAG_IS_REQUIRED` / boot gate | not changed (the occurrences in the range are PROSE inside the new runbook/HANDOFF, plus the sibling lane's unrelated edits) |
| instrument's own file set | the 13 files declared by the HANDOFF (probe core, delivery, runner, service/timer units, proof harness, 3 test files, runbook, evidence, HANDOFF) |

## 6. NOT VERIFIABLE by this lane (volunteered)

1. **Real Discord API transport** — the transport seam is faked in the unit tests; no real Discord REST call was made.
2. **Live notification delivery** — every run was capture-only; the harness asserts `capture_only_on_every_invocation=true` and `real_notification_sent=false`. "The alert lands on the production ari room" remains derived from the env-file selection (prod DSN), not observed.
3. **A daemon-down drill** — the instrument's central claim (it fires while the daemon is dead) rests on PLACEMENT + the out-of-daemon runner, not on an outage rehearsal.
4. **Systemd unit activation** — the units were never installed/enabled/started (repo artifact only); `EnvironmentFile=` semantics are unexercised by systemd.
5. **The live prod ari-room APPEND path** — only room RESOLUTION was verified read-only against prod.
6. **The `ENSEMBLE_NOTIFY_USER_*` kill-switch end-to-end through notify_user** — the test proves only that the family reaches `os.environ`.
7. **Crash-durability of the atomic state write** under a real power cut (reasoned: tmp+fsync+replace+dir fsync).
8. **The RAG host's behaviour under a REAL fault** — the host was healthy throughout (HTTP 200 `{"status":"healthy",...}`, `core_version 1.5.5`, `api_version 0320`), so the threshold's behaviour during a disk fault is inferred, not measured. NOTE: the host was DOWN ~3 h before this lane (the 2026-12-21 RAG outage) and had RECOVERED when this lane ran; the live legs therefore exercised a genuinely healthy host, and the harness's live phases are the only place that outage would show up.
9. **The engine conversion** (probe → `MaintenanceService`) — DEFERRED by the developer and escalated; nothing from it is in the tip, so there is nothing to verify.
10. **`systemd-analyze verify`** of the unit files was NOT run by this lane (the HANDOFF's step 5) — the units were not exercised here.

## 7. Registered pack (gate-verifiable)

- `test/packs/rag_health_probe_reverify.sh` (sha256 `903abd4adc036202c90bc421d851836ad0e3aa95385754f8de39526a13594e54`) — one line in `.agents/tester/PACKS.md` (block `sonic-rag-health-probe-reverify-20261221`), tagged `sonic`. Phases: import guard · unit suites (FLOOR ≥ 235 nodes + zero failures) · STATIC capture-only delivery-safety assertion (asserted BEFORE the harness executes) · the 7-leg harness (exact SUMMARY assertion) · the machine-readable evidence assertions. Run as `cd $WT && timeout 900 bash test/packs/rag_health_probe_reverify.sh` → **RESULT: PASS** on this tip.
- ⚠️ **UNCOMMITTED ARTIFACT PAIR — a lane with commit rights MUST commit the pack script AND the registry row TOGETHER.** Both currently exist only in the canonical checkout's working tree (the canonical checkout's `.agents/tester/PACKS.md` was ALREADY dirty with another lane's +121 uncommitted lines; the row was appended by explicit append, never rewriting an existing line). If the row is committed without the script, the row dangles.

## 8. Constraints honoured

- **No daemon restart**, no daemon start, no `systemctl` action, no service unit installed or started.
- **No live notification sent** — every invocation was capture-only; the harness's `REQUIRED_FLAGS` requires `--capture-only` on every invocation and the pack asserts that statically before executing it.
- **Low rate against the RAG host** — only the health GET and the sanctioned dummy auto-test POST the instrument itself performs (one request per cycle, 60 req/h by design); no corpus/document query, no data POST. Bad-host legs are SIMULATED against the closed local port `127.0.0.1:9`.
- **Nothing pushed to origin**; `git fetch origin latest` (read-only) was used by the Close Gate.
- **The canonical checkout's stale HEAD (`bf4bfde6e`) and its unrelated dirty files were NOT touched.** The two additions to the canonical working tree are this lane's own artifacts (the pack script + the appended registry row); the RESULTS file below is a third addition.
- **The committed receipts were not overwritten** — the proof harness wrote into this lane's own scratch evidence dirs.

## 9. Close Gate receipt

```
wt-close: path=/tmp/sonic-rag-reverify/wt branch=none tip=19e0572d0 guards=G2,G1,G3,G4 rc=0 kv=none
registry: before=131 after=130
```

G2 CLEAN (status empty) · G1 MERGED (`git fetch origin latest` ok; `merge-base --is-ancestor 19e0572d0 origin/latest` → 0; the tip is contained by `refs/remotes/origin/latest` and by the tag `v0.32.118`) · G3 OURS+UNPROTECTED (realpath `/tmp/sonic-rag-reverify/wt`; not the canonical checkout, not a `-base` tree, not `ensemble-src-wt-scripts-pin`, not a release-stage tree, my registry entry is DETACHED/unbranched/unlocked; the tree holding `refs/heads/latest` is ANOTHER lane's — `/home/nea/ensemble-src-wt-integrate-v0336` — reported, NOT touched) · G4 UNOCCUPIED (0 processes with a cwd under the path) · verbs: `git worktree remove` WITHOUT `--force` → rc=0; branch `none` (detached tree) → skipped; KV rows `none` (this lane wrote none). The tree directory is gone and no longer appears in `git worktree list --porcelain`.

**DISCLOSURE — the tip MOVED during this lane.** At dispatch `origin/latest` was `19e0572d0`; the Close Gate's fetch showed `origin/latest` has since advanced to `3ffc46c8c` (the tip under test is now a tagged ancestor, `v0.32.118`). This verdict is for `19e0572d0` exactly as dispatched — no verdict carries to the newer tip.
