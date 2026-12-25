# Install-Dir Protection — host armor (Layers 1/3/4)

**Incident note (2026-10-12):** `/home/nea/agents-ensemble` was deleted twice
in one day (≈12:14 and ≈19:11 UTC) by agent-authored test code (instance
`e312eb09`, worktree `ensemble-src-wt-upg-overhaul`, `tests/test_journal_splice.sh`
§2 — no-op HOME sandbox + `rm -rf "$HOME/agents-ensemble"` cleanup). Immediate
root cause = TEST SCRIPT defect in the upgrade-speed overhaul lane, ALREADY
manually fixed by the user on 2026-10-12. These artifacts are the
DEFENSE-IN-DEPTH structural backstop against the damage class (future script
regressions, agent mistakes, human error) — NOT tied to the one fixed script.
Plan: `.agents/shared/protection-plan-install-dir-20261012.md`.

This directory is the **version-controlled source of truth** for the host
armor deployed 2026-10-12. Each file carries a header mapping it to its
deployed host path. Edit here, redeploy to the host, and keep both in sync.

## Deployment map

| Repo source (scripts/protection/) | Host path | Deploy command | Enable command |
|---|---|---|---|
| `ensemble-install-snapshot.sh` | `/usr/local/sbin/ensemble-install-snapshot.sh` | `sudo install -o root -g root -m 755 ensemble-install-snapshot.sh /usr/local/sbin/` | (timer below) |
| `ensemble-treecheck.sh` | `/usr/local/sbin/ensemble-treecheck.sh` | `sudo install -o root -g root -m 755 ensemble-treecheck.sh /usr/local/sbin/` | (timer below) |
| `ensemble-promote` (STAGED/INERT — Layer 1) | `/usr/local/bin/ensemble-promote` | `sudo install -o root -g root -m 755 ensemble-promote /usr/local/bin/` | none until Layer 1 arm window; optional sudoers entry per runbook step 8 (`visudo -cf` before leaving active) |
| `ensemble-install-snapshot.service` | `/etc/systemd/system/` | `sudo install -o root -g root -m 644 ensemble-install-snapshot.service /etc/systemd/system/` | via timer |
| `ensemble-install-snapshot.timer` | `/etc/systemd/system/` | `sudo install -o root -g root -m 644 ensemble-install-snapshot.timer /etc/systemd/system/` | `sudo systemctl daemon-reload && sudo systemctl enable --now ensemble-install-snapshot.timer` |
| `ensemble-treecheck.service` | `/etc/systemd/system/` | `sudo install -o root -g root -m 644 ensemble-treecheck.service /etc/systemd/system/` | via timer |
| `ensemble-treecheck.timer` | `/etc/systemd/system/` | `sudo install -o root -g root -m 644 ensemble-treecheck.timer /etc/systemd/system/` | `sudo systemctl daemon-reload && sudo systemctl enable --now ensemble-treecheck.timer` |
| `ensemble-layer1-unit-drop-in.candidate.conf` (INERT candidate) | `/home/nea/.ensemble-layer1-unit-drop-in.candidate.conf` (staging; NOT under `/etc` until the arm window) | `cp ensemble-layer1-unit-drop-in.candidate.conf /home/nea/.ensemble-layer1-unit-drop-in.candidate.conf` | **DO NOT install as a live drop-in** before the arm-window chown — see runbook |
| `ensemble-proc-census.py` (**D2 — AUTHORED 2026-12-08, NOT YET INSTALLED**) | `/usr/local/lib/ensemble/ensemble-proc-census.py` (root:root **0755**; a root-owned dir NOT on any PATH — the unit is the ONLY invocation path) | `sudo install -o root -g root -m 0755 ensemble-proc-census.py /usr/local/lib/ensemble/` | none — oneshot, NEVER boot-enabled; started only by the reclaim lane via the polkit rule below |
| `ensemble-proc-census.sha256` (D2 pin) | `/usr/local/lib/ensemble/ensemble-proc-census.sha256` (root:root **0644**) | `sudo install -o root -g root -m 0644 ensemble-proc-census.sha256 /usr/local/lib/ensemble/` | checked by the unit's `ExecStartPre=` — a **python3 + hashlib** verifier (NOT a platform hash CLI; an external hash CLI is a fallback/human cross-check only) BEFORE the script runs — a drifted script refuses to run, and an UNVERIFIABLE pin refuses too |
| `ensemble-proc-census-verify.py` (D2 **pin verifier**) | `/usr/local/lib/ensemble/ensemble-proc-census-verify.py` (root:root **0755**) | `sudo install -o root -g root -m 0755 ensemble-proc-census-verify.py /usr/local/lib/ensemble/` | runs as the unit's `ExecStartPre=`; root-owned and NOT pinned by the instrument pin it enforces (circularity) — its digest of record is pinned OUT-OF-BAND by a SECOND `ExecStartPre=` against a literal in the unit file, and recorded as **`62f868ebb5ef55e916d108f50b8a6de97d68a26d19d53af72d3344f56b4ec6ac`** (recompute with `sha256sum scripts/protection/ensemble-proc-census-verify.py`) |
| `ensemble-proc-census.service` (D2 unit) | `/etc/systemd/system/ensemble-proc-census.service` (root:root **0644**) | `sudo install -o root -g root -m 0644 ensemble-proc-census.service /etc/systemd/system/ && sudo systemctl daemon-reload` | **NO enable** (no `[Install]` section → `is-enabled` = static); `systemctl start` is the trigger |
| `ensemble-proc-census.env` (D2 config, non-secret) | `/etc/ensemble-proc-census.env` (root:root **0644**) | `sudo install -o root -g root -m 0644 ensemble-proc-census.env /etc/` | read via `EnvironmentFile=-` |
| `40-ensemble-proc-census.rules` (D2 trigger — polkit) | `/etc/polkit-1/rules.d/40-ensemble-proc-census.rules` (root:root **0644**) | `sudo install -o root -g root -m 0644 40-ensemble-proc-census.rules /etc/polkit-1/rules.d/` | grants `ensemble-admins` EXACTLY `start` on the one unit; sorts before `50-ensemble-units.rules` |

D2 handover runbook (every command, expected output, revert): `docs/runbooks/ensemble-proc-census-install.md`.
D2 integration design (trigger / receipt / fail-closed contract for the reclaim lane): `.agents/shared/planning/d2-reclaim-census-helper/integration-design.md`.

Snapshot data lives at `/home/nea/.install-snapshots` (root:root 700 —
contains `.env`; the snapshot script creates/permissions it itself).

**Repo-native exception:** `generate_prompt_artifact_baseline.py` (Phase A
T13, agent-prompt-immutability S9) is NOT a host-armor mirror — it has no
deployed host path. It generates/verifies the committed
`agents/.prompt-artifacts.sha256` baseline consumed by the
`scripts/upgrade/stage.sh` drift leg (read-only + journaled, never gating)
and the daemon boot WARN (`daemon/api.py` lifespan).

Full Layer 1 arm procedure (user-gated window): see
`docs/runbooks/install-dir-protection-layer1-arm.md` (repo-canonical copy;
host convenience copy at `/home/nea/.ensemble-layer1-arm-runbook.md`).

## Status as of 2026-10-12 (deployed by DevOps operator lane)

| Layer | Status | Verification evidence (one-liners) |
|---|---|---|
| 3 — snapshots | **ARMED** | first snapshot `snap-20261012T193901Z` full 166 MB at 19:39:01Z; 2nd snap +4.4 MB with **5357/5358 files hardlinked** (links=2, same inode across snaps; live tree isolated at links=1); timer enabled+active, next run 20:00 UTC; `nea` denied at snapshot root (secrets safe) |
| 4.2 — tree-loss alert | **ARMED** | drill on throwaway absent path fired journal **CRIT** (`journalctl -t ensemble-treecheck -p crit` shows `TREE LOSS DETECTED … Restore path: /home/nea/.install-snapshots`); real path passes clean exit 0; 60 s timer enabled+active, silent when healthy |
| 4.1 — auditd attribution | **BLOCKED (absent + no-install rule)** | see below |
| 1 — ownership separation | **PREP COMPLETE, arming user-gated** | user `ensemble` (uid 999, locked, nologin); wrapper staged inert; runbook delivered |

### auditd gap (Layer 4.1) — arm-once-approved

`auditd`/`auditctl`/`ausearch` are **not installed** on the host and the
standing host rule forbids unprompted package installs (evidence + options
only). Detection + recovery are covered by 4.2 + Layer 3; **per-event
attribution (uid/pid/exe on unlinks) is NOT available** until auditd lands.
Once the user approves `apt install auditd` (or `auditd audispd-plugins`):

```bash
sudo apt install auditd                      # USER-APPROVED INSTALL ONLY
sudo auditctl -w /home/nea/agents-ensemble -p wa -k ensemble-install
printf -- '-w /home/nea/agents-ensemble -p wa -k ensemble-install\n' \
    | sudo tee /etc/audit/rules.d/ensemble-install.rules
# drill: create + unlink a clearly-marked file inside the tree, then:
sudo ausearch -k ensemble-install -i         # expect uid/pid/exe for the unlink
```

### Deployed-mechanism notes

- Snapshot isolation is deliberate: snapshot inodes are never shared with the
  live tree, so in-place live writes cannot corrupt a snapshot and live-tree
  deletion cannot touch snapshot data.
- Tree-loss polling (60 s timer) is a **documented deviation** from the plan's
  `.path` unit: systemd `.path` cannot watch for ABSENCE (`PathExists=` fires
  on presence); a 60 s polling timer is the faithful mechanism. Detection
  latency ≤ ~65 s vs the incident-day mean time to notice of ~6 h.
- 30-min snapshot cadence follows the plan's prose (its `hourly.{0..N}` naming
  was a drafting artifact). Retention is 96 snaps ≈ 48 h on the DEPLOYED copy
  (unchanged since 2026-10-12); the repo copy (Step 1 scope change) defaults to
  RETAIN=7 — 3.5 h at this cadence — and the host changes ONLY when the
  operator runs `sudo install` (see "Step 1 scope change" below).

## Deployed-copy / drift record — ensemble-install-snapshot (measured 2026-12-25, read-only)

The deployed snapshot armor is a hand-placed snowflake: the script was copied to
`/usr/local/sbin/ensemble-install-snapshot.sh` and the two units to
`/etc/systemd/system/` on 2026-10-12 by the operator lane, and NOTHING deploys
them since — no release payload, no deploy script owns these paths. Repo copies
and deployed copies have DRIFTED; measured 2026-12-25.

### Pre-Step-1 measurement (2026-12-25, at repo base f9552a29c) — HISTORICAL

Everything in this subsection is a DATED measurement: TRUE at the pre-Step-1
base `f9552a29c` (2026-12-25) and NOT true of the current tip — Step 1 changed
the repo script's BEHAVIOUR (retention 96 → 7 + the release-payload exclude),
so the deployed↔repo delta is no longer banner-only. See "Current drift"
below. Kept as the historical measurement it was, not deleted:

```
$ diff /usr/local/sbin/ensemble-install-snapshot.sh scripts/protection/ensemble-install-snapshot.sh
1a2,7
> # ── REPO SOURCE OF TRUTH — mirror of deployed host artifact ─────────────
> # Host path: /usr/local/sbin/ensemble-install-snapshot.sh
> # Commission: install-dir protection layers 1+3+4 (incident 891820f3 followup,
> # 2026-10-12). Edit HERE, then redeploy to the host path above — see
> # scripts/protection/README.md for the deployment map + enable commands.
> # ────────────────────────────────────────────────────────────────────────
$ diff /etc/systemd/system/ensemble-install-snapshot.service scripts/protection/ensemble-install-snapshot.service
0a1,6
$ diff /etc/systemd/system/ensemble-install-snapshot.timer   scripts/protection/ensemble-install-snapshot.timer
0a1,6
```

sha256 (2026-12-25, PRE-STEP-1 base f9552a29c):

| Copy | sha256 |
|---|---|
| deployed `/usr/local/sbin/ensemble-install-snapshot.sh` | `f309acb7f57781dd99776f20edf07883aff86c52db54a4fdda075a0b1e3a934f` |
| repo `scripts/protection/ensemble-install-snapshot.sh` at base f9552a29c | `a534c65062cc8c6718eb2bf5afa829d868c10d61ccfb1968269f4b84e26ee679` |

At that base the ONLY difference in all three files was the repo's 6-line
"REPO SOURCE OF TRUTH" banner (diff hunks `1a2,7` / `0a1,6` / `0a1,6`);
behaviour was byte-identical otherwise. The banner is on ALL 14 protection
files (every file in this directory except `README.md` and the
`ensemble-proc-census.sha256` pin) and is ABSENT from every DEPLOYED copy (the
deployed treecheck `.sh`/`.service`/`.timer` copies also have 0 banner lines) →
the banner is a repo-side convention; host copies uniformly predate it. It was
NOT a behaviour difference AT THAT BASE.

**RULING 1 — do NOT strip the banner to reach byte-parity.** The banner is a
repo-wide convention on all 14 protection files; stripping it from the repo
copies would discard the convention to satisfy a host that nothing keeps in
sync, and hand-editing the host copies would defeat the one-way deploy.
Byte-parity is achievable exactly one way: the operator's `sudo install`
(repo → host, one-way) makes live == repo byte-for-byte. This record preserves
the drift instead of silently discarding either side.

### Current drift (post-Step-1) — the delta IS the behaviour change

The repo copy now carries the Step-1 scope change (default retention 96 → 7
and `--exclude '/releases/v0.32.*/'`). **The deployed copy still runs RETAIN=96
+ whole-tree traversal — the deployed↔repo delta IS the Step-1 behaviour
change, closed only by the operator's `sudo install`** (deployment map above).
Until that install runs, the host keeps making full-tree snapshots at 96-copy
retention; nothing about the host has changed by this commission.

sha256 — repo copy at this commit; recompute after any further edit to the
script (the deployed copy is unchanged from the pre-Step-1 row above;
re-verified read-only 2026-12-25):

| Copy | sha256 |
|---|---|
| deployed `/usr/local/sbin/ensemble-install-snapshot.sh` (pre-Step-1, unchanged) | `f309acb7f57781dd99776f20edf07883aff86c52db54a4fdda075a0b1e3a934f` |
| repo `scripts/protection/ensemble-install-snapshot.sh` at this commit | `6bcf75a59b8ed057392b48098c64eca0b8516c15f5475c489d2d61c865b1245c` |

### Operator runbook — deploy / verify / restore re-test / rollback

Copy-paste ready. `sudo install` is the ONLY sync mechanism (repo → host,
one-way); there is no host → repo path.

**deploy:**

```bash
cd <repo>/scripts/protection
sudo install -o root -g root -m 755 ensemble-install-snapshot.sh /usr/local/sbin/
sudo install -o root -g root -m 644 ensemble-install-snapshot.service /etc/systemd/system/
sudo install -o root -g root -m 644 ensemble-install-snapshot.timer   /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart ensemble-install-snapshot.timer
sudo systemctl enable --now ensemble-install-snapshot.timer
```

FIRST-RUN side effect the operator MUST know (Step 1 scope change): the prune
drops the 96 old snapshots to 7 (≈18 GB freed) and the newest snapshots no
longer contain the release payloads. That deletion is IRREVERSIBLE — rolling
back the code does NOT restore the ~89 deleted snapshots. DECIDE UP FRONT,
before running this deploy (see "rollback" below): set
`Environment=RETAIN=48` in the .service to keep the 24 h floor and avoid the
deep prune, or accept the prune.

**verify live == repo (expect EMPTY output after deploy):**

```bash
diff /usr/local/sbin/ensemble-install-snapshot.sh scripts/protection/ensemble-install-snapshot.sh
diff /etc/systemd/system/ensemble-install-snapshot.service scripts/protection/ensemble-install-snapshot.service
diff /etc/systemd/system/ensemble-install-snapshot.timer   scripts/protection/ensemble-install-snapshot.timer
```

**verify the effect (after a Step-1 deploy):**

```bash
journalctl -u ensemble-install-snapshot.service -n 20 --no-pager | grep -i consumed   # expect single-digit seconds, not 10min
# Snapshot scope — count files in the NEWEST snapshot dir (NOT the live tree):
NEWEST="$(sudo ls -1d /home/nea/.install-snapshots/snap-* | sort | tail -1)"
sudo find "$NEWEST" -type f | wc -l          # expect ~13,570 (Step-1 snapshot scope; see the reconciliation note below)
sudo du -sh /home/nea/.install-snapshots      # ~hundreds of MB, not 20 GB
```

- `/home/nea/.install-snapshots` is root:root 0700 (it contains `.env`), so
  these reads need `sudo`.
- `sort | tail -1` is deliberate: snapshot dir mtimes are rsync-preserved, so
  `ls -1t` picks the WRONG snapshot — the newest is the lexically-greatest
  `snap-<UTC-stamp>` name, which is what `sort | tail -1` selects.
- **The LIVE-tree count is NOT an expected post-deploy value.**
  `find /home/nea/agents-ensemble -type f | wc -l` = **202,264** — that is the
  PRE-DEPLOY BASELINE of the live tree, and this commission does not change
  the live tree (it stays 202,264 after deploy). Do not verify against it;
  verify against the SNAPSHOT count (~13,570).
- Alternative without listing a snapshot dir — re-run the scope dry-run and
  read "Number of regular files transferred":
  `rsync -aHAXn --stats --exclude '/releases/v0.32.*/' /home/nea/agents-ensemble/ <scratch>/`
  → expect ~13,570.

**restore re-test (SCRATCH DESTINATION ONLY, never the live tree):**

```bash
sudo rsync -aHAX /home/nea/.install-snapshots/<snap-dir>/ <scratch-dest>/
# NEVER target /home/nea/agents-ensemble with the re-test
```

**real restore path (when actually restoring) + the release payload re-staged
from its git tag (§7.4):**

```bash
sudo systemctl stop ensemble-main
sudo rsync -aHAX <snap-dir>/ /home/nea/agents-ensemble/
sudo chown -R nea:nea /home/nea/agents-ensemble
cd /home/nea/ensemble-src && scripts/upgrade/stage.sh live --version <v>   # re-stage the payload from its tag — positional `live` FIRST
sudo systemctl start ensemble-main
```

The positional `live` is REQUIRED and comes FIRST. With NO positional
environment `scripts/upgrade/stage.sh` resolves its target to **demo**
(`resolve_env demo` → `INSTALL_DIR=$(_resolve_install_root
agents-ensemble-demo)`, PORT 7979, `POSTGRES_DB=ensemble_demo`). The bare
`--version <v>` form (shown in earlier drafts of this runbook) therefore
staged the payload into the DEMO install — or exited 78 on the tag
precondition — and then `systemctl start ensemble-main` booted the live unit
against a MISSING payload. That wrong-env failure mode is silent and
easy to repeat; never run the re-stage without the positional env.

`stage.sh live --version <v>` is the FULL stage/build lane — NOT a "fetch
from tag". Preconditions stage.sh enforces itself:

- **Exact-tag HEAD:** `git describe --tags --exact-match HEAD` must equal the
  requested `<v>`; otherwise stage.sh refuses and exits **78** (ADR-009 D3:
  stage what was built — no auto pull, no network fetch). Check out the
  release tag first.
- **Disk-headroom gate:** stage.sh refuses when the filesystem holding the
  staged release has less than the minimum available (**12 GiB** default).
- **Freshness guard:** a stale tree is refused; the argv-only override is
  `--allow-stale-stage` (use deliberately, never routinely).

DANGLING `current` consequences: the snapshot keeps BOTH symlinks but NOT
their target, so after a restore both dangle until the payload is re-staged —
the top-level `/home/nea/agents-ensemble/current` (the OPERATIVE symlink the
launcher resolves the binary from) and `releases/current`. See the
"Consequences of Step 1" section below.

**rollback:**

```bash
cd <repo>/scripts/protection
# revert the repo script, then redeploy + restart the timer:
sudo install -o root -g root -m 755 ensemble-install-snapshot.sh /usr/local/sbin/
sudo systemctl restart ensemble-install-snapshot.timer
```

Rolling back the CODE restores the script and the timer — it does NOT restore
the pruned snapshots. The Step-1 first deploy drops the 96 old snapshots to
the new retention target (≈18 GB freed) and that deletion is **IRREVERSIBLE**:
after a rollback the 96-snapshot retention is in force again, but the ~89
deleted snapshots (≈18 GB) are GONE — a code rollback cannot bring them back.

DECIDE UP FRONT, before deploying (not after the first prune):

- Deploy with `Environment=RETAIN=48` in
  `/etc/systemd/system/ensemble-install-snapshot.service` to keep the plan's
  24 h floor (48 × 30 min) and avoid the deep prune, **or**
- accept the prune: 96 → 7 frees ≈18 GB, and the ~89 deleted snapshots are
  unrecoverable.

## Step 1 scope change — ensemble-install-snapshot (measured 2026-12-25)

The root unit `ensemble-install-snapshot.{service,timer}` runs
`rsync -aHAX --link-dest` over the WHOLE install tree every 30 min — stat-ing
~200k files (98% of them release-payload content that retention cannot prune)
to record ~10 MB of change, at 35.9% of a core, 24/7. Step 1 (this change)
excludes the release payloads (`--exclude '/releases/v0.32.*/'`) from BOTH
rsync call sites and drops the default retention 96 → 7.

Measured before/after (read-only `--stats` dry-runs against the live tree,
2026-12-25):

BEFORE — `rsync -aHAXn --stats /home/nea/agents-ensemble/ <scratch>/`:

| Metric | Value |
|---|---|
| Number of regular files transferred | 202,264 |
| Total file size | 6,295,358,270 B |
| wall | 9.98 s |
| max RSS | 21,096 KB |

AFTER — `rsync -aHAXn --stats --exclude '/releases/v0.32.*/' /home/nea/agents-ensemble/ <scratch>/`:

| Metric | Value |
|---|---|
| Number of regular files transferred | 13,570 |
| Total file size | 329,681,453 B |
| wall | 0.67 s |
| max RSS | 8,112 KB |

find cross-check (EXACT match to the rsync regular-file counts):
`find . -type f | wc -l` = **202,264** before;
`find . -path './releases/v0.32.*' -prune -o -type f -print | wc -l` =
**13,570** after. **188,694 files excluded** (35 dirs `releases/v0.32.*`),
**93.3% cut, ~15× faster traversal**.

### RULING 2 — retention caveat (implemented 96 → 7 exactly as commissioned; consequence stated)

Under Step 1 the timer is STILL EVERY 30 MIN, so the new default `RETAIN=7`
holds **3.5 h of history, NOT 7 days**, and it BREAKS the plan floor of
**24 h (= 48 snapshots)** named in the script's own header. The one-line
operator knob that keeps the 24 h floor under Step 1:

```
# in /etc/systemd/system/ensemble-install-snapshot.service
Environment=RETAIN=48
```

(the script already reads `RETAIN` from the env; this change does NOT add the
line — it documents the knob.)

### RULING 3 — residual traversal, deliberately NOT excluded (operator decision pending)

Two `releases/` subtrees fall OUTSIDE the `/releases/v0.32.*` glove and remain
in every snapshot. Broadening the exclude to cover them was RULED OUT for this
step; they are measured and reported instead:

| Residual path | Files | What it is | Operator decision |
|---|---|---|---|
| `releases/.staging.v0.32.53.2708416` | 5,527 | a leftover staging payload | deletable staging leftover; drop it from the tree or exclude it — operator's call |
| `releases/journal-history` | 4,720 | the upgrade journal's rotated history — same class as `releases/state.json`, which §10 forbids dropping | excluding it needs the SAME decision as excluding state.json — not taken here |

### Reconciling the delivered 13,570 with the §7.5 measured target (~3,300)

The commission's own measured target for the Step-1 snapshot scope was
**~3,300 files**; the delivered scope counts **13,570**. The gap is EXACTLY
the RULING-3 residual this change deliberately keeps — not a scope miss:

```
    13,570   delivered Step-1 snapshot scope
  −  5,527   releases/.staging.v0.32.53.2708416  (leftover staging payload)
  −  4,720   releases/journal-history            (rotated upgrade-journal history)
  =  3,323   ≈ the ~3,300 §7.5 target
```

So the delivered count MEETS the §7.5 target once the operator decides the
residual (delete or exclude the staging leftover and journal-history —
RULING 3 above, operator's call). Until then, **13,570 is the correct and
honest expectation for a Step-1 snapshot**; do NOT "fix" the number by
widening the exclude — broadening it past `/releases/v0.32.*/` was RULED OUT
for this step.

### Consequences of Step 1 the operator must know

- **TWO dangling `current` symlinks after a restore — the TOP-LEVEL one is the
  OPERATIVE one.** The snapshot keeps BOTH symlinks but NOT the payload they
  point at (the target `releases/v0.32.*` dir is excluded), so after a restore
  BOTH DANGLE until the payload is re-staged from its git tag
  (`scripts/upgrade/stage.sh live --version <v>` — positional env FIRST; see
  the runbook "real restore path" above):
  - `/home/nea/agents-ensemble/current -> releases/v0.32.147` — the
    **OPERATIVE** symlink: the launcher resolves the running binary from
    `$INSTALL_DIR/current/ensemble-prod` (`launcher.sh` `resolve_binary`), so
    the unit WILL NOT START from a restored tree until the payload is
    re-staged. Naming only `releases/current` here (as earlier drafts of this
    section did) understates the breakage.
  - `/home/nea/agents-ensemble/releases/current -> v0.32.147`.
- **The exclude is the ONLY exclusion — everything else is KEPT.** A Step-1
  snapshot/restore contains the WHOLE tree except `releases/v0.32.*`:
  `config.yaml` (+ `.bak-*`), `launcher.sh` (+ `.bak`), `held.txt`,
  `.launcher-state`, `.env` (+ `.env.bak-*` / `.env.pre-*`), `archives/`,
  `data/`, `docs/`, `scripts/`, `.agents/`, `releases/state.json`,
  `releases/current`, and the RULING-3 residuals below. The list is
  exhaustive for the KEPT side; the single exclusion is the release payload.
- **Retention history shrinks to 3.5 h** unless the operator sets
  `Environment=RETAIN=48` (RULING 2 above).
- **Restore no longer reconstructs the release payload** — re-stage it from
  its git tag (runbook "real restore path" above).

## D2 — privileged PROCESS census helper (AUTHORED 2026-12-08; NOT INSTALLED)

**Naming (portability seam map, job `df2866c2`):** unit `ensemble-proc-census.service`;
script `ensemble-proc-census.py` (Python 3 stdlib — the repo's instrument convention;
the sibling `scripts/protection/*.sh` artifacts are bash); pin
`ensemble-proc-census.sha256`; **pin verifier** `ensemble-proc-census-verify.py`
(python3 + hashlib); config `ensemble-proc-census.env`; trigger rule
`40-ensemble-proc-census.rules`; receipt store `/run/ensemble-proc-census/` (tmpfs,
`RuntimeDirectoryPreserve=yes` — survives unit stops, not reboots; **zero scratch on the
disk volume**).

**PLATFORM BOUNDARY (Linux/systemd only; the macOS leg is a DOCUMENTED seam owned by
the portability lane, NOT implemented here):** the source of the "held" signal sits
behind the named interface `CensusSource`, which lives INSIDE the pinned script so the
sha256 pin covers the whole script INCLUDING the seam
(`scripts/protection/ensemble-proc-census.py:352`; dispatch `select_census_source()` at
`:382`; Linux implementation `LinuxProcCensusSource` at `:924` — `source_fidelity =
"blocking"`; macOS seam `MacosCensusSource` at `:957` — REFUSING: on darwin it reports
`census_source=macos-unimplemented`, `source_fidelity="advisory"`,
`source_available=false`, `source_error="…"`, `complete=false`
and exits non-zero, never a silent empty holder list). `source_fidelity` is a CLOSED
VOCABULARY — EXACTLY `blocking` | `advisory`, no third value: an unavailable source
reports advisory + `source_available=false` + `source_error`, never an invented
fidelity (a small, closed value space is what makes the lane's
`source_fidelity == "blocking"` assertion a real fence). The systemd unit is ONE
IMPLEMENTATION of that interface, not the interface itself. Why the split: the
named-helper closure solves LINUX ONLY while macOS is a ruled SUPPORTED PRODUCTION
NEST — a `/proc`-hard-coded census would make a macOS nest's retire lane permanently
a no-op (a one-way ratchet). Fidelity asymmetry (it decides safety): the house macOS
idiom `lsof -a -p PID -d cwd` / `ps` (`scripts/stop-ensemble.sh:489,498`) sees a
process's CWD only — a file held open NOT as cwd is invisible — so a macOS oracle of
that shape CAN miss a holder; per the leader ruling the macOS oracle is
**ADVISORY-ONLY-AND-ESCALATE** and may NEVER be the blocking axis for retire-by-rule
(an advisory census ⇒ "occupancy NOT proven" ⇒ refuse to retire + escalate).

**Status:** authored in-repo only. Nothing under this heading exists on the
host yet; devops installs from the handover runbook. The class is authorized
(Emperor ruling 2026-12-05) and the narrow-form helper is APPROVED (Discord
2026-12-08); this grant is the missing leg.

**Why (measured):** the stage-tree retire gate's occupancy census is blind
under the daemon's uid — the Close Gate read 240 of 270 cwd links unreadable and
an independent census read 264 `/proc` dirs with 29 cwd resolvable (both ~89%
blind), while a later unprivileged smoke measured only 55–63 unreadable cwd
links: the figures count DIFFERENT things over different process mixes, so the
blind population is a **LIVE VARIABLE, not a constant** — the receipt names the
per-run unreadable/vanished counts and the helper refuses if anything remains
unreadable. The blind population is mostly ROOT-owned processes, exactly the ones
that could hold a path. Blind ⇒ the gate refuses every non-keep tree ⇒ the authorized class
(~40 GiB / 28 trees; 8,282,187,578 B APPARENT in the six-tree closable pool —
an UPPER BOUND inflated by shared inodes, never a promise) is never retired.
POK `stage-gate-03` names the cure: a privileged scan. **"No holder found" from
an incomplete read is not a finding — it is a blind spot wearing a verdict's
clothes.**

**What it is:** ONE root-owned, sha-pinned, observe-only stdlib script
(`ensemble-proc-census.py`) run by ONE oneshot unit
(`ensemble-proc-census.service`) with EXACTLY two ambient capabilities
(`CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH` — the read-by-read derivation is in
the unit header), no boot enablement, no shell, no arguments, `ProtectSystem=strict`,
and ONE writable path (its receipt store, `/run/ensemble-proc-census` — **tmpfs**,
root:ensemble-admins 0750; the census writes NOTHING to the disk volume, and the
journal keeps the same receipt on stdout). It performs the two census legs — (a) the `/proc`
cwd/exe/fd census the daemon cannot read, (b) the LIVE holder sampler across a
short window (two samples; a post-hoc sampler cannot reconstruct an exited
holder) — and emits ONE JSON receipt whose FIRST keys are the completeness
assertion `complete(rows=N)` and the boolean. Incomplete ⇒ `complete=false`
and a non-zero exit; it never falls back to "no holder found". It never
deletes or modifies anything; the retire decision stays with the retire gate.

**The receipt says WHICH check failed.** `refuse_reasons` is a list of OBJECTS
(`{"check": "<named check>", "detail": "<observed>"}`) drawn from a CLOSED
vocabulary the reclaim lane refuses with — a receipt that said "refused" without
the failing check's name would be a receipt the next operator has to re-derive.
Beside it, `occupancy_status` (`proven` | `unproven`) and `holders_known`
(`true` | `false`) keep **UNKNOWN ≠ NONE** visible at every level: an empty
holder list from an incomplete, advisory or stale census is UNKNOWN wearing the
shape of a clean reading.

**What a compromised daemon user can and cannot do** is stated in the unit
header and in the integration design. In one line: it can START the unit and
read redacted receipts; it cannot pass arguments, alter the script (root-owned
+ sha pin verified by python3/hashlib before the script runs), alter the unit,
write the receipt store, keep the unit running, or make it do anything but READ.
**AND THE POSTURE IS DISCLOSED, NOT ASSUMED:** on this host the daemon user
holds `(ALL) NOPASSWD: ALL` (verified twice read-only), so the polkit narrowing,
the capability bounding set and the pin check are defense-in-depth against a
**NON-sudo-compromised** daemon — not against a sudo-capable one, which bypasses
all three. Narrowing that sudo is a separate operator-level decision, outside
this package.

**Explicitly NOT in this directory's precedent:** the script is NOT placed in
`/usr/local/sbin` (on the default PATH — a typo away from an operator shell);
it lives in a dedicated root-owned dir that no PATH names, so the unit is the
only invocation path. The precedent `/home/nea/.local/bin/credential-ref-screen.sh`
is cited ONLY for its SHAPE (sha256 named in every receipt), never its
location — that path is user-writable, and a root unit executing a
user-writable script is a privilege-escalation path, not a guard.

**Linux/systemd only.** The macOS lane has no systemd unit; nothing here
applies to it.
