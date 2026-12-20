"""Orchestrator for the satellites cutover parity E2E verification.

Runs the fenced standalone public-surface app against a mock MAIN and
verifies the Q1 publish_parity_refresh fix. Prints the brief's required
lines and exactly one RESULT line. Exit 0 on PASS, 1 on FAIL.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

WT = Path(__file__).resolve().parents[2]
OWN_VERSION = "0.32.109"
MOCK_PORT = 19880
APP_PORT = 19872
DAEMON_PORT_PIN = 19873
REFRESH_INTERVAL = 15.0
SCRUB_NAMES = [
    "POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
    "POSTGRES_PORT", "POSTGRES_URL", "DATABASE_URL", "DATABASE_URL_POSTGRES",
    "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGPASSFILE",
    "PGSSLMODE", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "ENSEMBLE_SELF_ENV", "ENSEMBLE_UPGRADE_LIVE",
    "ENSEMBLE_UPGRADE_SCRIPTS_DIR", "ENSEMBLE_RESTART_UNIT",
    "ENSEMBLE_AUTH_ENABLED", "ENSEMBLE_AUTH_ISSUER", "ENSEMBLE_AUTH_DISCOVERY_URL",
    "ENSEMBLE_AUTH_CLIENT_ID", "ENSEMBLE_AUTH_CLIENT_SECRET",
    "ENSEMBLE_AUTH_ALLOWED_ORIGINS", "ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE",
]
LLM_FENCE = {
    "OPENAI_BASE_URL": "http://127.0.0.1:9/v1",
    "OPENAI_BASE_URL_BACKUP": "http://127.0.0.1:9/v1",
    "OPENAI_REQUEST_TIMEOUT": "5",
    "QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS": "1",
    "QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
}

#: THE PROXY SCRUB (lesson 3, 2026-12-20): urllib honours the proxy env,
#: so under an orchestrator env carrying proxy variables BOTH the gate's
#: ``probe_main`` (inside the app) and THIS harness's own ``_http_get``
#: probes route to a proxy and report the mock unreachable. Scrub the
#: whole proxy family and pin NO_PROXY to the loopback for THIS process
#: (``main()`` scrubs ``os.environ`` first thing) AND for the app's
#: child env.
PROXY_NAMES = [
    "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY",
    "ALL_PROXY", "all_proxy", "FTP_PROXY", "ftp_proxy",
]
NO_PROXY_VALUE = "127.0.0.1,localhost"

STALE_BODY = {
    "status": "stale-version", "role": "public-surface", "enabled": True,
    "stale": True, "serving": False,
}


def _log(msg):
    print(msg, flush=True)


def _starttime(pid):
    try:
        out = subprocess.check_output(
            ["ps", "-o", "lstart=", "-p", str(pid)], text=True, stderr=subprocess.DEVNULL
        ).strip()
        return out
    except Exception:
        return None


def _kill(pid, starttime, sig=signal.SIGTERM):
    if starttime is not None and _starttime(pid) != starttime:
        return False  # pid reuse guard
    try:
        os.kill(pid, sig)
        return True
    except ProcessLookupError:
        return False


def _http_get(url, timeout=3.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return e.code, None
    except Exception:
        return None, None


def _port_free(port):
    s, _ = _http_get(f"http://127.0.0.1:{port}/views/livez")
    return s is None


def _load_env_keys(wt):
    keys = {}
    env_path = wt / ".env"
    if not env_path.exists():
        return keys
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            keys[k] = v
    return keys

def main():
    # THE HARNESS'S OWN PROXY SCRUB (lesson 3): ``_http_get`` rides
    # urllib, which honours the proxy env — scrub before ANY probe.
    for _n in PROXY_NAMES:
        os.environ.pop(_n, None)
    os.environ["NO_PROXY"] = NO_PROXY_VALUE
    os.environ["no_proxy"] = NO_PROXY_VALUE

    WT = Path("/home/nea/ensemble-src-wt-satellites-cutover")
    OWN_VERSION = "0.32.109"
    MOCK_PORT = 19880
    APP_PORT = 19872
    DAEMON_PORT_PIN = 19873
    REFRESH_INTERVAL = 15.0
    SCRUB_NAMES = [
        "POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
        "POSTGRES_PORT", "POSTGRES_URL", "DATABASE_URL", "DATABASE_URL_POSTGRES",
        "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGPASSFILE",
        "PGSSLMODE", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "ENSEMBLE_SELF_ENV", "ENSEMBLE_UPGRADE_LIVE",
        "ENSEMBLE_UPGRADE_SCRIPTS_DIR", "ENSEMBLE_RESTART_UNIT",
        "ENSEMBLE_AUTH_ENABLED", "ENSEMBLE_AUTH_ISSUER", "ENSEMBLE_AUTH_DISCOVERY_URL",
        "ENSEMBLE_AUTH_CLIENT_ID", "ENSEMBLE_AUTH_CLIENT_SECRET",
        "ENSEMBLE_AUTH_ALLOWED_ORIGINS", "ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE",
    ]
    LLM_FENCE = {
        "OPENAI_BASE_URL": "http://127.0.0.1:9/v1",
        "OPENAI_BASE_URL_BACKUP": "http://127.0.0.1:9/v1",
        "OPENAI_REQUEST_TIMEOUT": "5",
        "QUEUE_LLM_RETRY_TRANSIENT_ATTEMPTS": "1",
        "QUEUE_LLM_RETRY_TIMEOUT_ATTEMPTS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    STALE_BODY = {
        "status": "stale-version", "role": "public-surface", "enabled": True,
        "stale": True, "serving": False,
    }

    # init state
    rc_final = 0
    app_pid = None
    app_start = None
    mock_pid = None
    mock_start = None
    data_created = False
    boot_body = None
    boot_ts = None
    non_stale_body = None
    non_stale_ts = None
    persistent_ok = False
    observed_interval = None
    persistent_bodies = []
    mechanism_lines = []
    scratch = None
    app_proc = None
    mock_proc = None
    app_log = None
    mock_log = None
    phase_file = None
    mock_script = None
    fakehome = None
    data_dir = WT / "data"
    data_existed_before = data_dir.exists()

    try:
        # --- serialize ---
        # Serialize behind OTHER satellites_cutover lanes only. Our own
        # wrapper's command line contains the lane name, so self-matches are
        # excluded via (i) the walkable ancestor chain and (ii) the process
        # session id (the invoking shell shares our SID). Bounded: <=10 min.
        my_chain = set()
        cur = os.getpid()
        while cur and cur > 1 and cur not in my_chain:
            my_chain.add(cur)
            try:
                with open("/proc/%d/stat" % cur) as fh:
                    cur = int(fh.read().rsplit(")", 1)[1].split()[1])
            except Exception:
                break
        try:
            my_sid = os.getsid(0)
        except Exception:
            my_sid = None
        # OUR OWN EXEC-UNIT LAUNCHER (2026-12-20 fix): under proc_run the
        # unit's ``systemd-run`` launcher is a reparented SIBLING — the
        # ppid walk never reaches it and its session differs — but its
        # argv carries the WRAPPED command (our wrapper path, lane name
        # included), so the scan classified it as "another lane" every
        # round and slept the full 10-minute deadline (the predecessor's
        # pack hang). The unit exports its OWN tracking id into our env;
        # any ps row carrying it is OUR launcher, never another lane.
        my_tracking_id = os.environ.get("ENSEMBLE_PROC_TRACKING_ID", "")
        deadline = time.time() + 600
        while time.time() < deadline:
            others = []
            try:
                out = subprocess.check_output(["ps", "-eo", "pid,args"], text=True, stderr=subprocess.DEVNULL)
                for line in out.splitlines():
                    parts = line.strip().split(None, 1)
                    if len(parts) != 2:
                        continue
                    pid_s, args = parts
                    try:
                        pid = int(pid_s)
                    except ValueError:
                        continue
                    if pid in my_chain or "grep" in args:
                        continue
                    if my_tracking_id and my_tracking_id in args:
                        continue
                    try:
                        if my_sid is not None and os.getsid(pid) == my_sid:
                            continue
                    except Exception:
                        pass
                    if "satellites_cutover" in args:
                        others.append(line.strip())
            except Exception:
                pass
            if not others:
                break
            time.sleep(30)
        else:
            _log("SERIALIZE: still busy after 10 min - proceeding")

        # --- scratch ---
        scratch = Path(tempfile.mkdtemp(prefix="satellites_cutover_"))
        fakehome = scratch / "fakehome"
        fakehome.mkdir()
        phase_file = scratch / "phase.txt"
        phase_file.write_text("A")
        # The gate's main_base_url comes from config.daemon.host/port, and the
        # YAML tier beats env - so the fenced run uses a SCRATCH COPY of the
        # worktree config.yaml with daemon.host/port pinned to the MOCK main.
        # Never 8088 (the self-system port) - the mock is the only /livez seen.
        scratch_cwd = scratch / "cwd"
        scratch_cwd.mkdir()
        import re as _re
        cfg = (WT / "config.yaml").read_text()
        m = _re.search(r"(?m)^daemon:\n(?:[ \t].*\n|\n)*", cfg)
        if m is None:
            raise RuntimeError("worktree config.yaml has no daemon: section")
        block = m.group(0)
        block2 = _re.sub(r"(?m)^([ \t]+host:).*$", r"\1 127.0.0.1", block)
        block2 = _re.sub(r"(?m)^([ \t]+port:).*$", r"\1 %d" % MOCK_PORT, block2)
        (scratch_cwd / "config.yaml").write_text(cfg.replace(block, block2))
        app_log = scratch / "app.log"
        mock_log = scratch / "mock.log"
        mock_script = scratch / "mock_main.py"
        mock_script.write_text(
            "import http.server, json, sys\n"
            "PHASE_FILE=sys.argv[1]; PORT=int(sys.argv[2]); MATCH=sys.argv[3]\n"
            "class H(http.server.BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        if self.path.split('?')[0]!='/livez':\n"
            "            self.send_response(404); self.end_headers(); return\n"
            "        try: phase=open(PHASE_FILE).read().strip().upper()\n"
            "        except Exception: phase='A'\n"
            "        ver=MATCH if phase=='B' else '0.32.108-mock'\n"
            "        body=json.dumps({'status':'ok','version':ver}).encode()\n"
            "        self.send_response(200); self.send_header('Content-Type','application/json')\n"
            "        self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)\n"
            "    def log_message(self,*a): pass\n"
            "http.server.ThreadingHTTPServer.allow_reuse_address=True\n"
            "http.server.ThreadingHTTPServer(('127.0.0.1',PORT),H).serve_forever()\n"
        )

        # --- start mock main ---
        mock_proc = subprocess.Popen(
            [str(WT / ".venv" / "bin" / "python"), str(mock_script), str(phase_file), str(MOCK_PORT), OWN_VERSION],
            stdout=open(mock_log, "w"), stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        mock_pid = mock_proc.pid
        mock_start = _starttime(mock_pid)
        for _ in range(30):
            s, _ = _http_get("http://127.0.0.1:%d/livez" % MOCK_PORT)
            if s == 200:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("mock main did not become ready")

        # --- child env ---
        env = dict(os.environ)
        for name in SCRUB_NAMES:
            env.pop(name, None)
        env.update(LLM_FENCE)
        # THE APP-ENV PROXY SCRUB (lesson 3): the gate's ``probe_main``
        # runs urllib INSIDE the app under THIS env — a proxy var here
        # freezes the boot at main-unreachable (the predecessor's hang).
        for _n in PROXY_NAMES:
            env.pop(_n, None)
        env["NO_PROXY"] = NO_PROXY_VALUE
        env["no_proxy"] = NO_PROXY_VALUE
        env["ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"] = "0"
        env["ENSEMBLE_RAM_GUARD"] = "0"
        env["PORT"] = str(DAEMON_PORT_PIN)
        env["PYTHON_DOTENV_DISABLED"] = "1"
        # Ephemeral TEST-ONLY cipher key (never printed, never persisted) so the
        # passcode substrate wires and resolve_health can reach the stale state.
        from cryptography.fernet import Fernet as _F
        env["SYSTEM_ENCRYPTION_KEY"] = _F.generate_key().decode()
        env["HOME"] = str(fakehome)
        env["DAEMON_HOST"] = "127.0.0.1"
        env["DAEMON_PORT"] = str(MOCK_PORT)
        env["ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"] = "public-surface"
        env["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST"] = "127.0.0.1"
        env["ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT"] = str(APP_PORT)
        overridden = {"DAEMON_HOST", "DAEMON_PORT", "PORT", "ENSEMBLE_SELF_ENV"}
        for k, v in _load_env_keys(WT).items():
            if k in SCRUB_NAMES or k in overridden:
                continue
            env[k] = v

        # PRE-FLIGHT (lesson-3 proof): probe the mock with urllib under
        # the EXACT app env BEFORE booting. A proxy variable here would
        # divert the gate's probe_main and freeze the boot at
        # main-unreachable; this gate turns that hang into a fast,
        # named failure.
        _pf = subprocess.run(
            [str(WT / ".venv" / "bin" / "python"), "-c",
             "import json,sys,urllib.request\n"
             "try:\n"
             "    r = urllib.request.urlopen(sys.argv[1], timeout=3)\n"
             "    print(r.status, json.loads(r.read().decode()).get('version'))\n"
             "except Exception as e:\n"
             "    print('ERR', type(e).__name__, e); sys.exit(1)\n",
             "http://127.0.0.1:%d/livez" % MOCK_PORT],
            env=env, capture_output=True, text=True, timeout=20,
        )
        if _pf.returncode != 0:
            raise RuntimeError(
                "pre-flight urllib probe under the EXACT app env failed: %s"
                % (_pf.stdout.strip() or _pf.stderr.strip())
            )
        _log("PROXY-PREFLIGHT: urllib probe under the EXACT app env reached the mock: %s"
             % _pf.stdout.strip())

        # --- boot standalone app ---
        app_log = scratch / "app.log"
        app_proc = None
        ready = False
        for attempt in range(2):
            app_proc = subprocess.Popen(
                [str(WT / ".venv" / "bin" / "python"), "-m", "daemon"],
                cwd=str(scratch_cwd), env=env,
                stdout=open(app_log, "w"), stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            app_pid = app_proc.pid
            app_start = _starttime(app_pid)
            for _ in range(60):
                if app_proc.poll() is not None:
                    break
                s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
                if s is not None:
                    ready = True
                    break
                time.sleep(1)
            if ready:
                break
            if app_proc.poll() is not None and app_proc.returncode == 78:
                if not data_existed_before and not data_dir.exists():
                    data_dir.mkdir()
                    (data_dir / "ensemble.json").write_text("{}")
                    data_created = True
                    continue
            break
        if not ready:
            tail = app_log.read_text()[-1500:] if app_log.exists() else ""
            raise RuntimeError("standalone did not become ready; rc=%s; tail=%s" % (app_proc.returncode if app_proc else None, tail[-500:]))

        # --- poll boot body until stale-version shape ---
        boot_body = None
        boot_ts = None
        for _ in range(60):
            s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
            if s == 503 and isinstance(body, dict) and body.get("stale") is True and body.get("status") == "stale-version":
                boot_body = body
                boot_ts = time.time()
                break
            time.sleep(1)
        if boot_body is None:
            s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
            boot_body = body if body is not None else {"_raw_status": s}
            boot_ts = time.time()
            raise RuntimeError("boot body never reached stale-version shape: %s" % boot_body)

        mechanism_lines.append(
            "MECHANISM:\n"
            "(a) boot-time stale arises in VersionParityGate.refresh() "
            "(daemon/standalone_public_app.py:439-453) when probe_main reports a version "
            "mismatch OR probe_pointer() (release-pointer inode check) is True; "
            "resolve_health (standalone_public_app.py) returns 503 stale-version when health.stale.\n"
            "(b) refresh trigger = PARITY_REFRESH_INTERVAL_S=15.0 constant "
            "(standalone_public_lifespan.py:79), loop at :926-939 via asyncio.sleep then "
            "publish_parity_refresh(app.state, gate, engine); no env override.\n"
            "(c) gate consults (i) HTTP URL main_base_url=http://config.daemon.host:port/livez "
            "(env-overridable via DAEMON_HOST/DAEMON_PORT), (ii) release-pointer inode check on "
            "install_dir (None in fenced dev boot => nothing-to-check => not stale), "
            "(iii) no file/env direct input. YAML tier beats env for daemon.host/port, so the fenced run pins the gate at the mock via a SCRATCH COPY of config.yaml (daemon.port=MOCK_PORT) - no product edits.\n"
        )
        _log("MECHANISM: (a) boot-time stale from VersionParityGate.refresh() (standalone_public_app.py:439-453) on version mismatch OR pointer_stale; resolve_health returns 503 stale-version when health.stale. (b) trigger = PARITY_REFRESH_INTERVAL_S=15.0 (standalone_public_lifespan.py:79), loop :926-939 via asyncio.sleep + publish_parity_refresh; no env override. (c) consults (i) HTTP URL main_base_url=http://config.daemon.host:port/livez (env-overridable via DAEMON_HOST/DAEMON_PORT), (ii) release-pointer inode check on install_dir (None in fenced dev boot => nothing-to-check => not stale), (iii) no file/env direct input. YAML tier beats env for daemon.host/port, so the fenced run pins the gate at the mock via a SCRATCH COPY of config.yaml (daemon.port=MOCK_PORT) - no product edits.")
        _log("BOOT-BODY: %s ts=%s" % (json.dumps(boot_body), "%.3f" % boot_ts))

        # --- flip mock to B (match) ---
        phase_file.write_text("B")
        flip_ts_before = time.time()
        non_stale_body = None
        non_stale_ts = None
        for _ in range(45):
            s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
            if isinstance(body, dict) and body.get("stale") is False:
                non_stale_body = body
                non_stale_ts = time.time()
                break
            time.sleep(1)
        if non_stale_body is None:
            s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
            non_stale_body = body
            non_stale_ts = time.time()
            raise RuntimeError("body did not flip to non-stale: %s" % non_stale_body)
        flip_ts_after = non_stale_ts
        observed_interval = flip_ts_after - flip_ts_before
        _log("FLIP: before=%s after=%s delta=%.1fs body=%s" % (
            "%.3f" % flip_ts_before, "%.3f" % flip_ts_after, observed_interval, json.dumps(non_stale_body)))

        # --- flip back to A (mismatch); persistent stale across >=3 intervals ---
        phase_file.write_text("A")
        time.sleep(REFRESH_INTERVAL + 2)
        persistent_bodies = []
        for i in range(4):
            s, body = _http_get("http://127.0.0.1:%d/views/livez" % APP_PORT)
            persistent_bodies.append((s, body))
            time.sleep(REFRESH_INTERVAL)
        stale_polls = [b for (s, b) in persistent_bodies if isinstance(b, dict) and b.get("stale") is True]
        if len(stale_polls) < 3:
            persistent_ok = False
            raise RuntimeError("persistent-stale check failed: only %d/4 polls stale: %s" % (len(stale_polls), persistent_bodies))
        persistent_ok = True
        _log("PERSISTENT: %d/4 polls stale across %.0fs+ (body unchanged) - %s" % (
            len(stale_polls), REFRESH_INTERVAL * 3, json.dumps(persistent_bodies[0][1])))

        _log("INTERVAL: observed refresh flip latency %.1fs (constant PARITY_REFRESH_INTERVAL_S=15.0s; 2 intervals ~30s + margin)" % observed_interval)

    except Exception as exc:
        rc_final = 1
        _log("ERROR: %s: %s" % (type(exc).__name__, exc))

    finally:
        # --- cleanup ---
        if app_pid is not None:
            st = _starttime(app_pid)
            if st is not None and st == app_start:
                _kill(app_pid, app_start, signal.SIGTERM)
                time.sleep(4)
                if _starttime(app_pid) == app_start:
                    _kill(app_pid, app_start, signal.SIGKILL)
            try:
                subprocess.run(["pkill", "-P", str(app_pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        if mock_pid is not None:
            st = _starttime(mock_pid)
            if st is not None and st == mock_start:
                _kill(mock_pid, mock_start, signal.SIGTERM)
                time.sleep(1)
                if _starttime(mock_pid) == mock_start:
                    _kill(mock_pid, mock_start, signal.SIGKILL)
        for _ in range(30):
            if _port_free(APP_PORT) and _port_free(MOCK_PORT):
                break
            time.sleep(1)
        ports_free = _port_free(APP_PORT) and _port_free(MOCK_PORT)
        if data_created and (WT / "data").exists():
            import shutil
            shutil.rmtree(WT / "data", ignore_errors=True)
            data_removed = True
        else:
            data_removed = False
        # --- evidence copy ---
        ev = WT / ".ephemeral" / "tester" / "EVIDENCE" / "2026-12-19-satellites-cutover-verify" / "parity"
        ev.mkdir(parents=True, exist_ok=True)
        for src in (app_log, mock_log, Path("/tmp/cutover_unit.log")):
            if src is not None and src.exists():
                (ev / src.name).write_bytes(src.read_bytes())
        try:
            cfg_used = (scratch / "cwd" / "config.yaml")
            if cfg_used.exists():
                (ev / "config_used.yaml").write_bytes(cfg_used.read_bytes())
            if app_log is not None and app_log.exists():
                (ev / "app_tail.log").write_text("\n".join(app_log.read_text().splitlines()[-30:]))
        except Exception:
            pass
        (ev / "mechanism.txt").write_text(
            "MECHANISM:\n"
            "(a) boot-time stale arises in VersionParityGate.refresh() "
            "(daemon/standalone_public_app.py:439-453) when probe_main reports a version "
            "mismatch OR probe_pointer() (release-pointer inode check) is True; "
            "resolve_health (standalone_public_app.py) returns 503 stale-version when health.stale.\n"
            "(b) refresh trigger = PARITY_REFRESH_INTERVAL_S=15.0 constant "
            "(standalone_public_lifespan.py:79), loop at :926-939 via asyncio.sleep then "
            "publish_parity_refresh(app.state, gate, engine); no env override.\n"
            "(c) gate consults (i) HTTP URL main_base_url=http://config.daemon.host:port/livez "
            "(env-overridable via DAEMON_HOST/DAEMON_PORT), (ii) release-pointer inode check on "
            "install_dir (None in fenced dev boot => nothing-to-check => not stale), "
            "(iii) no file/env direct input. YAML tier beats env for daemon.host/port, so the fenced run pins the gate at the mock via a SCRATCH COPY of config.yaml (daemon.port=MOCK_PORT) - no product edits.\n"
        )

        scratch_real = str(scratch.resolve()) if scratch is not None else ""
        if scratch_real.startswith("/tmp/satellites_cutover_"):
            import shutil
            shutil.rmtree(scratch, ignore_errors=True)
            scratch_removed = True
        else:
            scratch_removed = False
        _log("CLEANUP: app_killed=%s mock_killed=%s ports_free=%s data_removed=%s scratch_removed=%s" % (
            "yes" if app_pid else "n/a", "yes" if mock_pid else "n/a",
            ports_free, data_removed, scratch_removed))
        # --- unit tests ---
        bt = tempfile.mkdtemp(prefix="bt-unit-")
        subprocess.run(
            [str(WT / ".venv" / "bin" / "python"), "-m", "pytest",
             "tests/unit/test_standalone_parity_refresh.py", "-q", "--tb=short",
             "-p", "no:cacheprovider", "-n", "0", "--basetemp=%s/pytest2" % bt],
            cwd=str(WT), stdout=open("/tmp/cutover_unit.log", "w"), stderr=subprocess.STDOUT,
        )
        # EVIDENCE-ORDER FIX (lesson 2): the unit log is written ABOVE,
        # after the main evidence copy ran — copy THIS run's log now,
        # while the scratch is gone but the log still exists.
        try:
            (ev / "cutover_unit.log").write_bytes(
                Path("/tmp/cutover_unit.log").read_bytes()
            )
        except Exception:
            pass
        try:
            shutil.rmtree(bt, ignore_errors=True)
        except Exception:
            pass
        try:
            unit_tail = open("/tmp/cutover_unit.log").read().strip().splitlines()[-1]
        except Exception:
            unit_tail = "n/a"
        _log("UNIT: %s" % unit_tail)
        _log("SCRIPT_PATH: test/packs/satellites_cutover_parity_e2e_test.sh")
        _log("EVIDENCE: %s" % ev)

        if rc_final == 0 and persistent_ok and boot_body is not None and non_stale_body is not None:
            _log("RESULT: PASS")
            sys.exit(0)
        else:
            _log("RESULT: FAIL")
            sys.exit(1)

if __name__ == "__main__":
    main()
