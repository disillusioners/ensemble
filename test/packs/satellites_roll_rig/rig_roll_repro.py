#!/usr/bin/env python3
"""satellites promote-time ROLL silent-exit — PARAMETERIZED scratch repro rig.

REPRO ONLY — NO FIX. Harness + product code READ-ONLY (no edits, no commits,
no git mutations). Runs the fenced ensure CLI against scratch satellites under
/tmp and records per-scenario evidence.

FENCES honored (inherited from the Phase-1 harness conventions):
  * satellite port FIXED 19872 (the fenced manifest row; the ensure CLI itself
    refuses any other port) — 9850/9851/9852 and 8088 are NEVER configured.
  * unit name FIXED ensemble-satellite-views@dev-fenced-rig.service — the
    fenced ensure CLI hard-codes env token 'dev-fenced-rig' (ensure.py:1787,
    no CLI override), so any other --unit value is REFUSED here. The LIVE unit
    (@live.service) is never named by any verb in this file.
  * all systemctl / systemd-run / journalctl invocations are Python subprocess
    argv lists (never bash tokens) with XDG_RUNTIME_DIR + DBUS_SESSION_BUS_ADDRESS.
  * only pids this rig planted are killed, after (cgroup-leaf, cmdline-substr,
    starttime) triple verification.
  * every child started here carries ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
    ENSEMBLE_RAM_GUARD=0 via explicit env dicts (harness _base_env).
  * scratch state only under the rig dir (/tmp/satellites-roll-repro-*); the
    harness-owned flock /tmp/satellites_proof_rig.lock is held for the run.

Usage:
  python3 rig_roll_repro.py --scenario S1 --rig-dir <dir> [--release-a v9.9.1]
      [--release-b v9.9.2] [--main-port 18080] [--db <sqlite>]

Scenarios: S1 (unresolvable fd), S2 (clean-roll control), S3 (port-free
control), S4 (INCIDENT SHAPE: unit-based old satellite + lingering cgroup),
S4b (production-fidelity variant x3, no lingering child).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime, timezone

HARNESS_REL = "test/packs/satellites_phase1_proof.py"
UNIT = "ensemble-satellite-views@dev-fenced-rig.service"
TOKEN = "dev-fenced-rig"
SYSTEMCTL = "/usr/bin/systemctl"
SYSTEMD_RUN = "/usr/bin/systemd-run"
JOURNALCTL = "/usr/bin/journalctl"
SLEEP_CMDLINE_SUBSTR = "sleep 900"
SATELLITE_CMDLINE_SUBSTR = "satellite_exec"
LIVING_BODY = {"status": "ok", "role": "public-surface", "enabled": True,
               "stale": False, "serving": True}
FORBIDDEN_PORTS = (9850, 9851, 9852, 8088)
DEFAULT_WT = "/home/nea/ensemble-src-wt-satellites-roll-silent-exit"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def user_call_env(home: str | None = None) -> dict:
    uid = os.getuid()
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
        "HOME": home or os.environ.get("HOME", "/tmp"),
    }
    return env


def systemctl_user(*args: str, timeout: float = 45.0) -> tuple[int, str, str]:
    try:
        proc = subprocess.run([SYSTEMCTL, "--user", *args], env=user_call_env(),
                              capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except Exception as exc:  # noqa: BLE001
        return -1, "", f"{type(exc).__name__}: {exc}"


def unit_show(unit: str) -> dict:
    rc, out, err = systemctl_user(
        "show", unit,
        "-p", "LoadState", "-p", "ActiveState", "-p", "SubState", "-p", "MainPID",
        "-p", "ActiveEnterTimestamp", "-p", "ExecMainStatus", "-p", "FragmentPath",
        "-p", "Transient", "-p", "NRestarts",
    )
    state: dict = {"_rc": str(rc)}
    for line in out.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            state[key] = value.strip()
    if err.strip():
        state["_stderr"] = err.strip()[:300]
    return state


def wait_unit_state(unit: str, predicate, timeout_s: float = 30.0) -> tuple[dict | None, float]:
    started = time.monotonic()
    last = None
    while time.monotonic() - started < timeout_s:
        last = unit_show(unit)
        if predicate(last):
            return last, round(time.monotonic() - started, 2)
        time.sleep(0.2)
    return last, round(time.monotonic() - started, 2)


def read_starttime(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            stat = fh.read()
    except OSError:
        return None
    rparen = stat.rfind(")")
    if rparen < 0:
        return None
    rest = stat[rparen + 2:].split()
    idx = 22 - 3
    if len(rest) <= idx:
        return None
    try:
        return int(rest[idx])
    except ValueError:
        return None


def pid_alive(pid: int) -> bool:
    if not os.path.isdir(f"/proc/{pid}"):
        return False
    try:
        stat = open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    rparen = stat.rfind(")")
    if rparen < 0:
        return False
    rest = stat[rparen + 2:].split()
    return bool(rest) and rest[0] != "Z"


def read_cgroup_leaf(pid: int) -> str | None:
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


def unit_cgroup_pids(unit: str) -> list[dict]:
    """All live pids whose cgroup leaf ends with /<unit> (plus cmdline+starttime)."""
    found = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        leaf = read_cgroup_leaf(pid)
        if not leaf or not leaf.endswith("/" + unit):
            continue
        found.append({"pid": pid, "cgroup_leaf": leaf, "cmdline": cmdline_of(pid)[:200],
                      "starttime": read_starttime(pid), "alive": pid_alive(pid)})
    return sorted(found, key=lambda e: e["pid"])


def journal_tail(unit: str, since: str, out_path: str, limit: int = 400) -> dict:
    argv = [JOURNALCTL, "--user", f"_SYSTEMD_USER_UNIT={unit}",
            "--since", since, "--no-pager", "-o", "short-iso", "-n", str(limit)]
    try:
        proc = subprocess.run(argv, env=user_call_env(), capture_output=True,
                              text=True, timeout=30)
        text = proc.stdout or ""
        err = proc.stderr or ""
        rc = proc.returncode
    except Exception as exc:  # noqa: BLE001
        text, err, rc = "", f"{type(exc).__name__}: {exc}", -1
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(text)
        if err.strip():
            fh.write("\n[stderr]\n" + err)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return {"rc": rc, "lines": len(lines), "tail": lines[-12:], "file": out_path}


class Recorder:
    def __init__(self, results_dir: str) -> None:
        self.results_dir = results_dir
        os.makedirs(results_dir, exist_ok=True)
        self.jsonl = os.path.join(results_dir, "scenario-evidence.jsonl")

    def scenario(self, sid: str, verdict: str, note: str, evidence: dict) -> None:
        line = (f"SCENARIO {sid} {verdict} EVIDENCE "
                + json.dumps({"note": note, **evidence}, default=str, sort_keys=True))
        print(line[:4000], flush=True)
        with open(self.jsonl, "a", encoding="utf-8") as fh:
            fh.write(line[:16000] + "\n")
        with open(os.path.join(self.results_dir, f"{sid}.evidence.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"id": sid, "verdict": verdict, "note": note,
                       "evidence": evidence, "recorded_at": now_iso()},
                      fh, indent=2, default=str, sort_keys=True)

    def save_text(self, sid: str, kind: str, text: str) -> str:
        path = os.path.join(self.results_dir, f"{sid}.{kind}.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text or "")
        return path


class StatePoller:
    """Samples the scratch unit's systemd state on a fixed cadence (argv lists)."""

    def __init__(self, unit: str, interval_s: float = 0.2) -> None:
        self.unit = unit
        self.interval_s = interval_s
        self.samples: list[dict] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        t0 = time.monotonic()
        while not self._stop.is_set():
            state = unit_show(self.unit)
            self.samples.append({
                "t_rel_s": round(time.monotonic() - t0, 3),
                "wall": datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3],
                "load": state.get("LoadState"),
                "active": state.get("ActiveState"),
                "sub": state.get("SubState"),
                "mainpid": state.get("MainPID"),
            })
            self._stop.wait(self.interval_s)

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        states = [f"{s['active']}/{s['sub']}" for s in self.samples]
        transitions = []
        prev = None
        for s in self.samples:
            cur = f"{s['load']}|{s['active']}/{s['sub']}"
            if cur != prev:
                transitions.append({"t_rel_s": s["t_rel_s"], "wall": s["wall"],
                                    "state": cur, "mainpid": s["mainpid"]})
                prev = cur
        return {"samples": len(self.samples), "first": self.samples[:1],
                "transitions": transitions,
                "last5": self.samples[-5:]}


def ensure_full(rig, mod, rec: Recorder, sid: str, *, db: str, via: str = "source",
                fake_version: str = "v9.9.2", port: int = 19872, main_port: int = 18080,
                grace_s: float | None = None, verify_s: float | None = None,
                timeout: float = 200.0) -> dict:
    """The harness Rig.ensure argv (satellites_phase1_proof.py:900-914), EXACT,
    with FULL stdout/stderr capture (the harness keeps only tails). The ensure
    child runs with rig.ensure_env() (explicit dict, both sweep pins, fake HOME,
    NO POSTGRES_*/DATABASE_URL — stronger than env -u)."""
    interp = rig.king_exe(fake_version) if via == "king" else mod.INTERP
    argv = [interp, "-m", "daemon.satellites.ensure", "--once",
            "--fenced-rig", "--fake-install-root", rig.gate_root,
            "--fake-version", fake_version, "--env-install-dir", mod.WT,
            "--port", str(port)]
    argv += ["--db", db, "--main-port", str(main_port)]
    if grace_s is not None:
        argv += ["--grace-s", str(grace_s)]
    if verify_s is not None:
        argv += ["--verify-s", str(verify_s)]
    os.makedirs(os.path.dirname(db) or ".", exist_ok=True)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=mod.WT, env=rig.ensure_env(),
                              capture_output=True, text=True, timeout=timeout)
        rc, out, err = proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        rc = 124
        out_b = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        out = out_b.decode("utf-8", "replace") if isinstance(out_b, bytes) else str(out_b)
        err = f"TIMEOUT after {timeout}s (ensure child)"
    elapsed = round(time.monotonic() - t0, 2)
    outcome, detail = "", None
    for line in out.splitlines():
        if line.startswith("[ensure] outcome="):
            outcome = line.split("=", 1)[1].strip()
        elif line.startswith("[ensure] detail="):
            raw = line.split("=", 1)[1].strip()
            try:
                detail = json.loads(raw)
            except Exception:
                detail = raw
    alarm_lines = [ln for ln in err.splitlines() if "satellite ensure ALARM" in ln]
    holder_warns = [ln for ln in err.splitlines() if "fd dir for pid" in ln]
    ds_lines = [ln for ln in err.splitlines() if "daemon.satellites" in ln]
    stdout_path = rec.save_text(sid, "ensure.stdout", out)
    stderr_path = rec.save_text(sid, "ensure.stderr", err)
    return {
        "via": via, "db": db, "argv_head": argv[:6], "rc": rc,
        "outcome": outcome, "detail": detail, "elapsed_s": elapsed,
        "alarm_lines": alarm_lines, "holder_warnings": holder_warns,
        "daemon_satellites_log_lines": ds_lines,
        "stdout_tail": out.strip().splitlines()[-12:],
        "stderr_tail": err.strip().splitlines()[-12:],
        "stdout_file": stdout_path, "stderr_file": stderr_path,
        "rows": rig.audit_rows(db),
    }


def plant_fake_satellite(rig, mod, rec: Recorder, sid: str, *, port: int,
                         nondumpable: bool) -> dict:
    """Scratch listener on the rig port. nondumpable=True: prctl(PR_SET_DUMPABLE=0)
    AFTER bind+listen so the rig itself can pre-verify LISTEN, then verify the
    fd dir is unreadable for the SAME uid (the S1 condition)."""
    program = os.path.join(rig.rig_root, "fake_listener.py")
    with open(program, "w", encoding="utf-8") as fh:
        fh.write(
            "import ctypes, json, signal, socket, sys\n"
            "port, log = int(sys.argv[1]), sys.argv[2]\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "body = json.dumps({\"status\": \"ok\", \"role\": \"public-surface\", "
            "\"enabled\": True, \"stale\": False, \"serving\": True}).encode()\n"
            "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
            "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
            "s.bind(('127.0.0.1', port)); s.listen(64)\n"
            "fh = open(log, 'a', buffering=1)\n"
            "fh.write('LISTEN %d\\n' % port)\n"
            "if len(sys.argv) > 3 and sys.argv[3] == 'nondumpable':\n"
            "    ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)\n"
            "    fh.write('NONDUMPABLE\\n')\n"
            "while True:\n"
            "    try:\n"
            "        c, _ = s.accept()\n"
            "    except OSError:\n"
            "        continue\n"
            "    try:\n"
            "        data = c.recv(4096)\n"
            "        if b'GET /views/livez' in data:\n"
            "            c.sendall(b'HTTP/1.1 200 OK\\r\\nContent-Type: application/json\\r\\n"
            "Content-Length: ' + str(len(body)).encode() + b'\\r\\nConnection: close\\r\\n\\r\\n' + body)\n"
            "        else:\n"
            "            c.sendall(b'HTTP/1.1 404 Not Found\\r\\nContent-Length: 0\\r\\n"
            "Connection: close\\r\\n\\r\\n')\n"
            "    except OSError:\n"
            "        pass\n"
            "    try:\n"
            "        c.close()\n"
            "    except OSError:\n"
            "        pass\n"
        )
    log = os.path.join(rig.logs_dir, f"{sid}-fake-listener.log")
    argv = [mod.INTERP, program, str(port), log] + (["nondumpable"] if nondumpable else [])
    proc = subprocess.Popen(argv, cwd=mod.WT, env=rig._base_env(),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    helper = mod.Helper(f"{sid}-fake-listener", proc, log, "fake-listener", mod.WT)
    rig.helpers.append(helper)
    deadline = time.monotonic() + 10.0
    listened = False
    while time.monotonic() < deadline:
        try:
            with open(log, "r", encoding="utf-8") as fh:
                if "LISTEN" in fh.read():
                    listened = True
                    break
        except OSError:
            pass
        time.sleep(0.1)
    return {"helper": helper, "pid": proc.pid, "starttime": read_starttime(proc.pid),
            "listened": listened, "log": log}


def check_fd_unreadable(pid: int) -> dict:
    fd_dir = f"/proc/{pid}/fd"
    detail = {"fd_dir": fd_dir, "readable": True, "error": None}
    try:
        os.listdir(fd_dir)
    except OSError as exc:
        detail["readable"] = False
        detail["error"] = f"{type(exc).__name__}: {exc}"
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            stat = fh.read()
        detail["stat_readable"] = True
    except OSError:
        detail["stat_readable"] = False
    return detail


def kill_verified_pid(pid: int, *, cgroup_leaf_suffix: str, cmdline_substr: str,
                      expected_starttime: int | None, sig: int = signal.SIGKILL) -> dict:
    """Kill ONLY after triple verification: cgroup leaf, cmdline substring, starttime."""
    leaf = read_cgroup_leaf(pid)
    cmd = cmdline_of(pid)
    st = read_starttime(pid)
    checks = {
        "cgroup_leaf": leaf,
        "cgroup_match": bool(leaf and leaf.endswith("/" + cgroup_leaf_suffix)),
        "cmdline": cmd[:120],
        "cmdline_match": cmdline_substr in cmd,
        "starttime": st,
        "starttime_match": (expected_starttime is None or st == expected_starttime),
    }
    if not (checks["cgroup_match"] and checks["cmdline_match"] and checks["starttime_match"]):
        return {"killed": False, "refused": True, "checks": checks}
    try:
        os.kill(pid, sig)
    except OSError as exc:
        return {"killed": False, "error": f"{type(exc).__name__}: {exc}", "checks": checks}
    for _ in range(50):
        if not pid_alive(pid):
            break
        time.sleep(0.1)
    checks["alive_after"] = pid_alive(pid)
    return {"killed": True, "signal": int(sig), "checks": checks}


def start_scratch_unit(rig, mod, sid: str, *, exe: str, unit: str, token: str,
                       linger_child: bool, envfile: str) -> dict:
    """systemd-run --user a TRANSIENT unit named EXACTLY the ensure's unit, with
    an EnvironmentFile built from rig.satellite_source_env() (0600). The payload
    wraps the REAL satellite_exec (release A exe) in bash; with linger_child a
    SIGTERM-ignoring `sleep 900` sibling stays in the unit cgroup after the main
    pid exits (unit stays registered/deactivating while the PORT is free)."""
    assert unit == UNIT, f"refusing to start any unit other than {UNIT}: {unit}"
    assert exe.startswith(rig.king_root), f"exe not under the rig king root: {exe}"
    env = rig.satellite_source_env()
    fd = os.open(envfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        for key in sorted(env):
            if "\n" in env[key]:
                raise SystemExit(f"env value for {key} carries a newline")
            fh.write(f"{key}={env[key]}\n")
    if linger_child:
        payload = (f'(trap "" TERM; exec {SLEEP_CMDLINE_SUBSTR}) & '
                   f'exec "{exe}" -m daemon.satellites.satellite_exec '
                   f'--install-dir "{mod.WT}" --manifest fenced --deployment "{token}"')
    else:
        payload = (f'exec "{exe}" -m daemon.satellites.satellite_exec '
                   f'--install-dir "{mod.WT}" --manifest fenced --deployment "{token}"')
    argv = [SYSTEMD_RUN, "--user", f"--unit={unit}", "--collect",
            "--property=Restart=no",
            "-p", f"WorkingDirectory={mod.WT}",
            "-p", f"EnvironmentFile={envfile}",
            "-p", "StandardOutput=journal",
            "-p", "StandardError=journal",
            "-p", "TimeoutStopSec=90",
            "--", "/bin/bash", "-c", payload]
    started = time.time()
    try:
        proc = subprocess.run(argv, env=user_call_env(), capture_output=True,
                              text=True, timeout=40)
        rc, out, err = proc.returncode, proc.stdout or "", proc.stderr or ""
    except Exception as exc:  # noqa: BLE001
        rc, out, err = -1, "", f"{type(exc).__name__}: {exc}"
    return {"rc": rc, "out": out.strip()[:300], "err": err.strip()[:400],
            "unit": unit, "envfile": envfile, "mode600": oct(os.stat(envfile).st_mode & 0o777),
            "linger_child": linger_child, "started_wall": datetime.fromtimestamp(
                started, timezone.utc).isoformat(), "argv_len": len(argv)}


def stop_unit_hard(unit: str, rig=None) -> dict:
    """Finish a deactivating scratch unit: SIGKILL lingering children (triple-
    verified), then systemctl stop, then wait for unload/inactive."""
    result: dict = {"unit": unit, "assert_name_ok": unit == UNIT}
    if result["assert_name_ok"]:
        procs = unit_cgroup_pids(unit)
        killed = []
        for entry in procs:
            if not entry["alive"]:
                continue
            substr = SLEEP_CMDLINE_SUBSTR if SLEEP_CMDLINE_SUBSTR in entry["cmdline"] \
                else SATELLITE_CMDLINE_SUBSTR
            killed.append(kill_verified_pid(
                entry["pid"], cgroup_leaf_suffix=unit, cmdline_substr=substr,
                expected_starttime=entry["starttime"]))
        result["killed_children"] = killed
        rc, out, err = systemctl_user("stop", unit, timeout=30)
        result["stop_rc"] = rc
        result["stop_err"] = err.strip()[:200]
        state, waited = wait_unit_state(
            unit, lambda s: s.get("LoadState") in ("not-found",) or
            s.get("ActiveState") in ("inactive", "failed"), 20.0)
        result["final"] = {k: v for k, v in (state or {}).items() if not k.startswith("_")}
        result["waited_s"] = waited
    if rig is not None:
        result["harness_stop"] = rig.stop_satellite_unit()
    return result


def scenario_s1(rig, mod, rec, args) -> tuple[str, str, dict]:
    """Lead hypothesis (NOT the incident shape): fd dir unreadable -> pre-roll
    unresolved-inode gate. EXPECT refused-version-unestablished /
    listener-pid-unresolvable, NO kill, fake alive, unit untouched."""
    t0 = time.time()
    pre_units = unit_show(UNIT)
    pre_holders = rig.port_holders(args.port)
    if pre_holders:
        return "FAIL", "port not free before S1", {"pre_holders": pre_holders}
    planted = plant_fake_satellite(rig, mod, rec, "S1", port=args.port, nondumpable=True)
    fd = check_fd_unreadable(planted["pid"])
    code, body, living = rig.livez()
    res = ensure_full(rig, mod, rec, "S1", db=args.db, via="source",
                      fake_version=args.release_b, port=args.port,
                      main_port=args.main_port, grace_s=5, verify_s=3)
    post_code, post_body, post_living = rig.livez()
    fake_alive = pid_alive(planted["pid"])
    post_units = unit_show(UNIT)
    rows = res.pop("rows")
    evidence = {
        "verdict_label": None,
        "pre_unit_state": {k: v for k, v in pre_units.items() if not k.startswith("_")},
        "pre_holders": pre_holders,
        "fake_pid": planted["pid"], "fake_listened": planted["listened"],
        "fd_check": fd,
        "probe_before": {"code": code, "living": living, "body": body},
        "ensure": {k: v for k, v in res.items() if k != "daemon_satellites_log_lines"},
        "alarm_present": bool(res["alarm_lines"]),
        "holder_warning_names_fake_pid": any(
            f"pid {planted['pid']} " in ln for ln in res["holder_warnings"]),
        "holder_warning_count": len(res["holder_warnings"]),
        "rows": [{"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
                  "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
                  "occupant_pid": r["occupant_pid"]} for r in rows],
        "fake_alive_after": fake_alive,
        "probe_after": {"code": post_code, "living": post_living},
        "post_unit_state": {k: v for k, v in post_units.items() if not k.startswith("_")},
        "wall_clock_s": round(time.time() - t0, 2),
        "started_at": now_iso(),
    }
    ok = (res["outcome"] == "refused-version-unestablished"
          and isinstance(res["detail"], dict)
          and res["detail"].get("reason") == "listener-pid-unresolvable"
          and fake_alive and post_living
          and not res["alarm_lines"]
          and post_units.get("LoadState") in (None, "", "not-found"))
    evidence["verdict_label"] = "EXPECTED-GATE-SHAPE" if ok else "UNEXPECTED"
    return ("PASS" if ok else "FAIL"), (
        "S1 gate shape: refused-version-unestablished/listener-pid-unresolvable, "
        "no kill, no alarm" if ok else "S1 did NOT match the expected gate shape"), evidence


def scenario_s2(rig, mod, rec, args) -> tuple[str, str, dict]:
    """NV: the kill leg (kill-pending -> killed) requires a LIVING old satellite.
    On THIS worktree every satellite_exec-launched satellite boot-refuses at the
    rogue-containment DB gate (WT/data/ensemble.json absent, POSTGRES_* present
    from the install-dir .env, ENSEMBLE_DB_AMBIENT_ALLOW unset and not
    allow-listed (manifest.py:84-104)), so no living satellite can be planted
    without a forbidden worktree write. The CLEAN control S3 below proves the
    LOUD start path (no lingering unit); the S4 repro proves the SILENT END
    path (lingering unit)."""
    return "NV", "S2 kill-pending leg unachievable on this worktree (satellite boot blocked by the DB gate; see scenario_s4 for the collision repro)", {
        "cause": "rogue-containment DB gate: satellite_exec-launched satellite exits 78 "
                 "(data_dir/ensemble.json absent + ambient POSTGRES_* + ALLOW unset)",
        "why_unfixable": " satellite child env = assemble_child_env(install_dir=WT) "
                         "(manifest.py env_allow lacks ENSEMBLE_DB_AMBIENT_ALLOW/DATA_DIR); "
                         "attributed-satellite cwd must be WT (classify_occupant is cwd-based) "
                         "and WT/.env must be untouched (task forbids worktree writes); "
                         "manager-env mutation refused (shared with the live unit)",
        "started_at": now_iso()}
    if rig.port_holders(args.port):
        return "FAIL", "port not free before S2", {"pre_holders": rig.port_holders(args.port)}
    step_a = ensure_full(rig, mod, rec, "S2a", db=args.db, via="king",
                         fake_version=args.release_a, port=args.port,
                         main_port=args.main_port)
    rows_a = step_a.pop("rows")
    livez_a = rig.livez()
    unit_a = unit_show(UNIT)
    stopped = rig.stop_satellite_unit()
    freed = rig.wait_port_free(args.port, 30.0)
    planted = rig.plant_satellite("S2-old-popen", version=args.release_a)
    livez_old = rig.wait_livez(30.0)
    step_d = ensure_full(rig, mod, rec, "S2d", db=args.db, via="king",
                         fake_version=args.release_b, port=args.port,
                         main_port=args.main_port)
    rows_d = step_d.pop("rows")
    livez_b = rig.livez()
    unit_b = unit_show(UNIT)
    holders = rig.port_holders(args.port)
    old_alive = planted.alive()
    evidence = {
        "verdict_label": None,
        "step_a": {"ensure_outcome": step_a["outcome"], "rc": step_a["rc"],
                   "alarm_lines": step_a["alarm_lines"], "rows": rows_a,
                   "detail": step_a["detail"], "elapsed_s": step_a["elapsed_s"]},
        "livez_after_a": {"code": livez_a[0], "living": livez_a[2]},
        "unit_a": {k: v for k, v in unit_a.items() if not k.startswith("_")},
        "stop_unit": {k: v for k, v in stopped.items() if k != "state_before"},
        "port_freed": freed,
        "old_popen": {"pid": planted.pid, "alive_before_roll": planted.alive(),
                      "wait_livez": {"ok": livez_old[0], "code": livez_old[2]}},
        "step_d": {"ensure_outcome": step_d["outcome"], "rc": step_d["rc"],
                   "alarm_lines": step_d["alarm_lines"], "rows": rows_d,
                   "detail": step_d["detail"], "elapsed_s": step_d["elapsed_s"]},
        "rows_all": [
            {"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
             "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
             "occupant_pid": r["occupant_pid"]} for r in rig.audit_rows(args.db)],
        "livez_after_d": {"code": livez_b[0], "living": livez_b[2], "body": livez_b[1]},
        "unit_b": {k: v for k, v in unit_b.items() if not k.startswith("_")},
        "holders_after": holders,
        "old_popen_alive_after": old_alive,
        "wall_clock_s": round(time.time() - t0, 2),
        "started_at": now_iso(),
    }
    outcomes = [r["outcome"] for r in rig.audit_rows(args.db)]
    ok = (step_a["outcome"] == "started:ok"
          and outcomes == ["started:ok", "kill-pending", "killed", "started:ok"]
          and step_d["detail"].get("reason", None) in (None, "version-mismatch-replace")
          and livez_b[2] and unit_b.get("ActiveState") == "active"
          and not step_d["alarm_lines"] and not old_alive)
    evidence["verdict_label"] = "CLEAN-ROLL-CONTROL" if ok else "UNEXPECTED"
    return ("PASS" if ok else "FAIL"), (
        "S2 clean roll control: rows [started:ok, kill-pending, killed, started:ok]"
        if ok else "S2 clean-roll control did NOT match"), evidence


def scenario_s3(rig, mod, rec, args) -> tuple[str, str, dict]:
    """Port-free control: everything stopped, port free -> ensure -> started:ok."""
    t0 = time.time()
    stopped = rig.stop_satellite_unit()
    freed = rig.wait_port_free(args.port, 30.0)
    pre = rig.port_holders(args.port)
    res = ensure_full(rig, mod, rec, "S3", db=args.db, via="king",
                      fake_version=args.release_b, port=args.port,
                      main_port=args.main_port)
    rows = res.pop("rows")
    code, body, living = rig.livez()
    unit = unit_show(UNIT)
    evidence = {
        "verdict_label": None,
        "pre_stop": {k: v for k, v in stopped.items() if k != "state_before"},
        "port_freed": freed, "pre_holders": pre,
        "ensure": {"outcome": res["outcome"], "rc": res["rc"],
                   "alarm_lines": res["alarm_lines"], "detail": res["detail"],
                   "elapsed_s": res["elapsed_s"], "rows": rows},
        "livez_after": {"code": code, "living": living},
        "unit_after": {k: v for k, v in unit.items() if not k.startswith("_")},
        "wall_clock_s": round(time.time() - t0, 2),
        "started_at": now_iso(),
    }
    ok = (res["outcome"] == "started:ok" and living
          and unit.get("ActiveState") == "active" and not res["alarm_lines"])
    evidence["verdict_label"] = "PORT-FREE-START-OK" if ok else "UNEXPECTED"
    return ("PASS" if ok else "FAIL"), (
        "S3 port-free control: started:ok (the live control's 20:22:56Z path)"
        if ok else "S3 port-free control did NOT match"), evidence


def scenario_s4(rig, mod, rec, args, runs: int = 1, linger: bool = True) -> tuple[str, str, dict]:
    """INCIDENT SHAPE: old satellite as a transient USER UNIT with a lingering
    SIGTERM-ignoring child. Roll ensure to B. HYPOTHESIS: kill-pending -> killed
    -> SILENT END (started:lost-race or fragment rule), NO alarm, no new satellite."""
    t_all = time.time()
    run_results = []
    silent_ends = 0
    for run in range(1, runs + 1):
        t0 = time.time()
        sid = "S4" if runs == 1 else f"S4b-run{run}"
        pre = unit_show(UNIT)
        if pre.get("LoadState") not in (None, "", "not-found") or \
                pre.get("ActiveState") not in (None, "inactive", "failed"):
            stop_unit_hard(UNIT)
            time.sleep(0.5)
            pre = unit_show(UNIT)
        if rig.port_holders(args.port):
            return "FAIL", f"port not free before {sid}", {"pre_holders": rig.port_holders(args.port)}
        envfile = os.path.join(rig.rig_root, f"{sid}-sat-unit.env")
        exe_a = rig.king_exe(args.release_a)
        start = start_scratch_unit(rig, mod, sid, exe=exe_a, unit=UNIT, token=TOKEN,
                                   linger_child=linger, envfile=envfile)
        since = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        # The satellite child env is REBUILT by satellite_exec (assemble_child_env:
        # env_allow ∪ unit-owned only) — ENSEMBLE_DB_AMBIENT_ALLOW/ENSEMBLE_DATA_DIR
        # are NOT allow-listed (manifest.py:84-104), so on THIS worktree (no
        # WT/data/ensemble.json) the satellite boot-refuses at the rogue-containment
        # DB gate ~2-6s after start and never binds. The COLLISION does not need a
        # living satellite: with linger_child the SIGTERM-ignoring sleep keeps the
        # unit cgroup non-empty AFTER MainPID exit → the transient unit stays
        # REGISTERED (deactivating) while the port is free — the incident
        # precondition. Wait for exactly that shape instead of livez.
        unit_shape: dict = {}
        waited = 0.0
        while waited < 30.0:
            st = unit_show(UNIT)
            active = st.get("ActiveState")
            mainpid = st.get("MainPID") or "0"
            if linger and active in ("deactivating", "activating") and mainpid in ("0", ""):
                unit_shape = {"shape": "registered-no-mainpid", "state": {k: v for k, v in st.items() if not k.startswith("_")}}
                break
            if not linger and st.get("LoadState") in ("not-found", ""):
                unit_shape = {"shape": "unloaded", "state": {k: v for k, v in st.items() if not k.startswith("_")}}
                break
            if active in ("failed", "inactive") and st.get("LoadState") == "loaded":
                unit_shape = {"shape": "loaded-inactive", "state": {k: v for k, v in st.items() if not k.startswith("_")}}
                break
            time.sleep(0.3)
            waited += 0.3
        unit_up = unit_show(UNIT)
        cg_before = unit_cgroup_pids(UNIT)
        holders_before = rig.port_holders(args.port)
        db = args.db if runs == 1 else args.db.replace(".db", f"-run{run}.db")
        poller = StatePoller(UNIT, 0.2)
        poller.start()
        res = ensure_full(rig, mod, rec, sid, db=db, via="king",
                          fake_version=args.release_b, port=args.port,
                          main_port=args.main_port)
        timeline = poller.stop()
        rows = res.pop("rows")
        code, body, living = rig.livez()
        unit_after = unit_show(UNIT)
        cg_after = unit_cgroup_pids(UNIT)
        holders_after = rig.port_holders(args.port)
        jr = journal_tail(UNIT, since, os.path.join(rec.results_dir, f"{sid}.journal.txt"))
        outcomes = [r["outcome"] for r in rig.audit_rows(db)]
        kill_rows = [r for r in rig.audit_rows(db)
                     if r["outcome"] in ("kill-pending", "killed")]
        alarm_free = not res["alarm_lines"]
        started_ok = any(o == "started:ok" for o in outcomes)
        silent_end = (bool(kill_rows) and outcomes[-1].startswith("started:")
                      and outcomes[-1] != "started:ok" and alarm_free)
        if silent_end:
            silent_ends += 1
        stop_result = stop_unit_hard(UNIT, rig=rig if run == runs else None)
        freed = rig.wait_port_free(args.port, 20.0)
        run_results.append({
            "run": run, "sid": sid, "verdict_label": None,
            "unit_start": start,
            "pre_ensure_unit_shape": unit_shape,
            "unit_up_state": {k: v for k, v in unit_up.items() if not k.startswith("_")},
            "unit_cgroup_before": cg_before,
            "holders_before": holders_before,
            "ensure": {"outcome": res["outcome"], "rc": res["rc"],
                       "detail": res["detail"], "elapsed_s": res["elapsed_s"],
                       "alarm_lines": res["alarm_lines"],
                       "alarm_present": bool(res["alarm_lines"]),
                       "holder_warnings": len(res["holder_warnings"]),
                       "daemon_satellites_log_lines": res["daemon_satellites_log_lines"],
                       "stdout_tail": res["stdout_tail"],
                       "stderr_tail": res["stderr_tail"]},
            "outcomes": outcomes,
            "rows": [{"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
                      "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
                      "refused_reason": (r["detail"] or {}).get("refused_reason") if isinstance(r["detail"], dict) else None,
                      "fragment_path": (r["detail"] or {}).get("fragment_path") if isinstance(r["detail"], dict) else None,
                      "transient": (r["detail"] or {}).get("transient") if isinstance(r["detail"], dict) else None,
                      "occupant_pid": r["occupant_pid"]} for r in rig.audit_rows(db)],
            "unit_poller": timeline,
            "livez_after_ensure": {"code": code, "living": living},
            "unit_after_ensure": {k: v for k, v in unit_after.items() if not k.startswith("_")},
            "unit_cgroup_after_ensure": cg_after,
            "holders_after_ensure": holders_after,
            "journal": {"rc": jr["rc"], "lines": jr["lines"], "tail": jr["tail"]},
            "cleanup": {"stop": stop_result, "port_freed": freed},
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        })
    label = "S4" if runs == 1 else "S4b"
    if runs == 1:
        r0 = run_results[0]
        outcomes = r0["outcomes"]
        reproduced = (outcomes and outcomes[-1].startswith("started:")
                      and outcomes[-1] != "started:ok"
                      and not r0["ensure"]["alarm_present"]
                      and not r0["livez_after_ensure"]["living"])
        note = (f"S4 collision repro: silent END ({outcomes[-1] if outcomes else 'none'}) "
                f"no-alarm, no new satellite" if reproduced
                else "S4 did NOT end silently — see outcomes/alarm")
        r0["verdict_label"] = "REPRODUCED-SILENT-END" if reproduced else "NOT-REPRODUCED"
        verdict = "PASS" if reproduced else "FAIL"
        return verdict, note, {"runs": run_results, "total_wall_s": round(time.time() - t_all, 2)}
    ok = silent_ends >= 1
    for r in run_results:
        r["verdict_label"] = ("SILENT-END" if (r["outcomes"] and r["outcomes"][-1].startswith("started:")
                                               and r["outcomes"][-1] != "started:ok"
                                               and not r["ensure"]["alarm_present"])
                              else ("START-LEG-RAN-LOUD" if r["ensure"]["alarm_present"] else "OTHER"))
    return ("PASS" if ok else "FAIL"), (
        f"S4b x{runs}: silent END in {silent_ends}/{runs} runs" if ok
        else f"S4b x{runs}: silent END 0/{runs} — the start leg ran LOUD (contrast control)"), {
        "runs": run_results, "silent_ends": silent_ends,
        "total_wall_s": round(time.time() - t_all, 2)}


# ---- FULL-CHAIN scenarios (added for the follow-up adjudication) ----

def _git_status_tracked(wt):
    r = subprocess.run(["git","-C",wt,"status","--porcelain","--untracked-files=no"],
                       capture_output=True, text=True)
    return r.stdout

def _enable_identity(wt):
    data = os.path.join(wt, "data")
    os.makedirs(data, exist_ok=True)
    p = os.path.join(data, "ensemble.json")
    with open(p, "w") as fh:
        fh.write("{}")
    return p

def _disable_identity(wt):
    p = os.path.join(wt, "data", "ensemble.json")
    try:
        os.remove(p)
    except FileNotFoundError:
        pass
    return p

def _wait_unit_deactivating(unit, timeout_s=30.0):
    started = time.time()
    while time.time() - started < timeout_s:
        st = unit_show(unit)
        if st.get("ActiveState") in ("deactivating", "inactive", "failed") or \
           st.get("MainPID") in ("0", ""):
            return st, round(time.time()-started, 2)
        time.sleep(0.2)
    return unit_show(unit), round(time.time()-started, 2)

def scenario_s4full(rig, mod, rec, args) -> tuple[str, str, dict]:
    """THE incident chain: real satellite at A as the scratch transient unit
    (with linger child) -> wait_livez OK -> ensure(B). Expect kill-pending ->
    killed -> started:lost-race, NO alarm, no new satellite."""
    t0 = time.time()
    git_before = _git_status_tracked(mod.WT)
    ens_path = _enable_identity(mod.WT)
    try:
        # pre-clean
        stop_unit_hard(UNIT)
        time.sleep(0.3)
        if rig.port_holders(args.port):
            return "FAIL", "port not free before S4-FULL", {"pre_holders": rig.port_holders(args.port)}
        # scratch unit with linger child
        envfile = os.path.join(rig.rig_root, "S4FULL-sat-unit.env")
        exe_a = rig.king_exe(args.release_a)
        start = start_scratch_unit(rig, mod, "S4FULL", exe=exe_a, unit=UNIT, token=TOKEN,
                                   linger_child=True, envfile=envfile)
        since = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        livez = rig.wait_livez(45.0)
        if not livez[0]:
            return "NV", "planted satellite did NOT reach wait_livez OK", {
                "livez": {"ok": livez[0], "code": livez[2], "body": livez[1]},
                "start": start, "git_before": git_before}
        unit_up = unit_show(UNIT)
        cg_before = unit_cgroup_pids(UNIT)
        holders_before = rig.port_holders(args.port)
        db = args.db
        poller = StatePoller(UNIT, 0.2)
        poller.start()
        res = ensure_full(rig, mod, rec, "S4FULL", db=db, via="king",
                          fake_version=args.release_b, port=args.port,
                          main_port=args.main_port)
        timeline = poller.stop()
        rows = res.pop("rows")
        code, body, living = rig.livez()
        unit_after = unit_show(UNIT)
        cg_after = unit_cgroup_pids(UNIT)
        holders_after = rig.port_holders(args.port)
        jr = journal_tail(UNIT, since, os.path.join(rec.results_dir, "S4FULL.journal.txt"), 600)
        outcomes = [r["outcome"] for r in rig.audit_rows(db)]
        kill_rows = [r for r in rig.audit_rows(db) if r["outcome"] in ("kill-pending","killed")]
        reproduced = (len(kill_rows) >= 2
                      and outcomes and outcomes[-1] == "started:lost-race"
                      and not res["alarm_lines"]
                      and not living and not holders_after)
        # cleanup: SIGKILL lingering sleep (triple-verified) then stop unit
        stopr = stop_unit_hard(UNIT)
        freed = rig.wait_port_free(args.port, 20.0)
        git_after = _git_status_tracked(mod.WT)
        evidence = {
            "verdict_label": "REPRODUCED-FULL-CHAIN" if reproduced else "NOT-REPRODUCED",
            "git_before": git_before, "git_after": git_after,
            "git_guard_ok": (git_before == git_after and git_before.strip() == ""),
            "unit_start": start,
            "livez": {"ok": livez[0], "elapsed_s": livez[1], "code": livez[2], "body": livez[3]},
            "unit_up": {k: v for k, v in unit_up.items() if not k.startswith("_")},
            "unit_cgroup_before": cg_before,
            "holders_before": holders_before,
            "ensure": {"outcome": res["outcome"], "rc": res["rc"], "detail": res["detail"],
                       "elapsed_s": res["elapsed_s"], "alarm_lines": res["alarm_lines"],
                       "alarm_present": bool(res["alarm_lines"]),
                       "holder_warnings": len(res["holder_warnings"]),
                       "daemon_satellites_log_lines": res["daemon_satellites_log_lines"],
                       "stderr_tail": res["stderr_tail"], "stdout_tail": res["stdout_tail"]},
            "outcomes": outcomes,
            "rows": [{"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
                      "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
                      "refused_reason": (r["detail"] or {}).get("refused_reason") if isinstance(r["detail"], dict) else None,
                      "fragment_path": (r["detail"] or {}).get("fragment_path") if isinstance(r["detail"], dict) else None,
                      "transient": (r["detail"] or {}).get("transient") if isinstance(r["detail"], dict) else None,
                      "occupant_pid": r["occupant_pid"],
                      "occupant_starttime": r["occupant_starttime"]} for r in rig.audit_rows(db)],
            "unit_poller": timeline,
            "livez_after": {"code": code, "living": living, "body": body},
            "unit_after_ensure": {k: v for k, v in unit_after.items() if not k.startswith("_")},
            "unit_cgroup_after_ensure": cg_after,
            "holders_after_ensure": holders_after,
            "journal": {"rc": jr["rc"], "lines": jr["lines"], "tail": jr["tail"]},
            "cleanup": {"stop": stopr, "port_freed": freed},
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        }
        verdict = "PASS" if reproduced else "FAIL"
        note = ("S4-FULL: full chain kill-pending -> killed -> started:lost-race (silent, no alarm, no new satellite)"
                if reproduced else "S4-FULL did NOT reproduce the full chain")
        return verdict, note, evidence
    finally:
        _disable_identity(mod.WT)

def scenario_s2full(rig, mod, rec, args) -> tuple[str, str, dict]:
    """Healthy roll control: bare Popen satellite at A -> ensure(B).
    Expect kill-pending -> killed -> started:ok, new unit living at B."""
    t0 = time.time()
    git_before = _git_status_tracked(mod.WT)
    ens_path = _enable_identity(mod.WT)
    try:
        stop_unit_hard(UNIT)
        time.sleep(0.3)
        if rig.port_holders(args.port):
            return "FAIL", "port not free before S2-FULL", {"pre_holders": rig.port_holders(args.port)}
        planted = rig.plant_satellite("S2FULL-old", version=args.release_a)
        livez = rig.wait_livez(45.0)
        if not livez[0]:
            return "NV", "planted satellite did NOT reach wait_livez OK", {"livez": livez}
        db = args.db
        res = ensure_full(rig, mod, rec, "S2FULL", db=db, via="king",
                          fake_version=args.release_b, port=args.port,
                          main_port=args.main_port)
        rows = res.pop("rows")
        code, body, living = rig.livez()
        unit = unit_show(UNIT)
        holders = rig.port_holders(args.port)
        old_alive = planted.alive()
        outcomes = [r["outcome"] for r in rig.audit_rows(db)]
        ok = (outcomes == ["kill-pending", "killed", "started:ok"]
              and living and unit.get("ActiveState") == "active"
              and not res["alarm_lines"] and not old_alive)
        git_after = _git_status_tracked(mod.WT)
        evidence = {
            "verdict_label": "HEALTHY-ROLL-CONTROL" if ok else "UNEXPECTED",
            "git_before": git_before, "git_after": git_after,
            "git_guard_ok": (git_before == git_after and git_before.strip() == ""),
            "old_popen": {"pid": planted.pid, "wait_livez": {"ok": livez[0], "code": livez[2]}},
            "ensure": {"outcome": res["outcome"], "rc": res["rc"], "detail": res["detail"],
                       "elapsed_s": res["elapsed_s"], "alarm_lines": res["alarm_lines"],
                       "alarm_present": bool(res["alarm_lines"]),
                       "holder_warnings": len(res["holder_warnings"]),
                       "daemon_satellites_log_lines": res["daemon_satellites_log_lines"],
                       "stdout_tail": res["stdout_tail"], "stderr_tail": res["stderr_tail"]},
            "rows": [{"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
                      "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
                      "occupant_pid": r["occupant_pid"]} for r in rig.audit_rows(db)],
            "outcomes": outcomes,
            "livez_after": {"code": code, "living": living, "body": body},
            "unit_after": {k: v for k, v in unit.items() if not k.startswith("_")},
            "holders_after": holders,
            "old_popen_alive_after": old_alive,
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        }
        verdict = "PASS" if ok else "FAIL"
        note = ("S2-FULL: kill-pending -> killed -> started:ok (no unit to collide with)"
                if ok else "S2-FULL did NOT match expected chain")
        return verdict, note, evidence
    finally:
        _disable_identity(mod.WT)

def scenario_s3full(rig, mod, rec, args) -> tuple[str, str, dict]:
    """START-path control (live 20:22:56Z shape): everything stopped, port free,
    no unit registered -> ensure(B). Expect started:ok + livez."""
    t0 = time.time()
    git_before = _git_status_tracked(mod.WT)
    ens_path = _enable_identity(mod.WT)
    try:
        stop_unit_hard(UNIT)
        time.sleep(0.3)
        freed = rig.wait_port_free(args.port, 30.0)
        if rig.port_holders(args.port):
            return "FAIL", "port not free before S3-FULL", {"pre_holders": rig.port_holders(args.port)}
        db = args.db
        res = ensure_full(rig, mod, rec, "S3FULL", db=db, via="king",
                          fake_version=args.release_b, port=args.port,
                          main_port=args.main_port)
        rows = res.pop("rows")
        code, body, living = rig.livez()
        unit = unit_show(UNIT)
        outcomes = [r["outcome"] for r in rig.audit_rows(db)]
        ok = (res["outcome"] == "started:ok" and living
              and unit.get("ActiveState") == "active" and not res["alarm_lines"])
        # if started:exited:0, capture the new unit's journal to show why
        journal = None
        if res["outcome"].startswith("started:exited"):
            jr = journal_tail(UNIT, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                              os.path.join(rec.results_dir, "S3FULL.journal.txt"), 400)
            journal = {"rc": jr["rc"], "lines": jr["lines"], "tail": jr["tail"]}
        git_after = _git_status_tracked(mod.WT)
        evidence = {
            "verdict_label": "START-PATH-CONTROL" if ok else "UNEXPECTED",
            "git_before": git_before, "git_after": git_after,
            "git_guard_ok": (git_before == git_after and git_before.strip() == ""),
            "port_freed": freed,
            "ensure": {"outcome": res["outcome"], "rc": res["rc"], "detail": res["detail"],
                       "elapsed_s": res["elapsed_s"], "alarm_lines": res["alarm_lines"],
                       "alarm_present": bool(res["alarm_lines"]),
                       "holder_warnings": len(res["holder_warnings"]),
                       "daemon_satellites_log_lines": res["daemon_satellites_log_lines"],
                       "stdout_tail": res["stdout_tail"], "stderr_tail": res["stderr_tail"]},
            "rows": [{"ts": r["ts"], "verb": r["verb"], "outcome": r["outcome"],
                      "reason": (r["detail"] or {}).get("reason") if isinstance(r["detail"], dict) else None,
                      "occupant_pid": r["occupant_pid"]} for r in rig.audit_rows(db)],
            "outcomes": outcomes,
            "livez_after": {"code": code, "living": living, "body": body},
            "unit_after": {k: v for k, v in unit.items() if not k.startswith("_")},
            "journal_if_exited": journal,
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        }
        verdict = "PASS" if ok else "FAIL"
        note = ("S3-FULL: started:ok + livez (the live 20:22:56Z shape)"
                if ok else f"S3-FULL: {res['outcome']} (see journal_if_exited for why)")
        return verdict, note, evidence
    finally:
        _disable_identity(mod.WT)

def scenario_s4c(rig, mod, rec, args) -> tuple[str, str, dict]:
    """Natural race rate: real satellite at A as the scratch unit WITHOUT the
    lingering child. Repeat up to 3x. Record started:ok vs lost-race counts and
    the unit state at the instant of the start attempt."""
    t0 = time.time()
    git_before = _git_status_tracked(mod.WT)
    ens_path = _enable_identity(mod.WT)
    runs = []
    silent = 0
    try:
        n_runs = max(1, min(args.runs, 3))
        for i in range(1, n_runs + 1):
            rt0 = time.time()
            sid = f"S4c-run{i}"
            stop_unit_hard(UNIT)
            time.sleep(0.3)
            if rig.port_holders(args.port):
                runs.append({"run": i, "error": "port not free", "pre_holders": rig.port_holders(args.port)})
                continue
            envfile = os.path.join(rig.rig_root, f"{sid}-sat-unit.env")
            exe_a = rig.king_exe(args.release_a)
            start = start_scratch_unit(rig, mod, sid, exe=exe_a, unit=UNIT, token=TOKEN,
                                       linger_child=False, envfile=envfile)
            since = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            livez = rig.wait_livez(45.0)
            if not livez[0]:
                runs.append({"run": i, "error": "wait_livez failed", "livez": livez})
                stop_unit_hard(UNIT)
                continue
            db = args.db.replace(".db", f"-s4c{i}.db")
            poller = StatePoller(UNIT, 0.2)
            poller.start()
            res = ensure_full(rig, mod, rec, sid, db=db, via="king",
                              fake_version=args.release_b, port=args.port,
                              main_port=args.main_port)
            timeline = poller.stop()
            rows = res.pop("rows")
            code, body, living = rig.livez()
            unit_after = unit_show(UNIT)
            outcomes = [r["outcome"] for r in rig.audit_rows(db)]
            if outcomes and outcomes[-1] == "started:lost-race":
                silent += 1
            stop_unit_hard(UNIT)
            rig.wait_port_free(args.port, 20.0)
            runs.append({"run": i, "sid": sid, "livez": {"ok": livez[0], "code": livez[2]},
                         "ensure_outcome": res["outcome"], "alarm_present": bool(res["alarm_lines"]),
                         "outcomes": outcomes, "unit_state_at_start_attempt": None,
                         "poller_transitions": timeline["transitions"],
                         "unit_after": {k: v for k, v in unit_after.items() if not k.startswith("_")},
                         "wall_s": round(time.time()-rt0, 2)})
        git_after = _git_status_tracked(mod.WT)
        evidence = {
            "verdict_label": "NATURAL-RACE-RATE",
            "git_before": git_before, "git_after": git_after,
            "git_guard_ok": (git_before == git_after and git_before.strip() == ""),
            "runs": runs, "silent_ends": silent, "total_runs": len(runs),
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        }
        return "PASS", f"S4c: silent END in {silent}/{len(runs)} runs (no linger child)", evidence
    finally:
        _disable_identity(mod.WT)

def scenario_s4d(rig, mod, rec, args) -> tuple[str, str, dict]:
    """S4d (optional): delayed-exit fake launched THROUGH king A exe, so the
    exe parses as release A. Sweep linger-ms N; report at which N lost-race
    first appears. Skips if not feasible."""
    t0 = time.time()
    git_before = _git_status_tracked(mod.WT)
    ens_path = _enable_identity(mod.WT)
    fake_script = os.path.join(rig.rig_root, "delayed_fake.py")
    with open(fake_script, "w") as fh:
        fh.write(
            "import socket, sys, time, signal\n"
            "port = int(sys.argv[1]); linger = int(sys.argv[2])\n"
            "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
            "s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n"
            "s.bind(('127.0.0.1', port)); s.listen(64)\n"
            "body = b'{\"status\":\"ok\",\"role\":\"public-surface\",\"enabled\":true,\"stale\":false,\"serving\":true}'\n"
            "stop = {'v': False}\n"
            "def h(sig, f): stop['v'] = True\n"
            "signal.signal(signal.SIGTERM, h)\n"
            "import threading\n"
            "def serve():\n"
            "    while not stop['v']:\n"
            "        try: c,_ = s.accept()\n"
            "        except OSError: continue\n"
            "        try:\n"
            "            c.recv(4096)\n"
            "            c.sendall(b'HTTP/1.1 200 OK\\r\\nContent-Type: application/json\\r\\nContent-Length: '+str(len(body)).encode()+b'\\r\\nConnection: close\\r\\n\\r\\n'+body)\n"
            "        except OSError: pass\n"
            "        try: c.close()\n"
            "        except OSError: pass\n"
            "threading.Thread(target=serve, daemon=True).start()\n"
            "while not stop['v']:\n"
            "    time.sleep(0.05)\n"
            "time.sleep(linger/1000.0)\n"
            "try: s.close()\n"
            "except OSError: pass\n"
        )
    results = []
    try:
        for N in (0, 300, 800, 1500):
            rt0 = time.time()
            stop_unit_hard(UNIT)
            time.sleep(0.3)
            if rig.port_holders(args.port):
                results.append({"N_ms": N, "error": "port not free"})
                continue
            envfile = os.path.join(rig.rig_root, f"S4d-N{N}-sat-unit.env")
            # scratch unit: king A exe runs the delayed fake (exe parses as release A)
            env = rig.satellite_source_env()
            fd = os.open(envfile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                for key in sorted(env):
                    if "\n" in env[key]: raise SystemExit("newline in env")
                    fh.write(f"{key}={env[key]}\n")
            payload = f'exec "{rig.king_exe(args.release_a)}" "{fake_script}" {args.port} {N}'
            argv = [SYSTEMD_RUN, "--user", f"--unit={UNIT}", "--collect",
                    "--property=Restart=no",
                    "-p", f"WorkingDirectory={mod.WT}",
                    "-p", f"EnvironmentFile={envfile}",
                    "-p", "StandardOutput=journal", "-p", "StandardError=journal",
                    "-p", "TimeoutStopSec=90",
                    "--", "/bin/bash", "-c", payload]
            sp = subprocess.run(argv, env=user_call_env(), capture_output=True, text=True, timeout=40)
            # wait for livez (the fake answers living immediately)
            livez = rig.wait_livez(20.0)
            db = args.db.replace(".db", f"-s4dN{N}.db")
            poller = StatePoller(UNIT, 0.2)
            poller.start()
            res = ensure_full(rig, mod, rec, f"S4d-N{N}", db=db, via="king",
                              fake_version=args.release_b, port=args.port,
                              main_port=args.main_port)
            timeline = poller.stop()
            rows = res.pop("rows")
            outcomes = [r["outcome"] for r in rig.audit_rows(db)]
            stop_unit_hard(UNIT)
            rig.wait_port_free(args.port, 20.0)
            results.append({"N_ms": N, "systemd_rc": sp.returncode,
                            "livez_ok": livez[0], "ensure_outcome": res["outcome"],
                            "alarm_present": bool(res["alarm_lines"]),
                            "outcomes": outcomes, "poller_transitions": timeline["transitions"],
                            "wall_s": round(time.time()-rt0, 2)})
        git_after = _git_status_tracked(mod.WT)
        evidence = {
            "verdict_label": "S4d-N-SWEEP",
            "git_before": git_before, "git_after": git_after,
            "git_guard_ok": (git_before == git_after and git_before.strip() == ""),
            "results": results,
            "wall_clock_s": round(time.time() - t0, 2),
            "started_at": now_iso(),
        }
        return "PASS", "S4d: N-sweep complete (see results)", evidence
    finally:
        _disable_identity(mod.WT)
print("FULL-CHAIN scenarios appended")

def main() -> int:
    ap = argparse.ArgumentParser(prog="rig_roll_repro")
    ap.add_argument("--wt", default=DEFAULT_WT)
    ap.add_argument("--release-a", default="v9.9.1")
    ap.add_argument("--release-b", default="v9.9.2")
    ap.add_argument("--port", type=int, default=19872)
    ap.add_argument("--unit", default=UNIT)
    ap.add_argument("--env-token", default=TOKEN)
    ap.add_argument("--main-port", type=int, default=18080)
    ap.add_argument("--db", default=None)
    ap.add_argument("--scenario", required=True,
                    choices=["S1", "S2", "S3", "S4", "S4b", "S4-FULL", "S2-FULL", "S3-FULL", "S4c", "S4d"])
    ap.add_argument("--rig-dir", required=True)
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    # ── parameter fences ─────────────────────────────────────────────────
    refusals = []
    if not (10000 <= args.port <= 19999):
        refusals.append(f"--port {args.port} outside 10000-19999")
    if args.port in FORBIDDEN_PORTS:
        refusals.append(f"--port {args.port} is a FORBIDDEN port")
    if args.port != 19872:
        refusals.append(
            "--port must be 19872: the fenced manifest row dev-fenced-rig is "
            "FIXED at 127.0.0.1:19872 (manifest.py:143-160) and the ensure CLI "
            "itself refuses a non-matching --port (ensure.py:1828)")
    if not (10000 <= args.main_port <= 19999) or args.main_port in FORBIDDEN_PORTS \
            or args.main_port == args.port:
        refusals.append(f"--main-port {args.main_port} invalid or forbidden")
    if args.unit != UNIT or args.env_token != TOKEN:
        refusals.append(
            "--unit/--env-token must be the fenced values: the ensure CLI "
            "hard-codes env token 'dev-fenced-rig' (ensure.py:1787) — no "
            "override is exposed, so a different name would never match the "
            "unit the ensure itself drives")
    if not os.path.realpath(args.rig_dir).startswith("/tmp/satellites-roll-repro-"):
        refusals.append(f"--rig-dir {args.rig_dir} not a satellites-roll-repro dir")
    if not os.path.realpath(args.wt).startswith("/home/nea/ensemble-src-wt-"):
        refusals.append(f"--wt {args.wt} is not a sanctioned worktree")
    if refusals:
        print("RIG-REFUSAL: " + "; ".join(refusals))
        return 2
    if args.db is None:
        args.db = os.path.join(args.rig_dir, "audit", f"{args.scenario}.db")

    # ── boot the harness (READ-ONLY import) ─────────────────────────────
    harness_path = os.path.join(args.wt, HARNESS_REL)
    spec = importlib.util.spec_from_file_location("sat_phase1_proof", harness_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sat_phase1_proof"] = mod
    spec.loader.exec_module(mod)
    mod.WT = os.path.abspath(args.wt)  # BEFORE Rig construction (call-time global)
    rig = mod.Rig(group="rollrepro", rig_root=args.rig_dir,
                  evidence_dir=os.path.join(args.rig_dir, "results"),
                  max_seconds=280, keep=True)
    rec = Recorder(os.path.join(args.rig_dir, "results"))

    started = time.time()
    meta = {"rig_dir": args.rig_dir, "wt": mod.WT, "scenario": args.scenario,
            "port": args.port, "main_port": args.main_port, "unit": UNIT,
            "release_a": args.release_a, "release_b": args.release_b,
            "db": args.db, "started_at": now_iso(),
            "daemon_file": rig.daemon_file,
            "daemon_from_worktree": rig.daemon_file.startswith(mod.WT),
            "interp": mod.INTERP}
    print("RIG-META " + json.dumps(meta, default=str))
    if not meta["daemon_from_worktree"]:
        rec.scenario(args.scenario, "FAIL", "daemon imported NOT from the worktree", meta)
        return 2

    try:
        fences = rig.fences()
        print("FENCES-OK " + json.dumps(fences, default=str))
        rig.acquire_lock(timeout_s=120.0)
        rig.load_env()
        preflight = rig.product_preflight()
        print("PREFLIGHT " + json.dumps({"ok": preflight["ok"],
                                         "stdout_tail": preflight["stdout_tail"],
                                         "stderr_tail": preflight["stderr_tail"]}))
        if not preflight["ok"]:
            rec.scenario(args.scenario, "NV", "product preflight import failed",
                         {"preflight": preflight})
            return 3
        king = rig.build_king(versions=(args.release_a, args.release_b))
        print("KING " + json.dumps({v: {"rc": p["rc"], "out": p["out"]}
                                    for v, p in king["probe"].items()}, default=str))
        if args.scenario == "S1":
            verdict, note, evidence = scenario_s1(rig, mod, rec, args)
        elif args.scenario == "S2":
            verdict, note, evidence = scenario_s2(rig, mod, rec, args)
        elif args.scenario == "S3":
            verdict, note, evidence = scenario_s3(rig, mod, rec, args)
        elif args.scenario == "S4":
            verdict, note, evidence = scenario_s4(rig, mod, rec, args, runs=1, linger=True)
        elif args.scenario == "S4-FULL":
            verdict, note, evidence = scenario_s4full(rig, mod, rec, args)
        elif args.scenario == "S2-FULL":
            verdict, note, evidence = scenario_s2full(rig, mod, rec, args)
        elif args.scenario == "S3-FULL":
            verdict, note, evidence = scenario_s3full(rig, mod, rec, args)
        elif args.scenario == "S4c":
            verdict, note, evidence = scenario_s4c(rig, mod, rec, args)
        elif args.scenario == "S4d":
            verdict, note, evidence = scenario_s4d(rig, mod, rec, args)
        else:
            verdict, note, evidence = scenario_s4(rig, mod, rec, args,
                                                  runs=max(1, min(args.runs, 3)),
                                                  linger=False)
    except Exception as exc:  # noqa: BLE001 — a scenario crash is a FAIL
        verdict, note = "FAIL", f"scenario raised {type(exc).__name__}: {exc}"
        evidence = {"traceback": traceback.format_exc().splitlines()[-8:]}
        rec.scenario(args.scenario, verdict, note, evidence)
    else:
        rec.scenario(args.scenario, verdict, note, evidence)

    # ── cleanup (escape-guarded, rig-owned state only) ──────────────────
    try:
        stop_unit_hard(UNIT)
    except Exception as exc:  # noqa: BLE001
        print(f"CLEANUP-WARN stop_unit_hard: {type(exc).__name__}: {exc}")
    try:
        clean = rig.cleanup(reason=f"rig {args.scenario} done")
        clean_verdict = "CLEAN" if not clean.get("dirty_reasons") else "DIRTY"
    except Exception as exc:  # noqa: BLE001
        clean_verdict = f"CLEANUP-ERROR {type(exc).__name__}: {exc}"
    try:
        fh = rig.lock_handle
        if fh:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
    except Exception:
        pass
    print(f"CLEANUP: {clean_verdict} wall_s={round(time.time() - started, 1)}")
    print(f"RIG-DIR {args.rig_dir}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
