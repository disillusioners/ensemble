# Appendix — P8 Phase-B boot-sweep interception wrapper (user-bus transient-units proof)

**Status of the original:** the Phase-B wrapper `$S/tree/scratch_boot.py` (P8 scratch `p8_a8apMp`) was **removed by the Phase-B teardown** (`rm -rf $S/tree`). It is **unrecoverable** from the evidence root (`find … -name 'scratch_boot*'` → nothing; the marker string `SCRATCH-BOOT-SWEEP-NOOP` exists only in `boot_b.log`). What survives verbatim: the dry-run interception script `gate3.py` (2263 B, 2026-12-20T03:18), the Phase-B launch script `boot_b.sh` (1111 B), and the boot log `boot_b.log` (90069 B, marker at log line 237). Below: the verbatim survivors + a **clearly labelled reconstruction** (recovered by close-out task A2, worker `29c59281`, 2026-12-20).

## 1. `gate3.py` — VERBATIM (dry-run interception proof, Gate 3)

```python
import os, sys, inspect
# Load env from daemon.env without printing
envfile = os.environ.get("SCRATCH_DAEMON_ENV")
if envfile and os.path.exists(envfile):
    with open(envfile) as f:
        for line in f:
            line=line.strip()
            if line and not line.startswith("#") and "=" in line:
                k,v = line.split("=",1)
                os.environ.setdefault(k, v)

sys.path.insert(0, os.environ.get("SCRATCH_TREE", ""))
import daemon.services.ram_guard.platform.linux_cgroup as lc
_orig = lc.boot_sweep
def noop(*a, **k):
    print("GATE3-NOOP-CALLED", flush=True)
    return (0, [])
lc.boot_sweep = noop
print("orig id:", id(_orig))
print("noop id:", id(noop))

# patch any module-level name whose value is _orig
patched = []
for mname, m in list(sys.modules.items()):
    try:
        for n, v in list(vars(m).items()):
            if v is _orig and n != "__builtins__":
                setattr(m, n, noop)
                patched.append((mname, n))
    except Exception as e:
        pass
print("patched module-level aliases:", patched)

import daemon.api as api
# evaluate exact import expression
from daemon.services.ram_guard.platform.linux_cgroup import boot_sweep as x
print("intercepted:", x is noop)
print("api module has _ram_boot_sweep attr?", hasattr(api, "_ram_boot_sweep"))
print("--- source of api._boot_ram_guard (if exists) ---")
src = None
for name in dir(api):
    if "boot_ram_guard" in name or "ram_guard" in name.lower():
        print("candidate attr:", name)
# find the function containing boot_sweep import
import re
# search api source for the import line
import inspect as _ins
try:
    src_text = inspect.getsource(api)
except Exception as e:
    src_text = ""
print("has function-local import line:", "from daemon.services.ram_guard.platform.linux_cgroup import (\n                boot_sweep as _ram_boot_sweep," in src_text or "boot_sweep as _ram_boot_sweep" in src_text)
# locate the block
for i, line in enumerate(src_text.splitlines()):
    if "boot_sweep as _ram_boot_sweep" in line:
        print(f"IMPORT_LINE {i+1}: {line.strip()}")
        # print surrounding 8 lines
        for j in range(max(0,i-6), min(len(src_text.splitlines()), i+4)):
            print(f"  {j+1}: {src_text.splitlines()[j]}")
```

## 2. Phase-B launch exec line — `boot_b.sh` VERBATIM

```bash
bash -c 'set -a; . "$1"; set +a; cd "$2"; exec "$3" "$4"' _ /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/daemon_b.env /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/tree /home/nea/ensemble-src-wt-user-bus-transient-units/.venv/bin/python /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/tree/scratch_boot.py
```

(Env incl. secrets came from the 0600 `daemon_b.env` sourced inside the unit — never on argv/D-Bus. `daemon_b.env` had NO `ENSEMBLE_RAM_GUARD=0` ⇒ guard ON.)

## 3. `boot_b.log` — marker excerpt (lines 234-240, VERBATIM)

```text
03:19:12 - daemon.api - INFO - [StreamWatchdog] started: threshold=45s
03:19:12 - daemon.services.resource_monitor.facade - INFO - resource-monitor started: sample_s=30 flush_s=60 retention=(2880, 336, 180)
03:19:12 - daemon.api - INFO - [ResourceMonitor] started
SCRATCH-BOOT-SWEEP-NOOP
03:19:12 - daemon.api - INFO - [RamGuard] started (containment=service reason=capability=available per_exec_ceiling=4294967296 bytes source=mem-available fleet=5624532172 bytes poll_ms=1000 grace_ms=250 confirm_ms=250 fail_closed=false snapshot_published=true)
03:19:12 - daemon.api - INFO - ram-guard: admission gate on (mode=measured-anchored margin=268435456 cap=2147483648 unmeasured=2147483648)
03:19:12 - daemon.services.metrics_listener - INFO - [MetricsListener] started on 127.0.0.1:18080
```

Real entry lines in the same log: `03:18:56 - daemon.api - INFO - Starting Ensemble v0.32.103` … `INFO:     Started server process [607403]`. No `boot sweep: stopped/FAILED` line anywhere in the log.

## 4. `scratch_boot.py` — RECONSTRUCTION (NOT ORIGINAL)

```python
# RECONSTRUCTION (NOT ORIGINAL) — generated 2026-12-20 for close-out TASK A2.
# Basis files (read-only evidence):
#   /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/gate3.py
#   /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/boot_b.sh
#   /home/nea/ens-scratch/tester-userbus-20261220/p8_a8apMp/boot_b.log
# The original $S/tree/scratch_boot.py was removed with the Phase B teardown.
# This reconstruction mirrors gate3.py's ram_guard boot_sweep interception and
# then starts the real daemon entrypoint, as described in the P8 proof.

import os, sys, runpy

# Load env from daemon.env without printing
envfile = os.environ.get("SCRATCH_DAEMON_ENV")
if envfile and os.path.exists(envfile):
    with open(envfile) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k, v)

sys.path.insert(0, os.environ.get("SCRATCH_TREE", ""))
import daemon.services.ram_guard.platform.linux_cgroup as lc

_orig = lc.boot_sweep

def noop(*a, **k):
    print("SCRATCH-BOOT-SWEEP-NOOP", flush=True)
    return (0, [])

lc.boot_sweep = noop

# patch any module-level name whose value is _orig
patched = []
for mname, m in list(sys.modules.items()):
    try:
        for n, v in list(vars(m).items()):
            if v is _orig and n != "__builtins__":
                setattr(m, n, noop)
                patched.append((mname, n))
    except Exception:
        pass

# Real daemon entrypoint
runpy.run_module("daemon", run_name="__main__")
```

**Provenance:** the reconstruction reproduces gate3.py's interception (module attribute replacement + module-level-alias sweep) with the marker string actually observed in `boot_b.log`, and the `runpy.run_module('daemon', run_name='__main__')` real entry. It is consistent with every observable (marker line present exactly once, at the `_boot_ram_guard` call point, between `[ResourceMonitor] started` and `[RamGuard] started`; no sweep log line; live system-bus exec units untouched). Reconstructed copy also at `/home/nea/ens-scratch/tester-userbus-20261220/close_a2_24dYOR/scratch_boot.reconstructed.py`.
