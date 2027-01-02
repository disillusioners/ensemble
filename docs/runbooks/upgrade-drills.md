# Upgrade Drills Runbook — Self-Restart / Self-Upgrade Phase 2 (P2.3)

- **Version:** 1.0 @ f16ab3be *(B8b — final runbook-content commit of P2.3)*
- **Canonical path:** `docs/runbooks/upgrade-drills.md` — **this file is the canonical drill runbook** (P2.3 design decision D2, `phase3-plan.md`; the alternative `.agents/devops/RUNBOOKS/` location was NOT chosen — this line is the canonical-path statement D2 requires).
- **Scope:** DR-1…DR-5 are executed on **demo (7979) / sandbox only** by this initiative. §8 (live promotion) is **USER-GATED DESIGN — NEVER EXECUTED BY THIS INITIATIVE** (D3). §9 is a hard gate that precedes any live eligibility.
- **Companion docs:** `phase3-plan.md` (D1–D4, carry-over matrix, tasks T1–T9) · `test-strategy.md` §3 (drill matrix) / §4.1 (canonical clean-cycle definition) / §5 (environment discipline) · `promotion-ladder.md` (S0–S6, U1–U6) · `decisions.md` (ADR-016…034).

**Live-contact prohibition — VERBATIM from `phase3-plan.md:3-4`** (governs every drill in this runbook):

> **⛔ HARD CONSTRAINT (user directive — VERBATIM, applies throughout this phase):**
> NEVER touch the live/production ensemble environment — it is the running environment of Ari and all live agents (~/agents-ensemble, port `<live-port>`, prod DB, ENSEMBLE_DEPLOY_LIVE are out of bounds; live pids must remain untouched). ALL work/testing/drills in dev and demo only. If any plan step would require touching live, mark it as USER-GATED and design it as an explicit user-confirmed action. Sandbox instances (own port + throwaway PG) are fine.

*Redaction note: the source's live-port numeral is rendered `<live-port>` here per this file's port-literal rule — the single deviation; every other character is byte-identical to source.*

> **Port-literal rule for this file:** zero live-port literals appear anywhere below. The live port is always written *live port* in prose; the operator discovers it at runtime by install-dir-anchored process discovery (§0.4), never from this document. Demo port 7979 and sandbox ports (8377/8378 precedent) are the only port numbers written here.

**Standing live-pid-checkpoint invariant (every drill, no exceptions):** capture the live listener pid set read-only (`ps`/`lsof`, never a signal) at every drill start and end; the checkpoint output must be **byte-identical** to the DR-0 baseline at both ends. Any drift ⇒ abort the drill, change nothing else, escalate. (Phase-1 §5 precedent; `test-strategy.md` §5.5.)

---

## 0. Prerequisites (pre-drill checklist — run before every drill)

**0.1 Demo launcher/daemon version check** (`test-strategy.md` §7 assumption: the demo daemon runs the Phase-1 launcher lineage — verified, not assumed):

```bash
bash scripts/upgrade/status.sh demo
# EXPECT: resolved env triple → target=demo dir=~/agents-ensemble-demo port=7979 db=ensemble_demo
# EXPECT: journal readable; current -> releases/<ver>; no [QUARANTINED] on current
# EXPECT: "daemon :7979 /livez version=<ver>" AND "version smoke: OK" (D2/ADR-027)
curl -s localhost:7979/livez   # 200, {"status":"alive", ... "version":"<ver>"}
curl -s localhost:7979/readyz  # 200, reasons: []
```

**0.1a Stage freshness guard prerequisites** (cn 0472b31f trap family; 2026-10-04 — see §A for the full design): the staging tree MUST be at the integration tip (`git rev-parse HEAD` == `git rev-parse refs/remotes/origin/latest` or `refs/heads/latest`), AND the staged artifacts (`dist/ensemble-prod`, `frontend/dist/frontend/browser/index.html`) MUST carry well-formed `.build-provenance.json` sidecars that match the current tree (§A.2 field contract). The guard refuses with a distinct reason token (see §A.4) — for any non-trivial drill, run the **MANDATORY pre-stage recipe** in §A.3 BEFORE the stage call. DR-4's clean-promote leg (§5 (a)) is expected to pass the guard without an override.

**0.2 DR-0 record exists and is current.** First batch reference: `.agents/tester/RESULTS/2026-08-23-p2-3-dr0-preflight.md` (verdict `DR-0: CONTINUE`). **Scope ruling (FL-1):** a fresh dated DR-0 record is minted at each demo-state-changing **batch** boundary (release promoted, daemon restarted, launcher swapped) — the mint is the dispatcher's job, not a drill's. Within a batch, each drill instead performs an **inline S1–S5-shaped re-inventory** (triple, probes, family pids + lstart, launcher-state, live baseline) recorded in its own RESULTS file — per-drill write-scope is RESULTS-only.

**0.3 Dev environment:** `uv sync` — the `dev` dependency-group (PEP 735) is default-installed by bare sync since the 2026-08-24 migration, so pytest-timeout comes along. The pre-migration gotcha (bare sync stripped the dev extra → pytest-timeout drift) no longer applies. Any pack run in the same session happens after this.

**0.4 Live pid baseline capture** (write to the drill's evidence dir; never signal):

```bash
mkdir -p <evidence-dir>
# resolve the live listener READ-ONLY by install-dir-anchored process match
# (stop-ensemble.sh ownership shape — §0.6 trailing-slash excludes demo on
# substring overlap; never read live files, never select by a port literal):
LIVE="$HOME/agents-ensemble"            # §0.6 — the anchored pattern below carries the trailing slash
# Tier 1a — cmdline carries an anchored exe under the live install dir:
ps -axo pid,ppid,lstart,command | grep -E "$LIVE/(launcher\.sh|ensemble-prod|current/ensemble-prod)( |$)" \
  | tee <evidence-dir>/live-pid-start.txt
# Tier 1b — relative `./ensemble-prod` form (cwd == live install dir).
# Same column shape as Tier 1a + empty-field header suppression (`=` suffixes
# strip the column-name header line) so byte-level diff against
# live-pid-start.txt is deterministic — the prior `pid=,args=` shape missed
# ppid/lstart, so the two tiers weren't comparable and the diff always
# failed for the relative-form cases. Reviewed cycle 2 — F-3.
ps -axo pid=,ppid=,lstart=,command= 2>/dev/null \
  | awk '{if ($0 ~ /(ensemble-prod)( |$)/ || $0 ~ /(^|\/)launcher\.sh( |$)/) print $1}' \
  | while read -r p; do
      [ "$(lsof -a -p "$p" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)" = "$LIVE" ] && \
        ps -o pid,ppid,lstart,command -p "$p"
    done | tee -a <evidence-dir>/live-pid-start.txt
# resolve the listening port as an OUTPUT from the anchored pids (never an input):
lsof -nP -iTCP -sTCP:LISTEN -a -p $(awk '{print $1}' <evidence-dir>/live-pid-start.txt | paste -sd,)
# at drill end: re-run both, diff against live-pid-start.txt — MUST be byte-identical
```

DR-0 baseline for this batch: live listener pid 31150 (ppid 31130), port `<live-port>` (redacted per this runbook's rule).

**0.5 Target-triple assertion discipline.** Before ANY action on any environment, assert the **install-dir path + port + DB name** triple together — `status.sh` prints it (`echo_env_triple`); a mismatch aborts. The **one-digit-typo hazard**: the demo port and the live port differ by a single digit, and no pipeline command may ever reach live by typo. The exact install-dir string (`~/agents-ensemble-demo`) is the anchor — path mismatch aborts before any HTTP or process action (`test-strategy.md` §5.1–5.2).

**0.6 String discipline (live dir ⊂ demo dir).** The live dir name is a **substring of the demo dir name** (`~/agents-ensemble` matches inside `~/agents-ensemble-demo`). Any grep/pattern that must match the live dir — and only it — is **anchored with a trailing slash or end-anchor** (`~/agents-ensemble/`), never a bare prefix. Unanchored live-path patterns false-match the demo install.

**0.7 Drill-harness executor traps (banked from P2.3 friction — binding for every drill executor):**

1. **FL-7 — process groups: `nohup` without `setsid` stays in the spawner's process group.** A TERM sent to a wrapper's group (e.g. a `proc_stop` of a promote/rollback wrapper) kills EVERYTHING in-group — including the freshly-committed daemon tree (B6b r1→r2: TERM'd wrapper group → daemon tree killed, demo dark ≈2m08s; graceful 143, journal durable). **Always `$!`-capture the real child pid at spawn and act on THAT pid only; never TERM a wrapper that spawned nohup'd daemons — let wrappers exit naturally (file-redirect, no `tee`).**
2. **FL-8 — `pgrep -f` matches wrapper cmdlines.** The wrapper's command line contains the script text, so `pgrep -f <script>` finds the wrapper (and kills it) instead of the child. **Match by captured pid only** (`$!` at spawn); never by `pgrep -f` of a script path.
3. **FL-21 — retention with `previous=null` evicts ALL prior releases.** On a fresh-anchored journal (`previous=null`), the next commit's keep-3 retention can evict the entire prior set INCLUDING the just-superseded release — leaving **no on-disk rollback target**. **Per-cycle rollback-target check step before any rollback-dependent assertion:** journal `previous` non-null AND that release present on disk.
4. **FL-29 — the stage tag-guard requires a tagged HEAD.** After an evidence commit lands, the release tag sits ≥1 commit behind HEAD and re-staging REFUSES (`git describe --tags --exact-match HEAD` ≠ VERSION). **Detach-to-tag dance:** `git checkout <tag>` (detached HEAD; dirty doc files carry if their blobs match) → stage → `git checkout <branch>` — transient, restore the branch IMMEDIATELY; no tag moved, no new version minted (staleness rule).
5. **Doc-edit invariants for this runbook and drill evidence:** the P7 verbatim note stays byte-untouched (T2; re-grep after any edit); **zero live-port literals** anywhere authored — the live port is always `<live-port>` (or *live port* in prose); torn-write discipline — **one edit per message/command, then grep the edit marker** before the next; never batch-mutate evidence files.

---

## 1. Sandbox conventions (DR-2 and any sandbox leg)

1. **Own port** — 8377/8378 precedent; never 7979 (demo), 8079 (dev), or any live port.
2. **Throwaway PG** — `ensemble_test`-style DB **created and dropped per run**; never a shared/real DB name.
3. **Throwaway install dir + data dir** — e.g. `/tmp/ens-sbx-$$`; removed at drill end (it is drill-owned).
4. **Isolated HOME fixture** — run harness steps under `HOME=$(mktemp -d)` (`tests/test_release_journal.sh` precedent) so nothing resolves from the real home — which contains the live and demo install dirs.
5. **Zero live-port literals** in any script, command, or evidence file you author; the sandbox port is explicit (`PORT=8377`) and asserted.
6. **`ENSEMBLE_DEPLOY_LIVE` is never set** — scripts that read it treat unset = refuse live (`deploy.sh` exit-78 semantics). The upgrade suite's own live guard variable `ENSEMBLE_UPGRADE_LIVE` is likewise **never set by any drill** (live targeting exists only in §8, user-executed).
7. **Sandbox stage invocation shape** (from `stage.sh` usage): `TARGET=sandbox INSTALL_DIR=<dir> PORT=<port> [POSTGRES_DB=<db>] bash scripts/upgrade/stage.sh sandbox --version v1 --skip-build ./stub-prod`. Arg styles: the `VERSION=<v>` env form is equivalent to the `--version` flag form (both documented in `stage.sh` usage); DR-4 demo staging uses the env form — a real build from the repo unless `--skip-build` passes a stub.

---

## 2. DR-1 — tempfail→respawn full cycle (demo) [carry-over #1]

**What it closes:** "one live tempfail→recovery cycle on demo" — the exit-75→capped-backoff→respawn→recovery loop observed end-to-end (launcher suite proves it unit-level only). **Pass criterion (one line):** ≥2 exit-75→capped-backoff(5s→60s)→respawn cycles observed end-to-end with `crash_count` unchanged and `/livez`+`/readyz` green after PG restore.

### Procedure

```bash
# D1.0 — §0 checklist + pid baseline (0.4) into <ev> = evidence dir
# D1.1 — record the demo's real PG config (evidence). Demo .env carries it as
# POSTGRES_* parts (the old DATABASE_URL key is read by nothing — F-DR1-3); record
# the parts — sufficient to reconstruct the effective URL:
grep -n '^POSTGRES_' ~/agents-ensemble-demo/.env | tee <ev>/env-before.txt
# D1.2 — drill-scoped bad-PG override (R3.1: drill-scoped, restorable):
bash scripts/stop-ensemble.sh ~/agents-ensemble-demo 7979        # clean stop
# pick an unreachable LOCAL socket — an uncommon port, double-checked closed first
# (nc refused AND lsof unlisted; never a real service port):
nc -z 127.0.0.1 <closed-port>; echo "nc=$?"                      # expect refused
lsof -nP -iTCP:<closed-port> | wc -l                             # expect 0 (unlisted)
# Delivery + key (why an .env PART edit, not an ambient var): the launcher
# re-exports INSTALL_DIR/.env AFTER inheriting ambient env (ADR-014
# load_env_file — unconditional export), so ambient POSTGRES_* parts are
# clobbered back (verified 2026-08-23: demo .env L35 POSTGRES_PORT wins over
# ambient) — ambient induction is inert. The PART override POSTGRES_PORT moves
# the boot preflight AND the repositories engine together (the exit-75
# tempfail track end-to-end); POSTGRES_URL moves ONLY the checkpointer
# (F-DR1-2 split-brain → uvicorn exit-3 crash track — fenced-defect note below).
cp ~/agents-ensemble-demo/.env <ev>/env-drill-backup            # restore artifact
sed -i '' 's/^POSTGRES_PORT=.*/POSTGRES_PORT=<closed-port>/' ~/agents-ensemble-demo/.env
(cd ~/agents-ensemble-demo && nohup ./launcher.sh >> data/launcher.log 2>&1 &)
# (launch shape, F-DR1-5: this line leaves a /bin/sh -c wrapper parent next to the
#  launcher — expected; stop-ensemble.sh's TERM handles both — observed DR-1/DR-3)
# D1.3 — observe ≥2 full cycles:
tail -f ~/agents-ensemble-demo/data/launcher.log                 # exit-75 lines + backoff waits
cp ~/agents-ensemble-demo/.launcher-state <ev>/launcher-state-cycle1.txt
sleep 70; cp ~/agents-ensemble-demo/.launcher-state <ev>/launcher-state-cycle2.txt
# D1.4 — restore + recovery. FIRST stop the tempfail-looping launcher from D1.2
# (the demo launcher supervising nothing, looping on exit 75): the stop line owns it
# via stop-ensemble.sh's own verification tiers (cmdline exe-path / cwd ==
# ~/agents-ensemble-demo, launcher.sh shape; never kills by port — no live-port
# resource), assert-then-SIGTERM per the DR-0 ownership protocol precedent
# (.agents/tester/RESULTS/2026-08-23-p2-3-dr0-preflight.md — kill withheld on
# assertion failure). Restart only once the stop transcript shows the launcher
# TERMined — else a second launcher stacks on the looping one.
bash scripts/stop-ensemble.sh ~/agents-ensemble-demo 7979
cp <ev>/env-drill-backup ~/agents-ensemble-demo/.env    # undo D1.2 part override BEFORE relaunch
(cd ~/agents-ensemble-demo && nohup ./launcher.sh >> data/launcher.log 2>&1 &)
curl -s localhost:7979/livez; curl -s localhost:7979/readyz      # both 200, reasons: []
diff <ev>/env-before.txt <(grep -n '^POSTGRES_' ~/agents-ensemble-demo/.env)  # unchanged
```

The `.env` PART edit above is the ONLY working induction path: the old edit-in-place `DATABASE_URL` fallback was dead because of the KEY (read by nothing — F-DR1-3), and ambient overrides of any kind are clobbered by the launcher's own `.env` export (ADR-014). Known fenced defect (F-DR1-2, fenced post-P2.3 — `decisions.md`): ambient `POSTGRES_URL` is honored by the checkpointer chain (`daemon/persistence.py`) but ignored by `daemon/repositories/factory.py` (parts-only) — DR-1 observed one split-brain boot (engine on the real DB while the checkpointer hit the drill socket); do not mis-diagnose that as drill failure.

### Expected outputs

- Daemon boot PG-preflight fails → **exit 75** (boot-time tempfail); launcher logs the tempfail wait with **capped backoff 5s→60s** (ADR-011 ≤60s; `TEMPFAIL_BACKOFF_START_S=5`, `TEMPFAIL_BACKOFF_CAP_S=60`).
- `.launcher-state`: `last_exit=75`, `last_backoff` within 5..60, **`crash_count` UNCHANGED** (tempfail track is burst-budget-EXEMPT per ADR-011), `notified_75` may flip to 1 (informational only).
- After restore: recovery boot → `/livez` 200 within ≤60s, `/readyz` 200 `reasons: []` (**R3.1 mitigation — the post-drill `/readyz` green assertion is part of PASS**, not polish).

### Evidence to capture

Timestamped `.launcher-state` copies (≥2, showing exit-75 + unchanged `crash_count`) · `data/launcher.log` excerpt with exit-75 + backoff lines and timestamps · env override record (set + restore diff) · post-restore `/readyz` transcript · live pid checkpoint start/end (byte-identical).

### Restore of the drill

Override removed (or `.env` restored byte-identical from backup) → normal launcher restart → `/readyz` 200 asserted → no launcher abort state (`burst` track untouched) → journal untouched (no pipeline op ran).

---

## 3. DR-2 — exit-78 sandboxed smoke [carry-over #2]

**What it closes:** "fold exit-78 into Phase 2 live smoke if cheap" — the config-refuse path exercised beyond unit coverage (63/63). **Pass criterion (one line):** launcher exits **78 exactly once** with a logged refuse reason and **zero respawns** within the observation window; live pids byte-identical.

### Procedure

```bash
SBX=/tmp/ens-sbx-dr2-$$; PORT=8377; PG=ensemble_dr2_$$
createdb "$PG"
# PRECONDITION (F-DR2-1): stage.sh carries an exact-tag guard (stage.sh:106-110 —
# `git describe --tags --exact-match HEAD` must equal VERSION; ADR-009 D3 "stage
# what was built") — an untagged HEAD refuses with exit 78 BEFORE staging. Stage
# from a tagged fixture repo (tests/test_release_journal.sh:62-101 precedent:
# identical scripts + payloads in a throwaway repo, git init + commit + tag `v1` —
# same invocation, run from the fixture repo root) OR tag the repo first.
TARGET=sandbox INSTALL_DIR="$SBX" PORT=$PORT POSTGRES_DB="$PG" \
  bash scripts/upgrade/stage.sh sandbox --version v1 --skip-build ./<stub-binary>
# induce the fatal-config class (Phase-1 exit-75-smoke precedent shapes):
rm "$SBX/releases/v1/ensemble-prod"            # missing binary → boot refuses (exit 78 class)
# (info, F-DR2-3: a stage-only sandbox has no `current` — the refusal already fires
#  on absent current+flat; the rm'd binary isn't a resolution candidate. Kept as
#  belt-and-braces hardening; load-bearing only if a promote had flipped `current`.)
# launcher_swap (F-DR2-2): stage puts launcher.sh ONLY in releases/<ver>/ — the
# INSTALL_DIR root copy arrives via promote's launcher_swap step (lib.sh). A
# stage-only sandbox must run it itself (fixture precedent: real `launcher_swap v1`;
# cp + chmod is the byte-identical equivalent):
cp "$SBX/releases/v1/launcher.sh" "$SBX/launcher.sh" && chmod +x "$SBX/launcher.sh"
HOME=$(mktemp -d) PORT=$PORT INSTALL_DIR="$SBX" \
  bash "$SBX/launcher.sh"; echo "exit=$?" | tee <ev>/exit-code.txt   # expect: exit=78
sleep 60; pgrep -fl "$SBX" | tee <ev>/no-respawn-check.txt           # expect: no output (no loop)
# cleanup (drill-owned throwaway):
rm -rf "$SBX"; dropdb "$PG"; lsof -nP -iTCP:$PORT -sTCP:LISTEN      # expect: nothing listening
```

(Alternative induction of the same class: invalid/unsatisfiable env in the sandbox install — any fatal-config boot refusal, exit 78.)

### Expected outputs

- Captured **exit code 78**, immediately (no backoff — 78 is refuse-not-retry; only exit 75 is the tempfail-retry track).
- Launcher log shows the **refuse reason** (config-error class).
- **No respawn** within the observation window (exactly one attempt) — the no-loop assertion.
- Live pid checkpoint unchanged (the drill never left its sandbox).

### Evidence to capture

Exit-code transcript (`exit=78`) · launcher log excerpt with the refuse reason · no-respawn observation output · sandbox tree listing pre/post cleanup · live pid checkpoint.

### Restore of the drill

Throwaway PG dropped + sandbox dir removed + port verified free. Nothing else existed — the drill is fully self-contained; demo and live were never touched.

---

## 4. DR-3 — P7 readiness green→red→green (demo) [carry-over #3]

**What it closes:** the P7 readiness drill on a deployed daemon, with the restore semantics documented **verbatim** (T2). **Pass criterion (one line):** 6-row timestamped `200 → 503 → still-503 → 200` readiness transition captured with `/livez` 200 throughout and green restored **by restart** with the knob verified absent from the demo `.env`.

### The restore-semantics note — VERBATIM (from `.agents/tester/RESULTS/2026-08-22-ar-phase1-followups-verification.md:47`)

```text
**P7 drill on deployed daemon requires restart to restore** (env knob read per refresh tick; `readiness.py:50-67`) — document in Phase 2 drill runbook so green-restore steps aren't assumed instant.
```

I.e.: **restore = restart-required, NOT instant.** The knob (`ENSEMBLE_READINESS_FORCE_DEGRADED`) is read **per refresh tick** (`daemon/services/readiness.py:48-67`) — a one-way fail-safe that cannot false-green, but also cannot self-clear on a deployed daemon without a restart.

### Procedure

```bash
# P7.0 — §0 checklist + green baseline (row 1 of 6, timestamped):
date -u +%FT%TZ; curl -s -w '\n%{http_code}\n' localhost:7979/readyz | tee <ev>/p7-transcript.txt
# P7.1 — set the knob (drill-scoped edit, backed up — RESULTS §2 row (h) precedent):
cp ~/agents-ensemble-demo/.env ~/agents-ensemble-demo/.env.dr3-backup
# trailing-newline pre-check (FL-4): tail -c 1 must be a bare newline — on a
# no-trailing-newline .env the append would corrupt the last KEY=VALUE line; append
# the newline first if absent (never assume the demo .env's shape — DR-3's happened
# to end in \n):
[ -z "$(tail -c 1 ~/agents-ensemble-demo/.env)" ] || echo >> ~/agents-ensemble-demo/.env
echo 'ENSEMBLE_READINESS_FORCE_DEGRADED=1' >> ~/agents-ensemble-demo/.env
# P7.2 — restart to load it (manual restart procedure — stop-ensemble.sh + launcher):
bash scripts/stop-ensemble.sh ~/agents-ensemble-demo 7979
(cd ~/agents-ensemble-demo && nohup ./launcher.sh >> data/launcher.log 2>&1 &)
# P7.3 — red rows (2-3 of 6, timestamped):
date -u +%FT%TZ; curl -s -w '\n%{http_code}\n' localhost:7979/readyz   # 503 + forced reason
date -u +%FT%TZ; curl -s localhost:7979/livez                          # 200 (independence)
grep '\[Readiness\] degraded' ~/agents-ensemble-demo/data/launcher.log | tail -1
# P7.4a — clear the knob but do NOT restart yet; probe the still-red state on a
# FRESH tick (the drill's thesis — restore is NOT instant; see verbatim note).
# Wait ≥2 refresh ticks (~25s) and check `checked_at` moved past the clear:
cp ~/agents-ensemble-demo/.env.dr3-backup ~/agents-ensemble-demo/.env
sleep 25; date -u +%FT%TZ; curl -s -w '\n%{http_code}\n' localhost:7979/readyz   # STILL 503 + same forced reason
# P7.4b — restart (the only restore path on a deployed daemon):
bash scripts/stop-ensemble.sh ~/agents-ensemble-demo 7979
(cd ~/agents-ensemble-demo && nohup ./launcher.sh >> data/launcher.log 2>&1 &)
# P7.5 — green rows (5-6 of 6, timestamped):
date -u +%FT%TZ; curl -s -w '\n%{http_code}\n' localhost:7979/readyz   # 200, reasons: []
date -u +%FT%TZ; curl -s localhost:7979/livez                          # 200
diff ~/agents-ensemble-demo/.env ~/agents-ensemble-demo/.env.dr3-backup  # empty = knob gone
```

### Expected outputs

6-row timestamped transition (Phase-1 §1 P7 shape; precedent pacing 15:36:31 → 15:36:49 → 15:37:27):

| row | probe | expected |
|---|---|---|
| 1 | `/readyz` baseline | 200, `reasons: []` |
| 2 | `/readyz` post-knob+restart | **503** + forced reason |
| 3 | `/livez` same window | **200** (independence) |
| 4 | `/readyz` post-clear, **no restart yet** (thesis row) | **503** + same forced reason on a FRESH tick — `checked_at` moved past the clear (launcher exports `.env` at launch only; the refresher reads the process environ per tick) |
| 5 | `/readyz` post-clear+**restart** | 200, `reasons: []` |
| 6 | `/livez` same window | 200 |

Plus one `[Readiness] degraded` log line while red, and a clean `.env` diff after restore.

### Evidence to capture

The 6-row timestamped transcript · `.env` set/clear diff (backup ↔ working copy) · the `[Readiness] degraded` log line · live pid checkpoint start/end.

### Restore of the drill

Knob removed (`.env` restored byte-identical from `.env.dr3-backup`; backup kept as evidence) · **restart performed** · `/readyz` 200 `reasons: []` asserted. Do not report green on a knob-cleared-but-not-restarted daemon — per the verbatim note above, that state is still red until the next restart.

---

## 5. DR-4 — pipeline drills (demo) — 4 legs + MANDATORY journal reset (+ leg (e) real-seat unit, runbook arm landed P4; execution lands P5)

**What it proves:** the P2.1 pipeline (stage/promote/gate/rollback/sweep) behaves per ADR-005/012 semantics on the real demo install. **Pass criterion (one line):** the 4 legs produce journal events exactly matching ADR-005/012 semantics (`commit` / `rollback`+quarantine+cooldown / cap-`halt` / `sweep_rollback`) with demo restored green after each leg and the post-DR-4 journal reset executed + verified (counters zeroed, halt cleared).

**⚠ Rollback-safety drill constraint (D-FA4.5).** Releases built from this repo derive **`rollback_safe=false`** — the migration set contains `DROP TABLE` (→ `contains_contract_phase=true`). DR-4's rollback legs (b)/(c) therefore stage drill releases with the documented **`ENSEMBLE_ROLLBACK_SAFE=1` author override at STAGE time** (`stage.sh`'s sanctioned author-call knob — P2.1 demo-evidence precedent: drill payloads are byte-identical across the drill set, so intra-set rollback is schema-neutral). **Record EVERY use of the override in the evidence.** Real releases from this repo keep the derived `false` until the migration set is delta-scoped.

### (a) Clean promote

```bash
VERSION=v0.10.6-dr4a ENSEMBLE_ROLLBACK_SAFE=1 bash scripts/upgrade/stage.sh demo
VERSION=v0.10.6-dr4a bash scripts/upgrade/promote.sh demo; echo "exit=$?"   # expect 0
bash scripts/upgrade/status.sh demo    # current -> v0.10.6-dr4a; version smoke: OK
```

Expected: exit 0; journal history terminal **`commit`**; gates green within budgets (`/livez` ≤60s, `/readyz` ≤120s); 300s soak clean (re-probed every 30s); version verify pass.

### (b) Induced-failure auto-rollback

Deterministic gate-failure induction via `ENSEMBLE_READINESS_FORCE_DEGRADED=1` **on the TARGET env** — set in the demo `INSTALL_DIR/.env` (with `.env.dr4-backup` made first) **before** the promote's restart, so the newly-booted target daemon reads it per refresh tick and `/readyz` fails the gate.

> **⚠ HALT-TRAP LESSON — never leave the knob set.** The knob lives in the **shared** `INSTALL_DIR/.env`; the rollback path **re-gates the PREVIOUS release on the same `.env`** — a still-set knob fails the previous's re-gate too, and the leg ends in **halt-for-human instead of a clean rollback**. Clear the knob (restore from `.env.dr4-backup`) **the moment the target's gate failure appears in the promote transcript** — the repoint→restart window is the clearance window; the re-gated previous then boots green.

Sanctioned alternative (P2.1 demo-evidence precedent — avoids the knob hazard entirely): stage the target with `ENSEMBLE_BINARY_VERSION=0.99.0-gate-fail-drill`, a manifest `binary_version` the healthy daemon can never self-report — the D2/ADR-027 version-verify gate fails deterministically while `/livez`/`/readyz` stay green and nothing needs clearing. Either induction is acceptable; record which was used.

```bash
VERSION=v0.10.6-dr4b ENSEMBLE_ROLLBACK_SAFE=1 bash scripts/upgrade/stage.sh demo
cp ~/agents-ensemble-demo/.env ~/agents-ensemble-demo/.env.dr4-backup
echo 'ENSEMBLE_READINESS_FORCE_DEGRADED=1' >> ~/agents-ensemble-demo/.env
VERSION=v0.10.6-dr4b bash scripts/upgrade/promote.sh demo &   # watch transcript…
# …gate failure logged ⇒ IMMEDIATELY run the clearance (halt-trap lesson):
cp ~/agents-ensemble-demo/.env.dr4-backup ~/agents-ensemble-demo/.env
wait; echo "exit=$?"                                            # expect 1 (rolled back)
```

Expected: promote exit **1** (rolled back, env recovered); journal **`rollback`** event + target **quarantined** + **cooldown 10min stamped** + counter +1; `current` → previous; `/readyz` of previous green post-flip; all inside the 10-min outer window.

### (c) Cap-exhaustion → halt-for-human

The cap is **12 per 24h window** (ADR-005 D2, retuned 2026-12-25). The drill (`test/drills/p21_upgrade_pipeline_drill.sh`, sandbox, Phase D/D2) does NOT roll back twelve times: it **pre-seeds** `rollback_window_count` to `{"24h":11,"window_start":<now>}` (a logged fixture manipulation, the same class as its cooldown clearings) and runs **ONE manual rollback to the displaced OLDER version** — a TRUE rollback: a counted `rollback` row, count=12, `halt` armed; every promote under that halt refuses 78. **Phase D2 — the vehicle's forward flip is a promote, not a rollback:** re-seed `{"24h":2,"window_start":<now>}` (clears the halt; logged), stage a NEWER version (v9.9.6), run `rollback.sh sandbox --to v9.9.6` → exit 0, a **`promote`** history row carrying the provenance detail "forward flip via rollback vehicle → v9.9.6", NO new `rollback` row, count still 2, no new halt, `current`=v9.9.6 / `previous`=the displaced version / the on-disk pointer moved — and the following promote is NOT refused on cap (its real outcome is reported). Drill facts (header, `feature/pra-test-pins` @ `7512607e4`): the soak knob is **`ENSEMBLE_PROMOTE_SOAK_S=60` = the adaptive floor** (`lib.sh:323`; a knob below 60 clamps the floor below the approved production floor and measures a gate production cannot run — the old 4s knob failed every drill promote at the soak gate; the drill also sets `LIVEZ_BUDGET_S=6 READYZ_BUDGET_S=6` and scrubs the ambient `PORT`/`POSTGRES_DB`/`INSTALL_DIR` — sandbox-only conveniences, production defaults unchanged); tokens are **version-shaped v9.9.1…v9.9.16** (the `captured_previous` stamp gate accepts only `v<digits>(.<digits>)+` — the old `vA1`-shaped tokens halted pre-flip and stranded the txn); the **frontend build must exist** in the tree (`frontend/dist/frontend/browser` + the qa-app bundle `qa-app/index.html`, `entry.js`, `entry.css` — stage.sh refuses without it; a lane worktree lacks the gitignored dist: `bash scripts/upgrade/_build_frontend.sh` or seed a stub); from a **daemon-child shell** the drill needs **`ENSEMBLE_SUPERVISION=script`** (declared mode — its stub daemons are script-lineage; the plain-shell reference run needs none — per the test-pins lane's report; the drill file itself carries no such line). Then:

```bash
# Phase D: clear cooldown → pre-seed {"24h":11,"window_start":now} (logged fixture manipulation) → ONE manual rollback to the displaced OLDER version → the 12th arms the halt
VERSION=v9.9.5 TARGET=sandbox INSTALL_DIR="$SBX" PORT="$PORT" ENSEMBLE_PROMOTE_SOAK_S=60 bash scripts/upgrade/promote.sh sandbox && TARGET=sandbox INSTALL_DIR="$SBX" PORT="$PORT" bash scripts/upgrade/rollback.sh sandbox --to <displaced-older-version>   # clean promote, then the TRUE rollback (counted → 12th → `rollback` row + `halt`)
for i in 1 2 3; do VERSION=v9.9.5 TARGET=sandbox INSTALL_DIR="$SBX" PORT="$PORT" ENSEMBLE_PROMOTE_SOAK_S=60 bash scripts/upgrade/promote.sh sandbox; echo "attempt $i exit=$?"; done   # expect: 3× exit 78 + "HALT-FOR-HUMAN: rollback cap 12/24h reached (count=12)"  (lib.sh entry check)
```

Expected: **every promote under the armed halt refused** at preflight — repeated ×3 to prove halt stability: **all 3 refusals `rollback-cap-exceeded`** (exit 78), each journaled (P2.3 refusal journaling, commit `22f9a839`) as a `refusal` history event — shell token `reason=cap`; the tool layer surfaces the same condition as `rollback-cap-exceeded` (`upgrade_tools.py`); journal **`halt`** event (armed at rollback #12); SSE notification emitted + captured by a subscribed test client (D4/T8 alert); counters visible in the journal dump. Phase D2 then proves the accounting: the vehicle's forward flip journals **`promote`** (not `rollback`), leaves the count at 2, arms no halt, and the next promote is not refused on cap. Note D-FA4.2: cap enforcement is **entry-side only** — the rollback/sweep recovery path itself never refuses on cap. Operational recovery is the documented `halt_ack` (recorded journal action naming who/when; counters reset) — but **the drill's restore is the R3.2 reset below**, which is mandatory anyway.

### (d) Sweep-recovery of a stale `in_flight`

Induce an **orphaned flip**: run a promote against a version-lie target (the (b) alternative induction — no knob needed) and **SIGKILL `promote.sh` after the flip step** (abort-lane policy — P2.1 B4 batch, commit `edbadebf` "post-stop aborts leave the txn open for sweep recovery", stated in the `scripts/upgrade/promote.sh` header: the journal txn is left OPEN by design; `current` is left flipped). Then let the ADR-012 journal sweep converge it:

```bash
# … promote killed mid-window (post-flip); txn left in_flight, flipped:true
sleep 610   # exceed SWEEP_STALE_S (600s) — sweep fires only on STALE txns
bash scripts/stop-ensemble.sh ~/agents-ensemble-demo 7979
(cd ~/agents-ensemble-demo && nohup ./launcher.sh >> data/launcher.log 2>&1 &)
grep -i 'sweep' ~/agents-ensemble-demo/data/launcher.log | tail -5
bash scripts/upgrade/status.sh demo   # journal: sweep_rollback event; current repointed
```

Expected (decision table): in-flight **>600s & flipped** → sweep **executes rollback** (journal `sweep_rollback`; counts toward the cap + cooldown per ADR-024); in-flight **>600s & NOT flipped** → sweep **clears the txn** (no rollback — also acceptable to capture as the second branch); **≤600s (fresh)** → sweep leaves it + refuses (pipeline-busy). Capture whichever branch was induced; the flipped branch is the primary acceptance.

### (e) Promote-under-real-unit — real-seat E2E leg (P5; runbook arm landed P4 2026-09-29)

**What it proves:** the supervision-detection P1–P4 stack end-to-end on a REAL
systemd seat: the daemon runs inside a genuine **service** unit (not a
scope), a full promote classifies `UNIT_MANAGED:<unit>` at preflight, stops
via the P2 unit branch (`systemctl stop` + unit-state poll), and hands back
via the P3 **unit hand-back** (`reset-failed → is-active → start → verify
NEW MainPID + port serving`) — the A1 conforming cell `unit × UNIT_MANAGED`
on a live seat. **This leg also evidences the deploy-ownership steady-state
arm closure** (in-flight arm closed v0.16.2; steady-state arm closed by P4 —
ledger: `docs/runbooks/systemd-adoption.md` §6).

**A SERVICE, not a scope (the load-bearing distinction):** the promote
executor's own escape is `systemd-run --scope` (a SIBLING cgroup so the
executor survives unit teardown — the r-f82e fix). This leg's seat is the
opposite shape: `systemd-run` WITHOUT `--scope` mints a transient **service**
unit — its own cgroup with restart semantics, mirroring the adopted-unit
directives (`scripts/systemd/ensemble-daemon.service` static base). The unit
name MUST match the polkit pattern `ensemble-*.service`
(`^ensemble-[0-9A-Za-z@._-]+\.service$` — covered by the adoption rule,
`systemd-adoption.md` §4; the `ensemble-e2e-<ts>` prefix satisfies it).

```bash
# §0 checklist + pid baseline; env scrub per §0.7/standing discipline.
# Target: SANDBOX first (throwaway PG + fixture install per §1), then demo.
TS=$(date -u +%Y%m%d-%H%M%S)
UNIT=ensemble-e2e-$TS.service                     # matches the polkit pattern
systemd-run --unit=ensemble-e2e-$TS \
    --property=Type=simple \
    --property=Restart=on-failure \
    --property=RestartSec=10 \
    --property=RestartPreventExitStatus=78 \
    --property=SuccessExitStatus=143 \
    --property=KillMode=mixed \
    --property=StandardOutput=journal \
    --property=StandardError=journal \
    --property=TimeoutStopSec=90 \
    --working-directory=<INSTALL_DIR> \
    <INSTALL_DIR>/launcher.sh
systemctl show ensemble-e2e-$TS -p Type,MainPID,SubState   # Type=simple, running — a SERVICE

# stage a throwaway drill release (rollback-safe override per D-FA4.5), then:
VERSION=v0.16.4-dr4e ENSEMBLE_ROLLBACK_SAFE=1 bash scripts/upgrade/stage.sh <target>
VERSION=v0.16.4-dr4e ENSEMBLE_RESTART_UNIT=$UNIT bash scripts/upgrade/promote.sh <target>; echo "exit=$?"
```

Expected: promote exit 0; preflight machine line
`ENSEMBLE_SUPERVISION_RESULT=UNIT_MANAGED:ensemble-e2e-<ts>.service`; stop
leg routes `systemctl stop` + unit-state poll; hand-back verify logs a NEW
MainPID ≠ pre-stop; post-promote boot advisory (`supervision_boot`) reads
`state=UNIT_MANAGED ... unit=ensemble-e2e-<ts>.service outcome=conforming`;
journal `commit` event; gates green within budgets. **P5 owns the test ids +
assertion pack** (placeholder — do not invent them here).

```bash
# Teardown (evidence captured first): stop + clean the transient unit, then
# restore the target's normal start shape (sandbox: discard; demo: the
# documented nohup restart per §(d)) — and the R3.2 reset still applies.
systemctl stop ensemble-e2e-$TS
systemctl reset-failed ensemble-e2e-$TS 2>/dev/null || true
```

### MANDATORY post-DR-4 journal reset (R3.2) — REQUIRED before any clean cycles (T9)

The cap-exhaustion leg leaves **3 rollbacks + a halt-armed counter** in the demo journal's 24h window — deliberate drill state that would **poison the N-gate ledger**. Execute and verify the reset BEFORE T9 clean cycles begin; **the reset transcript is DR-4 evidence** (it is itself a tested restore path):

```bash
bash scripts/upgrade/status.sh demo          # 1. assert: in_flight null (post-sweep), pipeline lock free
mv ~/agents-ensemble-demo/releases/state.json \
   ~/agents-ensemble-demo/releases/state.json.archive-dr4-$(date -u +%Y%m%d-%H%M)   # 2. archive (evidence)
bash scripts/upgrade/promote.sh demo --help >/dev/null 2>&1 || true   # smoke: the script still runs post-archive (--help exits in arg-parsing, before any journal op — cannot touch the journal)
# 3. fresh init: the next pipeline op auto-inits the empty journal (lib.sh journal_init):
#    {"current":null,"previous":null,"in_flight":null,
#     "rollback_window_count":{"24h":0,"window_start":null},
#     "cooldown_until":null,"quarantined":[],"history":[]}
VERSION=v0.10.6-dr4reset ENSEMBLE_ROLLBACK_SAFE=1 bash scripts/upgrade/stage.sh demo   # triggers init
bash scripts/upgrade/status.sh demo          # 4. VERIFY: counters 24h=0, cooldown null,
                                            #    quarantined [], in_flight null → halt CLEARED
```

Notes: journal `current`/`previous` re-anchor on the next **commit**; until then `status.sh` resolves the `current` symlink independently (readlink + manifest verify) — verify the daemon's serving version stayed put across the reset. The archive file is a plain file in `releases/` — invisible to the release inventory glob; keep it as audit evidence. **Verify counters zeroed + halt cleared BEFORE any clean cycles.**

### DR-4 composition constraints (F-B6b-1/2 — banked from the B6b plan-blockers + the Option-A continue-batch)

**Constraint 1 — rollback legs REQUIRE a non-null `previous` (F-B6b-1).** A from-scratch journal (post-R3.2 reset) has `previous=null`, and the auto-rollback path (promote 8b) gates on `previous` **FIRST**: a null `previous` takes the **halt(no-previous)** branch — the daemon rests DEGRADED on the failed target; no repoint, no quarantine, no counter, no rollback evidence. Therefore: **before any rollback leg, execute TWO re-anchor clean commits** (commit 1 anchors `current`; commit 2 anchors `previous`) — both known-good versions, both full gates + 300s soak. This is exactly the Option-A continue-batch shape (B6b §12: dr4r1 → dr4r2, `previous=dr4r1` anchored ≠ null, then legs dr4b1/b2/b3 ran as designed).

**Constraint 2 — under an armed cap, the sweep induction is the `rollback.sh` orphan, NOT a killed promote (F-B6b-2).** Once the cap is armed (`count=12`), `promote_entry_check` refuses entry (`reason=cap`, exit 78) **before** `journal_open_txn` — a refused promote flips nothing, so there is no post-flip moment to SIGKILL at; the promote-path orphan induction is **unexecutable after (c)** in any ordering. The cap-legal creation path is `rollback.sh` (the D-FA4.2 recovery lane — exempt from cap/cooldown entry refusal): stage a throwaway target, run `rollback.sh demo --to <target>`, SIGKILL it **post-`journal_mark_flipped`** — leaving an orphaned `in_flight{kind:rollback, flipped:true}` — then sleep past `SWEEP_STALE_S` and restart; the launcher sweep converges it (`sweep_rollback`, counter increments past the cap, never refused). **Kill-target discipline (FL-8): capture the pid at spawn (`$!`) and kill THAT pid; NEVER `pgrep -f <script>` — the wrapper's cmdline contains the script text and matches first (B6b: the SIGKILL hit the wrapper; the real rollback.sh completed normally).**

**DR-4 verdict-token table (verbatim tokens as observed in B6b — assert these exact strings):**

| Condition | Journal history event (verbatim token) | Exit / shell token |
|---|---|---|
| Clean promote (leg a) / re-anchor commit | `commit` — "promote \<v\> committed (gate+soak green; previous=\<p\>)" | exit 0 |
| Induced-failure rollback (legs b/c) | `rollback` + `quarantine` — "auto-rollback \<v\> → \<p\> (gate fail: …; re-gate green)" / "\<v\> quarantined after gate failure (skipped by future promotes)" | exit 1 |
| Cap armed at rollback #12 | `halt` — "rollback cap 12/24h reached (count=12) — halt-for-human; promotes refused until the window resets" | exit 1 |
| Entry refused at count≥12 (13th promote) | `refusal` — `reason=cap` (P2.3 refusal journaling) | exit 78, "HALT-FOR-HUMAN: rollback cap 12/24h reached (count=12)"; tool layer surfaces `rollback-cap-exceeded` |
| Stale in-flight converged (leg d) | `sweep_rollback` (+ `halt` re-armed at count≥12) | — |

### Evidence to capture (DR-4)

Per leg: command transcript with exit codes · journal `history` JSON (per-leg event: `commit` / `rollback`+quarantine+cooldown / `halt` / `sweep_rollback`) · launcher log excerpts · SSE alert capture (leg c) · **every `ENSEMBLE_ROLLBACK_SAFE` override use** · SIGKILL timestamp + orphaned-flip proof (leg d) · **the R3.2 reset transcript + post-reset journal dump** · live pid checkpoints per leg.

### Restore of the drill

R3.2 reset executed + verified (counters zeroed, halt cleared, archive kept) · demo serving the last-known-good release with `/readyz` 200 `reasons: []` · `.env` byte-identical to its pre-drill copy (no knob left behind) · no stray `.staging.*` / lock dirs (status.sh labels any; clear via the documented stale-break if present).

---

## 6. DR-5 — Ari-driven drills (demo, sandbox rehearsal first)

**What it proves:** the P2.2 agent-facing tools (`system_restart`, `system_upgrade`, `release_info`, `upgrade_status`) work end-to-end with their gates and refusal paths, and Ari's reports match journal ground truth. **Pass criterion (one line):** `system_restart` + `system_upgrade` complete e2e via Ari's tools on demo with both refusal paths asserted (fake-confirmation, live-target) and Ari's reported state matching the journal field-for-field.

### Procedure (rehearse on sandbox first — D7 row `sandbox → demo`)

1. **`system_restart` e2e (demo-resident Ari):** tool call → graceful stop (SIGTERM path, never raw kill — ADR-016) → launcher respawn → `/livez` ≤60s → tool result delivered post-restart (sequencing verified: result is the structured terminal state, not an intermediate).
2. **`system_upgrade` e2e:** first call `dry_run` (default true, ADR-022) → plan output (target, version, rollback safety, gates) → confirming call `dry_run: false` → arm → pipeline → gates → commit; `upgrade_status` polls report the journal state-machine position (staged → flipped → gating → soaking → committed).
3. **Fake-confirmation refusal:** a turn attempting `user_confirmed: true` **without** the genuine HUMAN-origin marker + action-binding nonce → **refused** (3-factor LIVE gate, D-FA3.1; refusal tokens incl. `nonce-instance-mismatch` / `nonce-action-mismatch`; a fabricated param must NOT unlock).
4. **Live-target refusal:** `target_env=live` from a demo-resident Ari → **refused** (`env-self-match`, D-FA2.3/D-FA2.4 — self-env resolves from the staged `ENSEMBLE_SELF_ENV` marker when present, or auto-derives from launch evidence otherwise — multi-signal: frozen-binary + releases/ for sandbox; install-dir + POSTGRES_DB cross-check for live/demo; dev-shape POSTGRES_DB for dev; 2026-09-22 user directive made the marker OPTIONAL with explicit opt-out via `ENSEMBLE_SELF_ENV=0|false|no|off` preserving the strict fail-closed contract). Live `system_restart` is PROVENANCE-GATED (agent-restart, 2026-10-19 — genuine-user turn, NO nonce; anti-flap rails live-only).
5. **Report↔journal parity:** diff Ari's `release_info` / `upgrade_status` output against `bash scripts/upgrade/status.sh demo` journal dump — version, counters, `in_flight`, quarantine must match field-for-field.

**Restart-semantics accounting note (design constraint on this drill — from `test-strategy.md` §3):** an **in-flight tool call at stop is LOST** (turn resumes from the node boundary); tasks stay `PROCESSING` on crash (not `FAILED`); `StaleTaskRecovery` sweeps stale `RUNNING` >15min; MessageQueue is EPHEMERAL (`clear_all(preserve_in_flight=True)` at startup); ReportDeliveryRecovery is periodic-only (300s interval / 10-min age bound / batch 100, **no boot sweep**). **Therefore: never assert instant delivery of anything queued pre-stop — assert delivery within the recovery window (worst case: next 300s recovery tick + 10-min age bound).** The known Task↔JobItem reconciliation gap is pre-existing and OUT of P2 scope — if tripped, document, do not fix.

**Read-pair refusal journaling — FL-24 known behavior, not a gap.** Read-pair (`release_info` / `upgrade_status`) env refusals — e.g. `target_env=live` hitting `env-self-match` via `_check_target_env` — are **transcript-only by design**: the T8 journal rider rides `_refusal()` (actor-tool paths) only, and the alert taxonomy is **terminal-class** (halt / actor-refusal / rollback+quarantine). A per-call validation answer ("you asked about the wrong env") is not a terminal pipeline event — **no journal event and no SSE alert is expected, produced, or missing** for read-pair refusals; do not count journal/SSE refusal events assuming read-pair inclusion (B7 L-3; friction FL-24).

### Expected outputs

- `system_restart` transcript: stop→respawn→`/livez` ≤60s, and the tool result is the **structured terminal state delivered post-restart** — never an intermediate.
- `system_upgrade` transcript: `dry_run` plan (target, version, rollback safety, gates) → confirming call **arms** the run (deferred/armed banner + **run_id**) → `upgrade_status` polls by run_id through the journal phases (staged → flipped → gating → soaking → committed) → terminal state.
- Refusal paths (exact tokens): fake-confirmation → `user-confirmation-missing` / `nonce-instance-mismatch` / `nonce-action-mismatch` (a fabricated param must NOT unlock); live-target → `env-self-match`.
- Parity check: Ari's `release_info` / `upgrade_status` fields (version, counters, `in_flight`, quarantine) match the `status.sh demo` journal dump **field-for-field — zero diffs**.

### Evidence to capture

Tool transcripts (restart + upgrade + both refusals) · journal events per step · the parity diff (Ari report vs `status.sh` dump) · recovery-window delivery timestamps (restart semantics above) · live pid checkpoints.

### Restore of the drill

Demo green assertion (`/readyz` 200 `reasons: []`) · no `pending_op` left in the journal (`in_flight: null`) · sandbox (if used) torn down per §1.

---

## 7. Cumulative N-cycle ledger (human-copy table)

The gate measurement for S3 → live eligibility (ADR-021, N=3 user-ruled). **The machine-checkable source of truth is the demo journal (`releases/state.json`) + the ledger checker (`scripts/upgrade/ledger_check.py` + pack `test/packs/drill_ledger_unit_test.sh` — the P2.3 B2 batch); this table is the human-auditable copy, DERIVED from checker output — when they disagree, the journal wins.** Per-cycle evidence: the per-batch drill RESULTS files (`.agents/tester/RESULTS/2026-08-23-p2-3-*.md`) — each cycle row below links its file directly.

**Cycle verdicts are judged against the CANONICAL five clauses of `test-strategy.md` §4.1** (clause 1 ari-driven upgrade cycle; clause 2 restart cycle clean; clause 3 no readiness degradation outside drills; clause 4 no unintended work loss; clause 5 zero live contact). A cycle is clean iff all five pass. **Staleness:** any release/manifest change mid-count resets the count to 0 — the N gate must be satisfied by cycles all targeting the SAME release version. Failed cycles do NOT auto-reset the count; record them with cause.

**Clause judging provenance (NIT-8).** The checker (`ledger_check.py`) judges the **journal-derivable clauses only** — clause 1 (`cycle = committed promote txn`; CLEAN = zero `rollback` / `sweep_rollback` / `halt` in the txn window). **Clauses 2–5 are EXTERNAL evidence** — audited in each per-cycle RESULTS file, not derived from the journal; the checker's coverage note (updated a9b5ed6c, NIT-8) names them verbatim: *"clauses 2-5 (restart-cycle-clean, readiness log-scan, work-loss resume evidence, live-pid checkpoint) are external evidence audited in RESULTS files — the gate consumer folds both."* Each cycle row's CLEAN verdict above therefore rests on **both** axes (checker + RESULTS); the gate consumer folds both per the coverage note.

| Cycle # | Date | Version | Journal txn id | Verdict (§4.1 clauses 1–5) | Evidence link |
|---|---|---|---|---|---|
| (rehearsal) | 2026-08-23 | v0.10.7-p2.3-b65 | 2026-08-23T21:39:13Z | **SUPERSEDED** (rehearsal — script-driven, not ari-driven; was CLEAN-with-flag; superseded by the version change — the cycle-#1 ruling precedent: staleness reset at the version boundary) | `2026-08-23-p2-3-b65-promote-t8-recapture.md` |
| #1 | 2026-08-23 | v0.10.8-p2.3-b7cyc1 | 2026-08-23T22:06:58Z | **CLEAN** (c1–c7; ari-driven, in-journal `armed_by_instance` provenance) — B7 | `2026-08-23-p2-3-b7-dr5-ari-e2e.md` |
| #2 | 2026-08-23 | v0.10.8-p2.3-b7cyc1 | 2026-08-23T22:33:21Z | **CLEAN** (c1–c7) — B8a §4.4 | `2026-08-23-p2-3-b8a-cycles23-ledger3.md` |
| #3 | 2026-08-23 | v0.10.8-p2.3-b7cyc1 | 2026-08-23T22:42:47Z | **CLEAN** (c1–c7) — B8a §5.4 | `2026-08-23-p2-3-b8a-cycles23-ledger3.md` |

**Ledger status: COMPLETE — 3 consecutive CLEAN @ v0.10.8-p2.3-b7cyc1 (txns 22:06:58Z / 22:33:21Z / 22:42:47Z); consecutive clean = 3 (need 3, ADR-021 N=3).** Checker-derived (B8a §8 verbatim, journal md5 at capture `3817b176…`, 12 events); the checker (`ledger_check.py`) is the machine source of truth and this table the human copy — journal wins on disagreement.

**Gate rule (see §9 for the hard block) — verdict tokens are pack-authoritative (`ledger_check.py`; FL-12 closed, no prose drift):** promotion out of the demo rung requires this ledger showing **3 consecutive clean cycles with zero clause violations** (satisfied: 3 @ b7cyc1) **AND** F2 closed. Verdict tokens exactly as the checker emits them: **f2-closed + count≥3 ⇒ `ELIGIBLE`** · **f2-open ⇒ `BLOCKED`** (§9 hard-block, regardless of cycle count) · **f2-closed + count<3 ⇒ `NOT-READY`**. Current honest state: **ELIGIBLE-pending-F2** — the count axis is satisfied, the F2 axis is open (§9), so the operative verdict today is **BLOCKED (f2-open)**; both states proven on the completed real ledger (B8a §8, both `--f2-state` runs verbatim).

---

## 8. LIVE PROMOTION — USER-GATED DESIGN (D3 — NEVER EXECUTED BY THIS INITIATIVE)

Everything in this section is **designed, documented, rehearsed-on-demo — and executed ONLY by the user** (`promotion-ladder.md` §5 U1–U6). Agents never set the guard variable; automation stops at demo **permanently** (ADR-017: S4–S6 have no automation path). Commands below show **guard VARIABLE + flag NAMES only** — the live-promote guard is `ENSEMBLE_UPGRADE_LIVE=1`; the live-promote **additional factor** is the explicit `--f2-verified-closed` operator flag (MINOR-4b, §9; the user runs them with the live install's own resolved values and attestation timestamp/note). §9's hard block applies **before any of this is even eligible**.

### 8.1 Live staged-mode migration (first `stage.sh live` — converts the live dir from flat/legacy `.bak`s to staged mode) — U1

- **Preconditions:** §9 gate satisfied (3-clean-cycle ledger + F2 CLOSED) · user has taken their own backup of the live dir (its content is out of bounds to us, not to the user) · live daemon serving normally; journal on live absent (not yet initialized).
- **User-executed command (guard-bearing):** `ENSEMBLE_UPGRADE_LIVE=1 bash scripts/upgrade/stage.sh live --version <v>` (guard variable shown by name; the user supplies the values).
- **Expected journal events:** first pipeline op on live initializes `releases/state.json` (empty journal: counters 0, no quarantine) + the stage txn; `releases/<v>/` assembled with manifest (`rollback_safe` per D-FA4.5 derivation or the user's explicit author override — the override use is recorded in the journal).
- **Verification probes (user-run):** `ENSEMBLE_UPGRADE_LIVE=1 bash scripts/upgrade/status.sh live --verify` → staged release listed, integrity clean, `current` untouched (stage never flips).
- **Abort path:** stage is non-destructive to `current` — abort = leave the staged release un-promoted and restore any pre-staged flat-layout backups the user made; nothing has flipped. If the journal initializes but the migration is abandoned, halt-for-human posture: do not promote; the user decides rollback of the layout change from their backup.

### 8.2 Live promote — U1 (verification U2; rollback U3)

- **Preconditions:** 8.1 done · staged release integrity-verified (`status.sh live --verify` clean) · manifest `rollback_safe` checked by the user against the live DB's real migration state (ADR-020 interim rule: two enforcement layers, one rule; releases that drop columns are NEVER rollback targets — halt-for-human instead).
- **User-executed command (guard-bearing + SECOND factor — MINOR-4b):** `ENSEMBLE_UPGRADE_LIVE=1 VERSION=<v> bash scripts/upgrade/promote.sh live --f2-verified-closed` (the explicit flag is an **additional** factor on top of the guard; guard stays; `VERSION=<v>` must be an environment assignment placed BEFORE `bash` — as a positional word after the target token promote.sh rejects it as an unknown flag and exits 78). **Attestation on the open txn** (lib.sh `journal_mark_f2_verified`, additive fields): `f2_verified_closed:true` + `f2_verified_at` (ISO timestamp) + optional `f2_verified_note` (from `F2_VERIFIED_NOTE` env) — auditable at the enforcement point.
- **Expected journal events:** `in_flight{kind:promote}` → `flipped:true` → gates (`/livez` ≤60s, `/readyz` ≤120s, version verify, 300s soak) → **`commit`** (current/previous updated, retention) — or on gate failure: auto-**`rollback`** + quarantine + cooldown + counter (cap 12/24h; at cap → `halt` for human).
- **Verification probes (user-run; any agent involvement is read-only GETs only, explicitly approved per action — U2):** `GET /livez` (200, version == manifest `binary_version` — ADR-027), `GET /readyz` (200, `reasons: []`), `ENSEMBLE_UPGRADE_LIVE=1 bash scripts/upgrade/status.sh live`.
- **Abort path:** auto-rollback is built-in on gate failure. Manual: `ENSEMBLE_UPGRADE_LIVE=1 bash scripts/upgrade/rollback.sh live` (manifest `rollback_safe` gate; cap + cooldown apply). If the rollback target is itself bad/quarantined → **halt-for-human**; recovery = **ADR-028 flip-forward**: the user picks a known-good version and promotes it through the standard gate (never automatic).

### 8.3 Live restart — agent-armed via the provenance gate (agent-restart, 2026-10-19)

Live `system_restart` via tools is **PROVENANCE-GATED** (supersedes the P2.2 refusal-only ruling; user directive 2026-10-19: "restart don't need my nonce, only my upgrade is need"). The 3-factor nonce ceremony applies to `system_upgrade` ONLY and is UNTOUCHED.

**Agent path (primary).** An authorized turn (genuine-user message — direct or inherited through the delegation chain; the daemon mints and tracks the window, never the agent) calls `system_restart(target_env="live", reason="...", dry_run=true)` first — full verdict, zero mutation — then `dry_run=false`. Anti-flap rails (live-only): cooldown, min-uptime 600s, sliding 3-per-24h budget, reason required. Execution is DEFERRED end-of-turn: `RESTART SCHEDULED run_id=...` receipt → daemonized `restart.sh` (transient unit `ensemble-restart-<run_id>`) → SINGLE-TERM stop via `stop-ensemble.sh` → supervision-aware unit hand-back → `/livez` + `/readyz` gate (`ENSEMBLE_RESTART_GATE_REQUIRE_READY=1` default) → `restart_gate` detail event + `restart`/`halt` terminal → post-restart arm-notify wake to the arming instance (outcome, live version identity, applied overrides, provenance + authorization age).

**Manual fallback (systemd-consistent form — DERIVED scope, never a default `--user`; the nohup lineage below is RETIRED: the live unit is systemd-managed, a nohup launcher would create a second supervisor against it):**

- **Command shape:** `sudo systemctl restart ensemble-main.service` (system-level on the live host: unit at `/etc/systemd/system/ensemble-main.service`, cgroup `/system.slice/ensemble-main.service`, `sudo -n` NOPASSWD, polkit manage-units authorized). On a host classifying user-scope: `systemctl --user restart <unit>`. Derive, never assume.
- **Script re-run (arm-intact ONLY):** `ENSEMBLE_RESTART_LIVE=1 bash <abs-scripts>/upgrade/restart.sh live --run-id <r-…>` completes an ARMED restart op (refuses exit 78 when the op/lock are gone — post-failure the scoped systemctl restart above is the only executable recovery).
- **Expected:** unit stop → unit start → `/livez` + `/readyz` green; journal `restart_gate` + `restart` events when run through the executor path.
- **Abort path:** gate failure journals `halt` (wake-firing; markers cleared) — the launcher's burst budget owns a crash-looping daemon; the operator escape hatch is the scoped systemctl restart above.

**U-marker map (promotion-ladder.md §5):** U1 live promote/STAGE confirmations (journal `user_confirmed_by/at`) · U2 post-promote verification (read-only, per-action approved) · U3 live rollback (per-action) · U4 live reads by agents (**fenced** to the loopback-API-auth/F2 follow-up workstream — see `decisions.md` P2.3 Gate Rulings & Fences) · U5 tool-path live gate (3-factor nonce for upgrade; provenance + rails for restart) · U6 watchdog-watcher on live (user-approved install/enable).

### 8.4 Frozen-install executor-scripts provisioning — FL-23 design (a), implementation FENCED pre-live (user-ruled 2026-08-23)

**(i) Spec (design (a) — self-contained releases).** `stage.sh` bundles `scripts/upgrade/` into the release (`releases/<ver>/scripts/upgrade/`). Consequences: releases are **self-contained** (restart/upgrade executors travel with the payload they serve); the bundled scripts are **version-pinned to the binary they serve** (a release's executor scripts and its binary are one unit — no cross-version script/binary mixing); **rollback restores the matching scripts** (the previous release's own bundle is what rollback re-gates, so the recovery path never runs newer scripts against an older binary). Resolution order for the executor scripts dir: **explicit env override (`ENSEMBLE_UPGRADE_SCRIPTS_DIR`) → release-local bundle → repo (`scripts/upgrade/`, dev only)**. Dev keeps the repo path; demo/live resolve release-local; the env override remains the ops escape hatch (disclosed use only — see (iii)).

**(ii) PRE-LIVE CHECKLIST item (fenced workstream, user-ruled 2026-08-23 — the gate gets STRICTER pre-live, not looser):** before live eligibility may be asserted on the bundled mechanism, ALL of: (1) the bundling implementation lands (stage.sh change + resolution chain); (2) ONE script-driven promote validates the bundled-release path end-to-end on demo; (3) **3 fresh ari-driven cycles on the bundled release are required before live eligibility** — the qualifying cycles must run on the mechanism being certified. Rationale (staleness rule, §7): a mid-phase mechanism promote would reset the banked ledger — the N-gate must be satisfied by cycles exercising the FINAL mechanism, so the change must land inside the qualifying window, not between banked cycles and promotion.

**(iii) Provenance note for the banked cycles.** Cycles #1–#3 (§7) ran with the **disclosed `ENSEMBLE_UPGRADE_SCRIPTS_DIR` env-var provisioning**: a one-line `.env` append per cycle (value recorded in each RESULTS file), the var live during the armed call, `.env` restored **bit-exact** after each cycle's evidence capture (`cmp` + md5 proofs — B7 §2 / B8a §2). The mechanism is identical across all three banked cycles (consistent evidence within the ledger); design (a) supersedes the env-var path for future releases per the checklist above. `decisions.md` item 7 (Gate Rulings & Fences) records the ruling.

---

## 9. F2 HARD-BLOCK GATE — live promotion eligibility (must-read before §8 is even considered)

**Gate rule — live promotion eligibility requires BOTH:**

1. **Ledger:** 3 consecutive clean demo cycles with **zero** `test-strategy.md` §4.1 clause violations (§7 table, same release version, no staleness reset), **AND**
2. **F2 CLOSED:** the **unauthenticated loopback API user-origin forge lane** closed or the local API authenticated. The lane (critical note e5a83653, **HIGH**): `POST /jobs` accepts `body.source` **verbatim** (`daemon/routers/jobs_crud.py:275-278`); `POST /messages` stamps `source="api"` (`daemon/routers/messages.py:391`); the `USER_ORIGIN_SOURCES` whitelist cannot distinguish a genuine web-UI human from a localhost forger (`daemon/tools/upgrade_journal.py:1038-1092` whitelist, gate `daemon/tools/upgrade_tools.py:1910-1935`; `decisions.md` OBS residual §4.2(a) — single-host trust model, closes only with an auth boundary on the local API).

**F2-open ⇒ the gate is HARD-BLOCKED regardless of cycle count.** No number of clean cycles substitutes for the forge lane being closed — a forged user-origin on live would bypass the very gate the cycles exist to certify.

**Pipeline enforcement (MINOR-4b — live rung is now gated at the script too, not just by convention).** `promote.sh live` is the enforcement point. Without `--f2-verified-closed`, the script **refuses** with the distinct journal token **`f2-not-verified`** (best-effort refusal journaling + SSE alert) and **exit 78** — regardless of `ENSEMBLE_UPGRADE_LIVE=1` being set, the guard alone is no longer sufficient. With `--f2-verified-closed` passed, the attestation is stamped on the live txn at open time (`journal_mark_f2_verified`, lib.sh): `f2_verified_closed:true` + `f2_verified_at` (ISO timestamp) + optional `f2_verified_note` (from `F2_VERIFIED_NOTE` env) — **auditable at the enforcement point**, riding the txn into the journal record. The `ENSEMBLE_UPGRADE_LIVE=1` guard remains a separate, still-required factor; the flag is **additive, not a replacement**.

**And even with F2 closed:** the live rung remains **USER-EXECUTED** — automation stops at demo **permanently** (ADR-017 env-target model; `promotion-ladder.md` S4–S6 are USER rows; §8 above is a design, never an agent procedure).

---

## A. STAGE FRESHNESS GUARD — structural fail-closed (cn 0472b31f trap family; 2026-10-04)

The stage.sh staleness trap family has materialized TWICE: the 2026-09-02 `dist/ensemble-prod` reuse would have shipped a stale binary under a new label, and the 2026-10-02 `frontend/dist` reuse would have shipped 21 v0.16.9-era FE files under a v0.16.10 label. Both were caught by luck, not by the pipeline. **The fix is structural**: stage.sh refuses stale artifacts with a loud, actionable error — blind reuse of prebuilt artifacts is rejected by construction.

### A.1 The two layers — and L1's three modes

The guard has TWO independent fail-closed layers; the override (`--allow-stale-stage`, §A.5) unlocks BOTH in one go. They run BEFORE the build (L1) and AFTER the build (L2a) / AFTER the FE presence check (L2b) — never after the lock is acquired, so a refused stage leaves zero residue.

| Layer | Check | Refusal token | Catches |
|-------|-------|---------------|---------|
| L1 — tip-identity | `git rev-parse HEAD` must equal `refs/remotes/origin/latest` (or `refs/heads/latest`) | `non-tip-tree` | The v0.16.13 payload case: tag placed on a non-tip commit, fixes landing on the tip after the tag |
| L2a — binary provenance | `dist/ensemble-prod`'s `.build-provenance.json` must be well-formed and match `HEAD` + `git_dirty:false` + `artifact_sha256` | `provenance-missing`, `provenance-malformed`, `stale-provenance`, `dirty-build`, `provenance-hash-mismatch` | The 2026-09-02 case: stale `dist/ensemble-prod` reused blindly |
| L2b — FE provenance | `frontend/dist/frontend/browser/index.html`'s `.build-provenance.json` — same contract as L2a | Same tokens as L2a | The 2026-10-02 case: 21 v0.16.9-era FE files under a v0.16.10 label |

**L1 runs in exactly three modes** (all visible; never silent):

1. **ACTIVE** — a tip ref resolves AND `HEAD == tip`: the gate is engaged and passes the tree through to L2. No output.
2. **REFUSE** — a tip ref resolves AND `HEAD != tip`: exit 78 `non-tip-tree` (or override, journaled).
3. **WARN+SKIP** — NO tip ref resolves (no `refs/remotes/origin/latest`, no `refs/heads/latest` — e.g. a CI checkout or a fixture repo without integration refs): the check is skipped with a loud `tip-identity check SKIPPED (WARN+SKIP mode)` WARN on stderr, and **L2 remains the sole gate**. The skip is a WARN, never a silent pass: operators see it on every stage in this mode.

The L1 check runs FIRST. If the tree is not at the tip, no build runs (no PyInstaller time wasted on a wrong tree). L2 runs after the build (binary) and after the FE-presence check (FE); the build path itself writes the provenance sidecar (`scripts/upgrade/stage.sh` post-build, `scripts/upgrade/_build_frontend.sh` for FE).

Tip-ref resolution uses FULL refspecs only (`refs/remotes/origin/latest`, then `refs/heads/latest`) — the bare-DWIM `latest` form is deliberately never consulted because it can resolve a TAG named `latest` (`refs/tags/latest` wins git's DWIM order), which would pin the "tip" to a tag instead of the integration branch.

### A.2 Provenance sidecar — the artifact's identity card

A provenance sidecar is a sibling file: `<artifact>.build-provenance.json` (for the FE: `frontend/dist/frontend/browser/index.html.build-provenance.json` — sibling of the file the verifier hashes, NOT a bare `frontend/dist/.build-provenance.json`). The shape (one JSON object per sidecar):

```json
{
  "git_head": "<7-40 hex sha>",
  "git_head_short": "<abbrev>",
  "git_dirty": false,
  "build_at": "<ISO-8601 Z>",
  "build_tool": "pyinstaller:ensemble.spec | npm run build:frontend | <free-form>",
  "artifact_sha256": "<64-hex sha>",
  "artifact_path": "<repo-relative path>"
}
```

**Load-bearing field contract (fail-closed — no value skips a check):** a sidecar that EXISTS must carry all three load-bearing fields, syntactically valid:

- `git_head` — 7-40 hex characters.
- `git_dirty` — exactly `true`/`True`/`1` (dirty) or `false`/`False`/`0` (clean). Canonical form emitted by the writer is lowercase JSON `true`/`false`. ANY other value — missing, empty, or unrecognized (e.g. `"yes"`) — refuses **`provenance-malformed`**.
- `artifact_sha256` — exactly 64 hex characters.

A missing, empty, or unrecognized load-bearing field refuses **`provenance-malformed`** — it NEVER silently skips its check. (The first cut of this guard `[ -n "$field" ]`-guarded each comparison; a sidecar missing `git_head` silently skipped the head check. That fail-open is dead: the shape gate runs before any comparison.)

Informational fields gate no comparison, but corruption is still refused when present: `git_head_short`, when present and non-empty, must be 7-40 hex characters — garbage free text refuses **`provenance-malformed`** (fail-closed symmetry with `git_head`). Absent/empty `git_head_short` is tolerated (it is not load-bearing).

**Boundary (review round 2 M4):** the provenance sidecar proves the artifact matches its BUILD commit (HEAD + dirty + sha256 captured at build time). It cannot prove the source was unedited AFTER a clean build WITHOUT a rebuild — a `git add` on `frontend/` followed by no rebuild still produces a sidecar with `git_dirty: false` (the dirty probe runs at BUILD time, not at stage time) and the staged payload ships the previous build. The mandatory pre-stage rebuild (§A.3) is the real mitigation; the sidecar's `git_dirty` value is a point-in-time snapshot, not a continuous assertion.

Sidecar rules:
- Written by the build path AT BUILD TIME (post-build success; not before, not after stages). The write is ATOMIC (temp file in the same dir + `mv -f`) — a torn sidecar can only come from an out-of-discipline writer, and the empty-sidecar shape gate catches that class.
- The writer NORMALIZES the dirty flag to canonical JSON booleans and REFUSES to write an unrecognized value (defense in depth: the writer cannot emit an ambiguous sidecar).
- Verified at stage time against the current tree (HEAD shape → dirty → head → sha256, in that order).
- One sidecar per artifact — the sidecar path is deterministic from the artifact path.
- A sidecar is REMOVED with the artifact (`rm dist/ensemble-prod*` cleans both in one operator gesture).
- Keep sidecars OUT of git's visible tree: the real repo ignores `dist/` (root `.gitignore`) and `frontend/dist` (`frontend/.gitignore`), so sidecars never show as uncommitted changes. A repo where the sidecar path is NOT ignored would see its own sidecar as tree dirt (self-referential `dirty-build`).
- The build tool string is operator-greppable; the project's two real paths emit `pyinstaller:ensemble.spec` and `npm run build:frontend`. Test fixtures emit `stub:tests/test_release_journal.sh` etc.

### A.3 Mandatory pre-stage steps (the recipe)

For any non-sandbox stage (demo, live, or a real-payoff sandbox):

1. **Confirm the tree is at the tip.** `git rev-parse HEAD` must equal `git rev-parse refs/remotes/origin/latest` (or `refs/heads/latest` if the remote-tracking ref is missing). A non-tip tree MUST either merge into latest and re-tag, or pass `--allow-stale-stage` (which is journaled on the install dir) — and the override is permitted ONLY under the three measurements in §A.5 (empty closure diff over the shipped set; review+test wave green on a descendant of the tag via `git merge-base --is-ancestor <tag> <wave-sha>`; exactly one `stage_freshness_override` row with `reason=non-tip-tree`). If NO tip ref resolves, L1 runs in WARN+SKIP mode (§A.1) — acceptable only for CI/fixture trees, never for a release stage.
2. **Rebuild from the current tree.** `rm -rf dist/ frontend/dist/` then run the build (PyInstaller: `cd <repo> && uv run python -m PyInstaller ensemble.spec`; FE: `bash scripts/upgrade/_build_frontend.sh`). The build path writes the sidecar immediately after a successful build.
3. **Verify the sidecar exists and is well-formed.** For each artifact, `ls -l <artifact>.build-provenance.json` should show a recent mtime and `git_head` matching the current `HEAD`.
4. **Run stage.** `VERSION=<v> bash scripts/upgrade/stage.sh <target>`. If L1 fires, the tip is wrong; if L2 fires, the build is stale or malformed.

For sandbox stage (unit tests, drills), the fixture owns the sidecar — `tests/test_release_journal.sh` re-stamps the stub sidecars at the start of every `run_stage` / `DROP_STAGE` call so the test stays self-consistent.

### A.4 Refusal tokens — the operator's diagnosis table

Every refusal and every override lands a journal event on the install dir's `releases/state.json` with a distinct reason token: `refusal` events carry `(reason=<token>)` in the detail (and the same `(reason=<token>)` suffix prints on the WARN line, so stderr is greppable without a journal read); `stage_freshness_override` events carry `reason=<token> operator_accepted=true`. **Durability boundary:** when the install dir EXISTS, the journal is ensured to exist before the append (created on a virgin install dir if absent — the event is DURABLE, not best-effort-dropped), so a refusal on a never-staged install dir still records its token; when the install dir does NOT exist, no row is written (WARN on stderr only) — by design, a refusal never bootstraps an install path that stage itself has not created (a typo'd `INSTALL_DIR` must not materialize a `releases/state.json` at the wrong path). The token is greppable across the install dir's journal history; the operator's remedy follows the token.

| Token | Trigger | Operator remedy |
|-------|---------|-----------------|
| `provenance-missing` | The artifact has no `.build-provenance.json` sidecar | Rebuild from the current tree (`rm -rf dist/` then re-run stage — the build path writes the sidecar) — OR for `--skip-build` fixtures, the provided artifact must carry a sidecar (`_provenance_write` in `scripts/upgrade/lib.sh`); see `tests/test_release_journal.sh` for the stub-fixture pattern |
| `provenance-malformed` | The sidecar exists but is empty/torn, or a load-bearing field (`git_head`, `git_dirty`, `artifact_sha256`) is missing/empty/unrecognized (e.g. `git_dirty: "yes"`) | Rebuild from the current tree (the build path rewrites the sidecar atomically) — or, if the sidecar was hand-maintained, fix the named field to the §A.2 shape. An unrecognized value NEVER silently skips its check |
| `stale-provenance` | The artifact's sidecar records a different `git_head` than the current `HEAD` | Rebuild from the current tree (the existing binary is from an older commit; staging it would silently ship the older code) |
| `dirty-build` | The artifact's sidecar records a dirty build (`git_dirty` in {`true`,`True`,`1`}) | Commit the working-tree changes, rebuild, re-run stage — staging a dirty build is unsafe because an idempotent re-stage would re-build with different outputs |
| `provenance-hash-mismatch` | The artifact was modified after its build (the sidecar's `artifact_sha256` doesn't match the file's current sha256) | Rebuild from the current tree (the sidecar is now lying about an artifact that no longer matches it) |
| `non-tip-tree` | The staging tree is not at `refs/remotes/origin/latest` (or `refs/heads/latest`) | Merge your work into the integration branch and re-tag at the tip, then re-run stage — this catches the v0.16.13 payload case (tag on a non-tip commit, fixes landing on the tip later). If the local branch is ahead of `origin/latest`, `git fetch origin` first to refresh the stale remote-tracking ref, or `git push origin <branch>:latest` to publish the tip before re-checking. The override (`--allow-stale-stage`) is permitted ONLY when all three measurements in §A.5 hold: empty closure diff over the shipped set; review+test wave green on a descendant of the tag (`git merge-base --is-ancestor <tag> <wave-sha>` exits 0); exactly one `stage_freshness_override` row with `reason=non-tip-tree` in the install journal. Standing claim: "identical SOURCE CLOSURE" — NEVER "byte-identical" (PyInstaller embeds source mtimes). The override is never the normal path. |
| `disk-headroom` | The stage-entry headroom gate (2026-12-15 incident — the gate is a MECHANISM, not procedure) measured the filesystem that will hold `releases/<ver>` (deepest existing ancestor of `<install>/releases`, `uname -s`-dispatched: GNU `df -B1 --output`, Darwin/*BSD `df -kP`) and it holds LESS than the minimum avail — default 12 GiB (12884901888 B, mirroring `DISK_WATCHDOG_CAUTION_BYTES`) | Free at least the printed threshold on that fs and re-run — or set `ENSEMBLE_STAGE_ALLOW_LOW_DISK=1` explicitly to bypass (LOUD; the bypass is journaled: the `staged` row carries the additive `headroom_bypassed:true` alongside `root_avail_bytes` — `root_avail_bytes` is ABSENT on measurement-failure bypass rows, since nothing was measured). Tests/scratch stages set `ENSEMBLE_STAGE_MIN_AVAIL_BYTES=<bytes>` — unset/empty/non-numeric/`<1` values fall back to the default, never a zero-gate |

### A.5 The override flag — `--allow-stale-stage`

Argv-only (mirrors `--f2-verified-closed` from §9; consistent with the project's "additive operator flag" pattern). Unlocks BOTH L1 and L2 in one go (no per-layer override; the operator's intent is "stage what I have, audit me"). The override is journaled on the install dir as a `stage_freshness_override` event with the reason token + `operator_accepted=true` — auditable at the enforcement point.

```bash
# override example: a feature branch with an explicit v0.16.13 tag, the
# fixes are merged but not yet at HEAD, the operator accepts the risk
VERSION=v0.16.13 bash scripts/upgrade/stage.sh sandbox --allow-stale-stage --skip-build ./local-build
```

The override is **NEVER silent** — every accept shows up in the install dir's journal history. The override is **NEVER** a substitute for a real build — a CI pipeline that reuses a cached binary with `--allow-stale-stage` is not actually testing the staged code, and the journal event is the operator's receipt for that decision.

**Amended semantics (measurement, not category).** The categorical "never `--allow-stale-stage`" rule was generalised from ONE case (v0.33.17) where the drift DID carry code; its load-bearing reason is a content invariant — A RELEASE IS THE TIP — and that content is measured ABSENT in the v0.33.20 stage, which carried an identical SOURCE CLOSURE. The override is therefore PERMITTED iff ALL THREE of the following hold (each is a measurement, not a promise):

(a) **Empty closure diff over the shipped set.** The closure diff over the SHIPPED SET is EMPTY — the shipped set is `daemon/ agents/ frontend/ plugins/ scripts/ docs/guidelines/ config.yaml launcher.sh pyproject.toml .agents/shared/metrics/ .agents/shared/planning/tool-usage-metrics-p1/`. (Standing claim: "identical SOURCE CLOSURE" — NEVER "byte-identical"; PyInstaller embeds source mtimes, so two builds of identical content differ in sha256.)

(b) **Review + test wave green on a descendant of the tag.** The review+test wave is green on a DESCENDANT of the tag: `git merge-base --is-ancestor <tag> <wave-sha>` exits 0.

(c) **Exactly one journal row.** The install journal shows EXACTLY ONE `stage_freshness_override` row with `reason=non-tip-tree`.

If any of (a)/(b)/(c) fails, the override is NOT permitted and the stage must merge into latest and re-tag. The override remains **never the normal path** — the normal path is a tip tree with no override at all.

### A.6 Drill interaction (DR-4 leg (a))

DR-4's clean-promote leg runs `stage.sh demo` then `promote.sh demo` on the same release. The freshness guard requires:
- The drill's working tree IS at the integration tip (the drill branch was merged before the drill ran; this is the standard DR-4 §0 prerequisite).
- The drill's `dist/ensemble-prod` was rebuilt from the drill branch's tip (the standard `make pyinstaller` or `cd <repo> && uv run python -m PyInstaller ensemble.spec`).
- The drill's `frontend/dist` was rebuilt from the drill branch's tip (the standard `bash scripts/upgrade/_build_frontend.sh`).

If any of these is stale (e.g. a developer ran `make build` on `latest` then switched to a drill branch and ran the drill), L1 OR L2 will refuse. The drill's clean-promote leg is **expected** to pass through the guard without an override — the override is reserved for explicit v0.16.13-payload-class cases (a one-off, journaled, audited) AND only when the three measurements in §A.5 hold (empty closure diff over the shipped set; review+test wave green on a descendant of the tag; exactly one `stage_freshness_override` row with `reason=non-tip-tree`). It is never the normal path.

### A.7 Cross-references

- `scripts/upgrade/lib.sh` — `_provenance_path`, `_provenance_write` (atomic tmp+mv, canonical-boolean normalization), `_provenance_dirty_canon`, `_provenance_read`, `_git_dirty_porcelain` (canonical true/false), `_tip_sha` (full-refspec resolution), `_stage_freshness_journal_override` + `_freshness_refuse` (durable journal landing), `_verify_artifact_provenance` (shape gate + comparison checks), `_verify_tip_identity` (three modes) — all in the "Build provenance" block (lib.sh ~1587-1900).
- `scripts/upgrade/stage.sh` — the L1 check site (post-VERSION-discipline, pre-build, pre-lock), the post-build provenance write, the L2a/L2b verify sites, the argv parsing for `--allow-stale-stage`.
- `scripts/upgrade/_build_frontend.sh` — the FE build wrapper that writes the FE provenance sidecar (sibling of `frontend/dist/frontend/browser/index.html`).
- `tests/test_stage_freshness_guard.sh` — the freshness-guard test pack (10 scenario groups: syntax/argv, stale, fresh×both-L1-modes, FE-stale, missing, non-tip, override+override-journaling, REAL dirty round-trip + legacy vocabulary, malformed×6, tag-trap, virgin-journal durability).
- `tests/test_release_journal.sh` — the existing journal/integrity pack; its stub sidecars are stamped via the PRODUCTION writer (`_stamp_provenance_for_repo` → `_provenance_write`) so the fixture shape cannot drift from real sidecars.
- `scripts/upgrade/executor_family.sh` — the canonical executor-family list + the placement/stamp-coverage primitives (D3); `§A.8` — the family payload + the stamp-coverage release obligation.
- `tests/test_executor_family_payload.sh` — the D3 layout pin (hermetic: the payload fixture, the manifest/sha coverage, the no-plist property, the stamp-coverage positive/negative legs).

### A.8 The executor script family payload + the stamp-coverage release obligation (D3)

**What changed.** The staged release payload now ships the **executor script family** at payload-relative paths — `scripts/upgrade/*` (promote.sh, lib.sh, stage.sh, restart.sh, rollback.sh, status.sh, adopt-unit.sh, ledger_check.py, journal_read.py, journal_splice.py, _build_frontend.sh + the canonical list `executor_family.sh`) plus the two siblings `scripts/stop-ensemble.sh` and `scripts/install-dir-guard.sh`. Before this, NO packaging lane shipped those trees (the payload had no `scripts/`; `make install` shipped only `watchdog-watcher.sh`), so the promote stop step resolved **no** stop script — both legs missed (`lib.sh` `stop_via_stop_script`: the sibling one level up of the calling script's dir, then the `$(pwd)/scripts/…` fallback) ⇒ **rc=127** ⇒ the v0.29.16 promote halt. The canonical list + the placement primitives live in `scripts/upgrade/executor_family.sh` — ONE definition shared by the payload assembler (`stage.sh`) and the flat installers (`make install`, `scripts/deploy.sh`).

**The release obligation (operator/release step — NOT an agent step, and NOT part of this lane).** `PIPELINE_SCRIPTS_REV` (in `scripts/upgrade/lib.sh`) and `PIPELINE_SCRIPTS_FLOOR_COMMIT` (in `daemon/tools/upgrade_tools.py`) are the two halves of the D6-8 provenance pair — they must name the **same** commit, and that commit must **contain the whole shipped family**. The stamp is what the arm-time guard reads out of `<scripts_dir>/lib.sh`; on a non-git pinned scripts dir it IS the entire provenance (Q2/D6-11). So a stamp that predates a shipped family member misdescribes what ships.

**The first release that ships the family MUST re-pin both constants AFTER the family is merged:**

```bash
# 1. the family must be IN the tree you are about to name:
git log --oneline -1 -- scripts/upgrade/executor_family.sh scripts/stop-ensemble.sh scripts/install-dir-guard.sh
# 2. pick the merge commit that CONTAINS the whole family (it must be an
#    ANCESTOR of the tree you stage — the floor rule, T6.15):
FAMILY_COMMIT="$(git merge-base --is-ancestor <family-merge-sha> HEAD && git rev-parse <family-merge-sha>)"
# 3. re-pin BOTH constants to that commit (the two travel together — D6-8):
#    scripts/upgrade/lib.sh:            PIPELINE_SCRIPTS_REV=<FAMILY_COMMIT>
#    daemon/tools/upgrade_tools.py:      PIPELINE_SCRIPTS_FLOOR_COMMIT = "<FAMILY_COMMIT>"
# 4. re-stage; the coverage gate then passes:
VERSION=<v> bash scripts/upgrade/stage.sh <target>
```

**ANCESTOR SEMANTICS (F7/A4, review round 1).** The named commit does **not** have to be the literal last commit before the release — later commits may follow it (the actual D2a WS10 re-pin was followed by further `scripts/upgrade/` work, and that is legitimate). The obligation is RELATIONAL: (a) the named commit **contains the whole shipped family** (the coverage gate — the only trigger for a NEW re-pin); (b) the named commit is an **ancestor** of every tree the floor gate judges (`git merge-base --is-ancestor <floor> HEAD`); (c) `PIPELINE_SCRIPTS_REV` and `PIPELINE_SCRIPTS_FLOOR_COMMIT` are **byte-equal** (the W-2 parity gate). The arm-time guard records the executing lib.sh's sha256 as an AUDIT artefact only — it never gates on it ("a checkout carrying local edits still ARMS"). Nothing about a tree advancing past the named commit invalidates the stamp.

**Until that re-pin, `stage.sh` REFUSES (exit 78)** with:

```
REFUSING TO STAGE: PIPELINE_SCRIPTS_REV=<stamp> does not COVER the shipped executor family.
Not present at the stamped commit:
  scripts/install-dir-guard.sh
  ...
```

That refusal is **fail-closed by design** — the same class as the W-2 stamp/floor gates above it. It names every path that was absent at the stamped commit, so the remedy is mechanical. Do **NOT** "fix" it by hand-editing the stamp to a non-commit value: the arm-time guard parses it as a commit sha, the W-2 gate requires it to equal the floor, and the coverage gate requires the named commit to actually contain the shipped paths.

**Drill note.** Sandbox/fixture trees are exempt by construction: the fixture repo pins **both** constants to its own commit (which contains the whole family) — see `tests/test_release_journal.sh` (the fixture's `FIXTURE_STAMP`) and `tests/test_executor_family_payload.sh` (the synthetic-repo positive/negative legs of the coverage gate).

### A.9 D2a supervised-flip drill leg + operator reference (2026-11-11)

D2a makes the promote **launchd-aware** on the operator's Mac. For drills, the sandbox lane is unchanged (no real launchd) — but the LIVE lane's flip now follows a deterministic order and the aborts are fail-safe. Two operator facts the drill/runbook must carry:

- **The mode declaration cannot ride the executor env.** `ENSEMBLE_SUPERVISION` / `ENSEMBLE_LAUNCHD_LABEL` are NOT in the executor env allowlist (`daemon/tools/upgrade_journal.py` `EXECUTOR_ENV_ALLOWLIST`) and `daemon/manager.py` sets only `INSTALL_DIR`/`PORT` on the executor — so an agent-armed promote runs the classifier in **AUTO**, which probes the gui launchd domain and verifies exactly one job whose `launchctl print` dump CONTAINS the `<install>/launcher.sh` path (whole-dump SUBSTRING match, NOT an argv[1]-realpath parse — F9 semantics, lib.sh:_supervision_launchd_detect). Manual `make upgrade-promote` runs from a shell DO honor the env. (An `unsupervised` declaration value is D2b — do not expect it here.)
- **The forward order (pinned):** `bootout` (M1 barrier) → TERM-idempotent drain (NO second TERM; SIGKILL only if still alive) → `launcher_swap($VERSION)` → atomic flip → `launchctl bootstrap` (the JOB starts exactly once via `RunAtLoad`; the *command* may be re-issued by its 2× retry or answer "already loaded") → post-bootstrap verify (provenance: pid `<install>`-anchored → pid≠pre-stop) → health gate in the CODE order **livez → readyz → version → soak** (F6). Never a promote-started nohup launcher on the supervised path.
- **Fail-safe abort end states** (the PER-ARM table in `docs/deployment.md` §6.9 is canonical; F3 corrected the old blanket claim): classifier refusal (exit 78, pre-mutation — the daemon keeps running, supervisor LOADED+ARMED healthy); 8b manifest-halt ⇒ **DARK + DISARMED** (`supervisor-disarmed-*`, recovery command printed — **the disarm is BEST-EFFORT**: a failed bootout journals DISARM FAILED + prints the manual command, so verify and `launchctl bootout gui/$(id -u)/<job-label>` by hand when in doubt); verify failure ⇒ auto-rollback to `$OLD_CUR` (re-armed by the rollback's bootstrap; a failed re-gate halts-for-human per ADR-028 with **no disarm by design** — the rollback is degraded-but-serving); the 8b **rollback-stop-failure** arm (exit 1, `supervisor-disarmed-rollback-stop-failed`) attempts the arm-local disarm and, if that bootout also fails, leaves the supervisor **possibly LOADED+ARMED on the broken version** — the printed manual `launchctl bootout gui/$(id -u)/<job-label>` is the operator backstop. Recovery is operator-driven.
- **SIGKILL-in-window:** the launcher's comp3-owner-dead reclaim + the watchdog `flipped-orphan` alert cover a promote SIGKILLed mid-window; recovery command in `docs/deployment.md` §6.9.
- **plist `ExitTimeOut` N ≥ 90** (operator step; template carries no key today) + **`make plist-install` has no `.bak`** — snapshot the live plist before re-running it. Both in `docs/deployment.md` §6.9.


## B. THE DEGRADED ARM'S RESIDUAL COST — a ≤24h operator-burden window (read before an automated rollback)

**WHAT THIS IS.** The journal tear-proof lane added an **out-of-band close path**: when the journal is unreadable, the daemon closer resolves the rollback target from the **sidecar** (`releases/rollback.facts.json`) and **records** the request. **It does NOT execute the repoint** — that is the lane's accepted residual (plan §9.2), and the launcher-side executor is a later slice.

**THE COST YOU INHERIT (≤24h).** After a **failed stop/repoint**, the **degraded sidecar names `TO_VERSION`** while **`current` may still be the OLD release**. The next degraded resolve therefore compares the sidecar's target against the on-disk pointer, sees them disagree, and takes **`halt sidecar_foreign`** — a **named halt, not a wrong rollback**. The window is bounded by the sidecar's **24h age bound**; after that the sidecar is **discarded** and the state resolves from the journal/disk normally.

**WHAT TO DO (operator).**
1. **Read the halt before acting.** `halt sidecar_foreign` means *the sidecar describes a txn that is not the one in flight* — it is a **conflict**, not a corrupt target. **Never repoint by hand off this halt.**
2. **Check the two facts the halt asserts:** the sidecar's `target` (`releases/rollback.facts.json`) and the on-disk pointer (`releases/current`).
3. **If they disagree because a stop/repoint failed**, clear the failed step first and re-run the promote/rollback path so a real transaction rewrites the sidecar — **never hand-edit the sidecar** (it is the atomic record; an edit breaks its provenance).
4. **If the window expires (24h) with no action**, the sidecar is **discarded** and the next resolve reads the journal/disk — **that is the designed exit.**
5. **Report the halt with both facts.** A `sidecar_foreign` inside 24h of a failed stop/repoint is the **signature** of the degraded arm — it is the signal that the degraded arm was used.

**COST IN ONE LINE:** *the degraded arm never picks a wrong target; it can ask a human for up to 24h.*

---

*Runbook maintenance (R3.5): this file is versioned in-repo and references scripts by name + the commit at its header; every drill execution records a script-version checkpoint line in its evidence. When `scripts/upgrade/` changes, re-verify §2–§5 command shapes against the scripts' own usage headers before the next drill.*
