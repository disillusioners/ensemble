#!/usr/bin/env python3
"""drop-satellite helper — for the fix lane's later legs (REPRO rig companion).

Drops the FAKE satellite ONLY, by one of three verified modes:

  --pidfile <json>   {"pid", "starttime", "note"} — SIGTERM, wait 5s, SIGKILL.
                     Triple-verified: /proc/<pid> exists, starttime matches the
                     recorded one, cmdline contains --expect (default
                     'satellite_exec' or 'fake_listener').
  --unit <name>      systemctl --user stop <name> — REFUSED unless <name> is
                     EXACTLY ensemble-satellite-views@dev-fenced-rig.service
                     (the fenced rig token; the live @live unit is never
                     nameable here).
  --cgroup <name>    SIGKILL every pid in the unit's cgroup leaf (each
                     triple-verified: cgroup leaf == unit, cmdline substring,
                     starttime recorded at scan time), then systemctl stop.

Fix-lane legs this primitive serves (documented in spec.md):
  (a) a DROPPED fake satellite must yield exactly N bounded retries then a
      LOUD terminal state (audit row + alarm) — not a silent exit;
  (b) a HEALTHY satellite is never re-ensured (Emperor ruling 2026-12-20 —
      the mid-run re-ensure monitor ships default ON): drop a healthy
      satellite, run the monitor once, observe zero ensure actions.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time

UNIT = "ensemble-satellite-views@dev-fenced-rig.service"
SATELLITE_SUBSTR = "satellite_exec"


def pid_alive(pid: int) -> bool:
    if not os.path.isdir(f"/proc/{pid}"):
        return False
    try:
        stat = open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    rparen = stat.rfind(")")
    rest = stat[rparen + 2:].split() if rparen >= 0 else []
    return bool(rest) and rest[0] != "Z"


def read_starttime(pid: int) -> int | None:
    try:
        stat = open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    rparen = stat.rfind(")")
    rest = stat[rparen + 2:].split() if rparen >= 0 else []
    if len(rest) <= 22 - 3:
        return None
    try:
        return int(rest[22 - 3])
    except ValueError:
        return None


def cgroup_leaf(pid: int) -> str | None:
    try:
        text = open(f"/proc/{pid}/cgroup", "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("0::"):
            return line[3:].strip()
    return None


def cmdline_of(pid: int) -> str:
    try:
        raw = open(f"/proc/{pid}/cmdline", "rb").read()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()


def systemctl_user(*args: str, timeout: float = 45.0) -> tuple[int, str, str]:
    uid = os.getuid()
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8",
           "XDG_RUNTIME_DIR": f"/run/user/{uid}",
           "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
           "HOME": os.environ.get("HOME", "/tmp")}
    proc = subprocess.run(["/usr/bin/systemctl", "--user", *args], env=env,
                          capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def kill_by_pidfile(path: str, expect: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    pid = int(data["pid"])
    expected_starttime = int(data["starttime"])
    result: dict = {"mode": "pidfile", "pid": pid, "expect": expect}
    st = read_starttime(pid)
    cmd = cmdline_of(pid)
    if st != expected_starttime:
        result["refused"] = f"starttime mismatch: {st} != {expected_starttime}"
        return result
    if expect not in cmd:
        result["refused"] = f"cmdline mismatch: {cmd[:120]!r}"
        return result
    try:
        os.kill(pid, signal.SIGTERM)
        result["signal"] = "SIGTERM"
        for _ in range(50):
            if not pid_alive(pid):
                break
            time.sleep(0.1)
        if pid_alive(pid):
            os.kill(pid, signal.SIGKILL)
            result["signal"] = "SIGKILL"
            for _ in range(50):
                if not pid_alive(pid):
                    break
                time.sleep(0.1)
    except OSError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    result["alive_after"] = pid_alive(pid)
    return result


def kill_by_unit(name: str) -> dict:
    if name != UNIT:
        return {"mode": "unit", "refused": f"only {UNIT} is droppable (got {name!r})"}
    rc, out, err = systemctl_user("stop", name, timeout=30)
    rc2, _o, err2 = systemctl_user("reset-failed", name, timeout=15)
    state = systemctl_user("show", name, "-p", "LoadState", "-p", "ActiveState")[1]
    return {"mode": "unit", "unit": name, "stop_rc": rc, "stop_err": err.strip()[:200],
            "reset_failed_rc": rc2, "reset_failed_err": err2.strip()[:150],
            "state_after": state.strip().splitlines()}


def kill_by_cgroup(name: str) -> dict:
    if name != UNIT:
        return {"mode": "cgroup", "refused": f"only {UNIT} is droppable (got {name!r})"}
    killed = []
    for entry in sorted(os.listdir("/proc")):
        if not entry.isdigit():
            continue
        pid = int(entry)
        leaf = cgroup_leaf(pid)
        if not leaf or not leaf.endswith("/" + name):
            continue
        cmd = cmdline_of(pid)
        st = read_starttime(pid)
        expect = SATELLITE_SUBSTR if SATELLITE_SUBSTR in cmd else "sleep 900"
        if expect not in cmd or st is None:
            killed.append({"pid": pid, "refused": f"cmdline {cmd[:80]!r} starttime {st}"})
            continue
        try:
            os.kill(pid, signal.SIGKILL)
            killed.append({"pid": pid, "sig": "SIGKILL", "cmd": cmd[:100]})
        except OSError as exc:
            killed.append({"pid": pid, "error": str(exc)})
    time.sleep(0.5)
    rc, out, err = systemctl_user("stop", name, timeout=30)
    state = systemctl_user("show", name, "-p", "LoadState", "-p", "ActiveState")[1]
    return {"mode": "cgroup", "unit": name, "killed": killed, "stop_rc": rc,
            "stop_err": err.strip()[:150], "state_after": state.strip().splitlines()}


def main() -> int:
    ap = argparse.ArgumentParser(prog="drop_satellite")
    ap.add_argument("--pidfile", help="JSON {pid, starttime} of a planted fake satellite")
    ap.add_argument("--unit", help="the scratch unit name (must be the fenced rig unit)")
    ap.add_argument("--cgroup", help="SIGKILL the unit's cgroup members then stop the unit")
    ap.add_argument("--expect", default=SATELLITE_SUBSTR,
                    help="cmdline substring the pid must match (pidfile mode)")
    args = ap.parse_args()
    if sum(bool(x) for x in (args.pidfile, args.unit, args.cgroup)) != 1:
        print(json.dumps({"error": "exactly one of --pidfile/--unit/--cgroup"}))
        return 2
    if args.pidfile:
        result = kill_by_pidfile(args.pidfile, args.expect)
    elif args.unit:
        result = kill_by_unit(args.unit)
    else:
        result = kill_by_cgroup(args.cgroup)
    print(json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
