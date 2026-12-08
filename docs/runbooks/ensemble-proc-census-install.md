# Handover — install the privileged PROCESS census helper (`ensemble-proc-census`)

**Audience:** devops (the ONLY role that installs this). **Platform:** Linux/systemd ONLY
(the VM / Linux host). **Scope:** install, verify, first run, revert — of ONE oneshot,
observe-only, root-owned instrument that the stage-tree retire gate will consume. This
runbook installs and STARTS a census; it removes NOTHING, retires NOTHING, and must not
run any retire/apply script (in particular never the forbidden v0.32.26 script). The
Android `system.img`, the AVD `qcow2` images and `/home/nea/reclaim-archive` are never
touched (the instrument drops them by deny-list before any stat).

**Naming (matches the portability seam map, job `df2866c2`):** the UNIT is
`ensemble-proc-census.service` (`/etc/systemd/system/ensemble-proc-census.service`); the
SCRIPT is `ensemble-proc-census.py`
(`/usr/local/lib/ensemble/ensemble-proc-census.py`); the PIN is
`ensemble-proc-census.sha256`; the CONFIG is `ensemble-proc-census.env`; the TRIGGER
rule is `40-ensemble-proc-census.rules`. One deviation from the front door's example
(`ensemble-proc-census.sh`): the instrument is **Python 3 stdlib**, so its extension is
`.py` — a `.sh` name on a Python file would misdescribe the interpreter and break the
`#!/usr/bin/python3` shebang convention. The house convention that governs is the
repo's instrument convention (`scripts/maintenance/*.py` stdlib instruments; the
sibling `scripts/protection/*.sh` are bash). The name is distinct from the unit name
everywhere and consistent across unit, script header, pin, design, deployment doc and
this runbook.

**PLATFORM BOUNDARY (explicit, and it binds this runbook):** the unit
`ensemble-proc-census.service` is **Linux/systemd-only** and is ONE **IMPLEMENTATION**
of the named interface `CensusSource` (the interface itself lives in the pinned script:
`scripts/protection/ensemble-proc-census.py:225`; the Linux implementation at `:745`;
the dispatch `select_census_source()` at `:253`). The **macOS leg is a documented seam
owned by the portability lane — NOT implemented here** (`MacosCensusSource`,
`scripts/protection/ensemble-proc-census.py:778`): on darwin the helper reports
`census_source=macos-unimplemented`, `source_fidelity=unimplemented`, `complete=false`
and exits non-zero — never a silent empty holder list. Nothing in this runbook may be
applied to a macOS host, and no macOS content of `docs/deployment.md` is changed by it.
The seam exists because the named-helper closure solves LINUX ONLY while macOS is a
ruled SUPPORTED PRODUCTION NEST: a `/proc`-hard-coded census would make a macOS nest's
retire lane permanently a no-op (its volume a one-way ratchet). The macOS oracle's
FIDELITY is weaker by construction (the house idiom `lsof -a -p PID -d cwd` / `ps`
(`scripts/stop-ensemble.sh:489,498`) sees a process's CWD only — a file held open NOT as
cwd is invisible, while the Linux `/proc` oracle sees every open fd pointing at the
path), so per the leader ruling the macOS oracle is **ADVISORY-ONLY-AND-ESCALATE**: it
may NEVER be the blocking axis for retire-by-rule; an advisory census means "occupancy
NOT proven" ⇒ refuse to retire + escalate to the operator.

**Source of truth (repo):** `scripts/protection/` → `ensemble-proc-census.py`,
`ensemble-proc-census.sha256`, `ensemble-proc-census.service`,
`ensemble-proc-census.env`, `40-ensemble-proc-census.rules`; deployment map
`scripts/protection/README.md`; design `.agents/shared/planning/d2-reclaim-census-helper/integration-design.md`;
deployment doc `docs/deployment.md` §14.

**Why:** under the daemon's uid the gate's occupancy census is blind (240/270 cwd links
unreadable; 264 `/proc` dirs with 29 cwd resolvable) — mostly root-owned processes — so the
authorized stage-tree class (~40 GiB / 28 trees; 8,282,187,578 B APPARENT in the
six-tree closable pool) is never retired. This unit is the privileged scan POK
`stage-gate-03` requires. It grants EXACTLY `CAP_SYS_PTRACE` + `CAP_DAC_READ_SEARCH`, is
sha-pinned, and refuses to produce evidence unless the census is COMPLETE.
**"No holder found" from an incomplete read is not a finding — it is a blind spot
wearing a verdict's clothes.** Absent helper · missing capability · sha drift ·
incomplete census ⇒ REFUSE TO RETIRE, never "no holder found".

**Can it be exercised as soon as it lands, and what would it free?** YES — the unit is
on-demand, oneshot and observe-only: the first run is ~4 s and frees NOTHING by itself
(the helper only reads). What it UNBLOCKS is the reclaim the retire gate currently
refuses. The disk's own clock: the volume (`8:1`, `/dev/sda1`, 246,918,062,080 B ≈
230 GiB) was at **6.1 GB free (~5.7 GiB) at 05:23Z** (CAUTION band, falling ~3–5 GiB/h
while the lanes work) and read **20,761,640,960 B free (19.34 GiB), true used/size
91.59 %** at 07:31Z (`df` prints `Use%=92%` — it rounds UP; the receipt carries the
TRUE ratio). The reclaim candidates are the stage-tree class (~40 GiB across 28 trees)
and the reclaim lane's own worktree pool (>100 × ~0.4 GiB ≈ 40+ GiB) — both figures
are **APPARENT = UPPER BOUNDS inflated by shared inodes** (house precedent: 826 MB of
the pnpm `node_modules` was shared with the store, so a 1.60 GB apparent figure freed
only 759 MB). **Only the volume-level free delta counts** — see the receipt's
`df.delta[].free_delta_bytes`.

**THE SCRIPT SHA256 OF RECORD (as authored, v1.0.0):**

```
e81688a5dacc3f75302335d12b4f191a427c9f4bf4ae8f8ae659b5ae5273b04e  /usr/local/lib/ensemble/ensemble-proc-census.py
```

Every receipt must name this value under `instrument.sha256`; the pin file must contain
this exact line; a drifted script must refuse to run. If the repo file's sha differs from
this line, STOP — the package is not the one this runbook was written for.

---

## 0. Preconditions (read-only, all must hold)

```bash
# 0.1 you are on the Linux host, as a user that can sudo (devops), NOT as the daemon
uname -s                                   # expect: Linux
systemctl --version | head -1              # expect: systemd 255 (any systemd ≥ 219 with AmbientCapabilities works; this was authored against 255)
id -un                                     # expect: your devops user (not nea)

# 0.2 the daemon user and the admin group exist (the receipt group + the polkit subject)
getent group ensemble-admins               # expect: ensemble-admins:x:<gid>:nea   (nea MUST be a member)
id -nG nea | tr ' ' '\n' | grep -x ensemble-admins   # expect: ensemble-admins

# 0.3 the daemon units are what the design assumes (read-only; recorded in docs/deployment.md §14.6)
systemctl show ensemble-main.service -p Restart -p OOMPolicy -p OOMScoreAdjust -p UnitFileState
# expect: Restart=on-failure / OOMPolicy=stop / OOMScoreAdjust=0 / UnitFileState=enabled
systemctl is-enabled ensemble-main.service  # expect: enabled

# 0.4 nothing of this package exists yet (all four must say "No such file")
ls -l /usr/local/lib/ensemble/ensemble-proc-census.py \
      /etc/systemd/system/ensemble-proc-census.service \
      /etc/ensemble-proc-census.env /var/lib/ensemble-proc-census 2>&1 | grep -c 'No such file'   # expect: 4

# 0.5 the repo checkout you install FROM is on the branch that carries the package
cd /home/nea/ensemble-src-wt-d2-reclaim-census-helper      # (after merge: /home/nea/ensemble-src)
git rev-parse --abbrev-ref HEAD              # expect: feature/d2-reclaim-census-helper (after merge: latest)
sha256sum scripts/protection/ensemble-proc-census.py
# expect: e81688a5dacc3f75302335d12b4f191a427c9f4bf4ae8f8ae659b5ae5273b04e  scripts/protection/ensemble-proc-census.py
```

If 0.2 fails: `groupadd --system ensemble-admins && usermod -aG ensemble-admins nea`
(root; the daemon must be restarted to pick up a new group — coordinate, do not
improvise). If 0.5 differs: STOP, report the observed sha.

> **Note on the host's existing sudo posture (read-only check, optional but recommended):**
> `sudo -l -U nea` — if the daemon user already holds broader NOPASSWD rules (the
> house's reclaim probes run with sudo), that is a PRE-EXISTING condition outside this
> package; the trigger below is still installed as a narrow grant, never as "the daemon
> has sudo anyway". Record what you see in the handback.

---

## 1. Install the script — root-owned, 0755, in a dir that is on NO PATH

```bash
cd /home/nea/ensemble-src-wt-d2-reclaim-census-helper
sudo install -d -o root -g root -m 0755 /usr/local/lib/ensemble
sudo install -o root -g root -m 0755 scripts/protection/ensemble-proc-census.py /usr/local/lib/ensemble/
```

Verify:

```bash
stat -c '%U:%G %a %n' /usr/local/lib/ensemble /usr/local/lib/ensemble/ensemble-proc-census.py
# expect:
#   root:root 755 /usr/local/lib/ensemble
#   root:root 755 /usr/local/lib/ensemble/ensemble-proc-census.py
sha256sum /usr/local/lib/ensemble/ensemble-proc-census.py
# expect: e81688a5dacc3f75302335d12b4f191a427c9f4bf4ae8f8ae659b5ae5273b04e  /usr/local/lib/ensemble/ensemble-proc-census.py
head -1 /usr/local/lib/ensemble/ensemble-proc-census.py     # expect: #!/usr/bin/python3
ls -l /usr/bin/python3                                         # expect: a python3 ≥ 3.10 (authored on 3.12.3)
```

Why not `/usr/local/sbin` (the sibling precedent): it is on the default PATH — a typo
away from an operator shell; `/usr/local/lib/ensemble/` is on no PATH, so the unit is
the ONLY invocation path. Why not under `/home/nea/...`: a root unit executing a
user-writable script is a privilege-escalation path, not a guard. The precedent
`credential-ref-screen.sh` is cited only for its SHAPE (sha256 named in every receipt).

## 2. Install the sha pin — root-owned, 0644, checked BEFORE the script runs

```bash
sudo install -o root -g root -m 0644 scripts/protection/ensemble-proc-census.sha256 /usr/local/lib/ensemble/
```

Verify (this is exactly what the unit's `ExecStartPre=` runs):

```bash
cat /usr/local/lib/ensemble/ensemble-proc-census.sha256
# expect: e81688a5dacc3f75302335d12b4f191a427c9f4bf4ae8f8ae659b5ae5273b04e  /usr/local/lib/ensemble/ensemble-proc-census.py
sudo sha256sum --check --strict /usr/local/lib/ensemble/ensemble-proc-census.sha256
# expect: /usr/local/lib/ensemble/ensemble-proc-census.py: OK        (exit 0)
stat -c '%U:%G %a %n' /usr/local/lib/ensemble/ensemble-proc-census.sha256
# expect: root:root 644 /usr/local/lib/ensemble/ensemble-proc-census.sha256
```

## 3. Install the config — root-owned, 0644, non-secret paths only

```bash
sudo install -o root -g root -m 0644 scripts/protection/ensemble-proc-census.env /etc/
```

Verify:

```bash
grep -v '^#' /etc/ensemble-proc-census.env | grep -v '^$'
# expect exactly three lines:
#   ENSEMBLE_PROC_CENSUS=/home/nea/.local/state/ensemble/proc-census.json
#   ENSEMBLE_PROC_CENSUS_CANDIDATES=/home/nea/.local/state/ensemble/proc-census-candidates.txt
#   ENSEMBLE_PROC_CENSUS_STATE_DIR=/var/lib/ensemble-proc-census
stat -c '%U:%G %a %n' /etc/ensemble-proc-census.env          # expect: root:root 644 /etc/ensemble-proc-census.env
```

Create the daemon-owned INPUT directory the two input paths live in (the reclaim lane
writes there; the unit only reads it — `CAP_DAC_READ_SEARCH` traverses the 0700 dir):

```bash
sudo install -d -o nea -g nea -m 0700 /home/nea/.local/state/ensemble
stat -c '%U:%G %a %n' /home/nea/.local/state/ensemble           # expect: nea:nea 700 /home/nea/.local/state/ensemble
```

(Adjust the two input paths in the env file ONLY if that directory is not where the lane
will write; they must agree with the lane's integration — see the design doc §4.)

## 4. Install the unit — root-owned, 0644, NOT enabled

```bash
sudo install -o root -g root -m 0644 scripts/protection/ensemble-proc-census.service /etc/systemd/system/
sudo systemctl daemon-reload
```

Verify:

```bash
stat -c '%U:%G %a %n' /etc/systemd/system/ensemble-proc-census.service   # expect: root:root 644 /etc/systemd/system/ensemble-proc-census.service
systemctl is-enabled ensemble-proc-census.service     # expect: static     (exit 0) — NOT boot-enableable, by design
systemctl is-active  ensemble-proc-census.service     # expect: inactive   (exit 3) — never started yet
systemctl show ensemble-proc-census.service -p Type -p Restart -p OOMPolicy -p OOMScoreAdjust -p User -p Group \
    -p AmbientCapabilities -p CapabilityBoundingSet -p ProtectSystem -p ProtectHome -p NoNewPrivileges -p PrivateTmp \
    -p SystemCallFilter -p TimeoutStartUSec -p RemainAfterExit -p FragmentPath
# expect (exact):
#   Type=oneshot
#   Restart=no
#   OOMPolicy=stop
#   OOMScoreAdjust=0
#   User=root
#   Group=ensemble-admins
#   AmbientCapabilities=cap_dac_read_search cap_sys_ptrace
#   CapabilityBoundingSet=cap_dac_read_search cap_sys_ptrace
#   ProtectSystem=strict
#   ProtectHome=read-only
#   NoNewPrivileges=yes
#   PrivateTmp=yes
#   SystemCallFilter=@default @basic-io @file-system @signal madvise mremap ioctl   (exactly these groups + 3 literals; display order may differ)
#   TimeoutStartUSec=2min
#   RemainAfterExit=no
#   FragmentPath=/etc/systemd/system/ensemble-proc-census.service
systemd-analyze verify ensemble-proc-census.service 2>&1 | grep -v 'ensemble-main.service'
# expect: NO output (at authoring time the only finding was the not-yet-installed executable)
```

**Do NOT run `systemctl enable`.** There is no `[Install]` section on purpose: the only
legitimate start is the reclaim lane's trigger. `systemctl enable` would refuse anyway.

## 5. Install the trigger — the narrow polkit rule (ONE unit, ONE verb)

```bash
sudo install -o root -g root -m 0644 scripts/protection/40-ensemble-proc-census.rules /etc/polkit-1/rules.d/
```

Verify (polkit reloads rules from `rules.d` automatically; a parse error lands in its journal):

```bash
sudo stat -c '%U:%G %a %n' /etc/polkit-1/rules.d/40-ensemble-proc-census.rules   # expect: root:root 644 /etc/polkit-1/rules.d/40-ensemble-proc-census.rules
sudo journalctl -u polkit --since '2 min ago' --no-pager | grep -i -E 'error|ensemble-reclaim' || echo "no polkit errors"
# expect: no polkit errors
```

Functional proof of BOTH sides of the narrowing — as the DAEMON user, never as root:

```bash
sudo -u nea systemctl restart ensemble-proc-census.service; echo "rc=$?"
# expect: REFUSED — "Interactive authentication required" / "Access denied", rc≠0. The unit must NOT start.
sudo -u nea systemctl stop ensemble-proc-census.service; echo "rc=$?"
# expect: REFUSED the same way (rc≠0). (If systemd answers "Unit not loaded" that is also a refusal — nothing happened.)
```

The positive side (`start`) is proven by the first run in §6.

> **Sudoers alternative** — ONLY for a host with no polkit rules engine; install ONE of the two, never both.
> As root, create `/etc/sudoers.d/ensemble-proc-census` (0440) with exactly one line:
> `nea ALL=(root) NOPASSWD: /usr/bin/systemctl start ensemble-proc-census.service`
> Validate with `visudo -cf /etc/sudoers.d/ensemble-proc-census` (expect: `parsed OK`),
> then skip §5. The lane then triggers with `sudo -n systemctl start ensemble-proc-census.service`.
> sudoers matches the argv list exactly — any other verb or extra argument is refused.

## 6. FIRST RUN — as the daemon user, through the unit ONLY

The receipt store is created by systemd (`StateDirectory=`) on first start — you do not
create it. Run:

```bash
sudo -u nea systemctl start ensemble-proc-census.service; echo "rc=$?"
```

**Expected on a fresh install (no inputs yet):** the unit RUNS the script (pin check
passes), the script finds no census and no candidate list, writes an INCOMPLETE receipt
and exits 3 — so `systemctl start` reports a failure:

```
Job for ensemble-proc-census.service failed because the control process exited with error code.
See "systemctl status ensemble-proc-census.service" and "journalctl -xeu ensemble-proc-census.service" for details.
rc=1
```

That is the fail-closed contract working, not an install error. Verify the receipt:

```bash
sudo ls -la /var/lib/ensemble-proc-census/
# expect: drwxr-x--- root ensemble-admins .  and  two files: latest.json + receipt-<utc>-<invocation8>.json  (-rw-r----- root ensemble-admins)
sudo journalctl -t ensemble-proc-census --no-pager -n 3 | head -3
# expect the ExecStartPre pin line first:  /usr/local/lib/ensemble/ensemble-proc-census.py: OK
sudo python3 - <<'EOF'
import json
r = json.load(open("/var/lib/ensemble-proc-census/latest.json"))
assert list(r)[0] == "assertion" and list(r)[1] == "complete", list(r)[:3]   # asserted BEFORE anything else
print("assertion :", r["assertion"])
print("complete  :", r["complete"])
print("reasons   :", r["refuse_reasons"])
print("source    :", r["census_source"], "| fidelity:", r["source_fidelity"], "| platform:", r["platform"], "| available:", r["source_available"])
print("unit/cgrp :", r["unit"], "|", r["identity"]["cgroup_unit"], "| under_unit:", r["identity"]["under_unit"])
print("caps      :", r["identity"]["capabilities"]["effective"], "missing:", r["identity"]["capabilities"]["missing"],
      "bounding:", r["identity"]["capabilities"]["bounding"])
print("nnp/secc  :", r["identity"]["no_new_privs"], r["identity"]["seccomp_modes"])
print("instrument:", r["instrument"]["sha256"])
print("proc      :", r["proc_census"]["assertion"], "rows", r["proc_census"]["rows"],
      "unreadable cwd/exe/cmdline/fd:", [len(r["proc_census"][k]) for k in ("unreadable_cwd","unreadable_exe","unreadable_cmdline","unreadable_fd")],
      "environ_denied", r["proc_census"]["environ_denied"], "vanished", r["proc_census"]["vanished_count"])
print("excluded  :", r["proc_census"]["excluded_self"]["pid"])
for d in r["df"]["delta"]:
    print("df delta  :", d["target"], "free_before", d["free_before_bytes"], "free_after", d["free_after_bytes"],
          "free_delta", d["free_delta_bytes"], "used_ratio", d["used_ratio_pct_exact_before"], "->", d["used_ratio_pct_exact_after"])
assert r["instrument"]["sha256"] == "e81688a5dacc3f75302335d12b4f191a427c9f4bf4ae8f8ae659b5ae5273b04e"
assert r["census_source"] == "linux-proc" and r["source_fidelity"] == "blocking"
assert r["identity"]["under_unit"] is True
assert r["identity"]["capabilities"]["missing"] == []
assert r["identity"]["capabilities"]["bounding"] == ["CAP_DAC_READ_SEARCH", "CAP_SYS_PTRACE"]
assert r["identity"]["no_new_privs"] == "1" and r["identity"]["seccomp_modes"] == "filter"
assert r["proc_census"]["complete"] is True, r["proc_census"]
assert r["complete"] is False and any(x.startswith("census:") for x in r["refuse_reasons"])
print("FIRST-RUN CHECKS: PASS (instrument complete; inputs absent ⇒ receipt incomplete by design)")
EOF
```

**Expected first-run values:** `assertion: incomplete(rows=N,reason=census:no-census-source)`;
`complete: False`; reasons include `census:no-census-source` and `candidates:no-candidate-list`;
`census_source: linux-proc`, `source_fidelity: blocking`, `platform: linux`;
`cgroup_unit: system.slice/ensemble-proc-census.service`, `under_unit: True`;
`caps: ['CAP_DAC_READ_SEARCH', 'CAP_SYS_PTRACE'] missing: []`; `nnp/secc: 1 filter`;
`instrument: e81688a5…3b04e`; **`proc: complete(rows=N)` with unreadable cwd/exe/cmdline/fd
all `0`** — THIS is the point of the unit: the population that is 240/270-blind under
`nea` is fully readable here. The `df delta` line shows the VOLUME-level free bytes
before/after and the TRUE used/size ratio (e.g. `used_ratio 91.59%` where `df` prints
`92%` — df rounds UP); the reclaim credit is `free_delta_bytes`, never a per-path `du`
sum (shared inodes double-count: house precedent — 826 MB of the pnpm `node_modules`
was shared with the store, so a 1.60 GB APPARENT figure freed only 759 MB; any
apparent-size number is an UPPER BOUND, never a promise).

**If `proc_census.complete` is `False` under root** (some pid still unreadable even
with `CAP_SYS_PTRACE`): STOP. Do NOT widen the capability set or add
`CAP_SYS_ADMIN`/`CAP_DAC_OVERRIDE`. Record `unreadable_cwd/exe/cmdline/fd` (the pids are
named), check `sudo journalctl -k --since '5 min ago' | grep -i -E 'apparmor|audit'` and
`sudo aa-status` for an LSM denial (confined services/containers), and report it — an
LSM-residual blind population is an Emperor-level finding, not something to patch here.

**If the unit failed before running the script** (`journalctl -t ensemble-proc-census`
shows `sha256sum: WARNING: 1 computed checksum did NOT match`): the installed bytes are
not the authored bytes — reinstall §1 from the verified repo file, re-verify §2, do not
"fix" the pin to match.

**If the journal shows a seccomp `EPERM` / `code=killed,signal=SYS`** (the
`SystemCallFilter` is too narrow for this host's CPython): `sudo journalctl -t
ensemble-proc-census -n 50` and `sudo journalctl -u ensemble-proc-census.service
-n 50`; record the syscall name, then add a drop-in
`/etc/systemd/system/ensemble-proc-census.service.d/10-syscall-filter.conf` with
`[Service]\nSystemCallFilter=@system-service` (the documented fallback), `daemon-reload`,
re-run §6 and report the syscall that needed it so the unit can be corrected at source.
Do not remove `CapabilityBoundingSet`, `NoNewPrivileges` or `ProtectSystem=`.

## 7. SECOND RUN (optional smoke) — a COMPLETE receipt with a live holder

Proves the whole path end to end: inputs present ⇒ `complete: true`, exit 0, and the
sampler SEES a live holder (your shell) while EXCLUDING the scanner itself. As `nea`:

```bash
sudo -u nea bash -c '
  set -e
  cd /home/nea/ensemble-src-wt-d2-reclaim-census-helper        # after merge: /home/nea/ensemble-src  — a tree to be judged
  printf "%s\n" "$PWD" > /home/nea/.local/state/ensemble/proc-census-candidates.txt
  printf "{\"wt.claim.selftest\": {\"path\": \"%s\", \"state\": \"active\", \"slug\": \"selftest\", \"owner\": \"devops\", \"task_id\": \"d2-smoke\"}}\n" "$PWD" \
      > /home/nea/.local/state/ensemble/proc-census.json
  systemctl start ensemble-proc-census.service; echo "rc=$?"
'
# expect: rc=0   (the unit succeeded: the receipt is COMPLETE)
sudo python3 - <<'EOF'
import json, os
r = json.load(open("/var/lib/ensemble-proc-census/latest.json"))
assert r["complete"] is True and r["assertion"].startswith("complete(rows="), r["assertion"]
assert r["census_source"] == "linux-proc" and r["source_fidelity"] == "blocking"
assert r["census"]["complete"] and r["census"]["rows"] == 1
assert len(r["candidates"]["paths"]) == 1
me = r["proc_census"]["excluded_self"]["pid"]
assert all(p["pid"] != me for p in r["processes"]), "scanner counted itself"
holders = [h for h in r["holders"] if h["kind"] == "cwd"]
print("assertion :", r["assertion"])
print("source    :", r["census_source"], "| fidelity:", r["source_fidelity"])
print("census    :", r["census"]["assertion"], r["census"]["sha256"][:16], r["census"]["generated_at"])
print("candidates:", r["candidates"]["paths"], "sha", r["candidates"]["sha256"][:16])
print("holders   :", [(h["pid"], h["uid"], h["kind"], h["samples"], h["exe"]) for h in r["holders"]])
print("df delta  :", [(d["target"], d["free_before_bytes"], d["free_after_bytes"], d["free_delta_bytes"], d["used_ratio_pct_exact_after"]) for d in r["df"]["delta"]])
print("excluded  :", me)
print("window    :", r["window"])
assert holders, "expected the calling shell (cwd inside the candidate) as a cwd holder"
print("SECOND-RUN CHECKS: PASS")
EOF
# clean the SELFTEST inputs so the lane's first real run writes its own:
sudo -u nea rm -f /home/nea/.local/state/ensemble/proc-census.json /home/nea/.local/state/ensemble/proc-census-candidates.txt
```

The holder you should see is the `sudo -u nea bash -c …` shell whose cwd is the
candidate tree — its `cmdline` in the receipt is REDACTED by construction, and the
scanner's own pid (`excluded_self`) must not appear in `processes` (POK stage-gate-04).

## 8. Verify the receipt is readable by the daemon user and nothing else

```bash
sudo -u nea python3 -c "import json; r=json.load(open('/var/lib/ensemble-proc-census/latest.json')); print('daemon user can read:', r['assertion'])"
# expect: daemon user can read: complete(rows=N)   (or the first-run incomplete line)
sudo -u nea touch /var/lib/ensemble-proc-census/x 2>&1 | head -1
# expect: touch: cannot touch '/var/lib/ensemble-proc-census/x': Permission denied   (the group has r-x, not w)
```

## 9. Hand back — what to report

1. The installed script's `sha256sum` (must equal the value of record above) and the
   `sha256sum --check --strict` line.
2. `systemctl show … ` block from §4 and the two `systemctl is-enabled/is-active` lines.
3. The first-run assertion + the four unreadable counts + `capabilities.effective` +
   `no_new_privs/seccomp` + `census_source`/`source_fidelity` + the `df delta` free-byte
   and true-ratio line from §6 (and the §7 lines if run).
4. The negative trigger proofs from §5 (restart/stop refused as `nea`).
5. Anything that deviated (LSM residual unreadable pids, a seccomp fallback, a polkit
   anomaly) — verbatim, with the journal lines.

## 10. REVERT — remove unit + script + pin + config + trigger + receipt dir; daemon-reload; NO state to undo

```bash
# as devops with sudo; order matters only for tidiness
sudo systemctl stop ensemble-proc-census.service 2>/dev/null || true          # a oneshot is normally already inactive
sudo rm -f /etc/systemd/system/ensemble-proc-census.service
sudo rm -f /etc/systemd/system/ensemble-proc-census.service.d/10-syscall-filter.conf 2>/dev/null; sudo rmdir /etc/systemd/system/ensemble-proc-census.service.d 2>/dev/null || true
sudo rm -f /usr/local/lib/ensemble/ensemble-proc-census.py \
           /usr/local/lib/ensemble/ensemble-proc-census.sha256
sudo rmdir /usr/local/lib/ensemble 2>/dev/null || true                              # only if it holds nothing else
sudo rm -f /etc/ensemble-proc-census.env
sudo rm -f /etc/polkit-1/rules.d/40-ensemble-proc-census.rules                  # the grant
# (sudoers host instead) sudo rm -f /etc/sudoers.d/ensemble-proc-census
sudo systemctl daemon-reload
sudo rm -rf /var/lib/ensemble-proc-census                                         # receipts — EVIDENCE: keep them if an audit may need them
sudo -u nea rm -f /home/nea/.local/state/ensemble/proc-census.json /home/nea/.local/state/ensemble/proc-census-candidates.txt  # lane inputs (the lane rewrites them anyway)
```

Verify the revert:

```bash
systemctl status ensemble-proc-census.service 2>&1 | head -1     # expect: Unit ensemble-proc-census.service could not be found.
ls /usr/local/lib/ensemble/ensemble-proc-census.py /etc/ensemble-proc-census.env /var/lib/ensemble-proc-census 2>&1 | grep -c 'No such file'   # expect: 3
```

There is **no state to undo**: the unit is oneshot, never enabled, wrote only receipts,
and touched no tree. After the revert the reclaim gate's census is blind again and
refuses every non-keep tree — the pre-D2 fail-closed behaviour.
