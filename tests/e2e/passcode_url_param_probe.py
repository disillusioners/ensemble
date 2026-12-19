#!/usr/bin/env python3
"""FENCED real-app probe — the passcode-as-a-URL-param entry lane.

``passcode-url-param`` (2026-12-19). This probe boots a REAL FastAPI
app — the REAL ``daemon.routers.live_views.build_router()`` over the
REAL ``LiveViewsService`` + ``ViewPasscodeService`` + ``VerifyRateLimiter``
— on a TEMP file-backed SQLite with a FRESHLY generated Fernet key, on
a FREE port, inside its OWN process, and drives it over real HTTP.

Modeled on the proven pattern in ``tests/browser/serve_qa_fixture.py``
(the per-variable Postgres env scrub + the SQLite-backend assertion +
the fresh Fernet key + the temp workdir).

WHAT IT PROVES (each leg prints its OBSERVED status code):

1. ``GET <page>?passcode=<good>``  → 303 + ``Set-Cookie: view_grant``
   + ``Location`` == the QUERYLESS public path.
2. ``GET <clean url>`` with that cookie → 200 with the CONTENT (no
   gate form ⇒ the one-time link is consumed exactly once, no loop).
3. NEGATIVE CONTROL — wrong passcode → 200 gate form AND the strike
   counter incremented.
4. NEGATIVE CONTROL — missing param → 200 gate form, NO strike.
5. NEGATIVE CONTROL — a locked row → 200 locked page, NO increment.
6. REDACTION — the passcode never appears in the probe's own captured
   log output (nor in a body / header / redirect).

FENCES (this probe NEVER touches the live system):

* The live daemon is NEVER contacted — the app is built in-process and
  served on a FREE port bound to ``127.0.0.1`` only.
* The live database is NEVER contacted — the engine is a TEMP
  file-backed SQLite, and the backend is ASSERTED (a non-SQLite
  backend aborts the probe).
* The live encryption key is NEVER read — the cipher is built on a
  FRESHLY generated Fernet key.
* ``env -u POSTGRES_*`` is a SILENT NO-OP (bash does not glob env
  names), so the Postgres-shaped variables are scrubbed ONE BY ONE,
  by name, BEFORE the daemon is imported.
* NO live passcode is ever written anywhere: the passcodes the probe
  mints are generated in-process, in the temp database, and are NEVER
  printed (only their LENGTH is reported).

USAGE::

    PYTHONPATH=<worktree> .venv/bin/python tests/e2e/passcode_url_param_probe.py

Exit code 0 = every leg passed; 1 = a leg failed.
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

# ── import the daemon tree THIS file lives in ──────────────────────
#
# The repo's venv carries an EDITABLE install that points at some
# OTHER worktree, so a plain ``import daemon`` would silently probe a
# different tree's code. The worktree root goes FIRST on sys.path and
# the resolved module paths are asserted below — a probe that proves
# the wrong tree is worse than no probe.
_TREE_ROOT = Path(__file__).resolve().parents[2]
if str(_TREE_ROOT) not in sys.path:
    sys.path.insert(0, str(_TREE_ROOT))


# ── MA-9: THE POSTGRES FLIP IS A LIVE-DATA HAZARD ────────────────
#
# The daemon AUTO-DETECTS Postgres from the environment
# (``POSTGRES_HOST`` + ``POSTGRES_DB`` ⇒ ``database="postgres"``),
# so an ambient Postgres variable would point the probe at a REAL
# database.
#
# THE SCRUB IS PER-VARIABLE, NEVER A GLOB: ``env -u POSTGRES_*`` is a
# silent NO-OP in bash (bash does not glob env names), so a scrub that
# "names a family" removes NOTHING. Every variable is named here and
# popped one by one, BEFORE the daemon is imported.
#
# NAMES only — a value is never read, printed or fingerprinted.
POSTGRES_ENV_VARS: tuple[str, ...] = (
    # the postgres surface the daemon auto-detects on
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_URL",
    # the sqlalchemy-style URL forms
    "DATABASE_URL",
    "DATABASE_URL_SYNC",
    "DATABASE_URL_ASYNC",
    "DATABASE_URL_ADMIN",
    # the libpq variables (PG*)
    "PGHOST",
    "PGPORT",
    "PGDATABASE",
    "PGUSER",
    "PGPASSWORD",
    "PGSERVICE",
    "PGPASSFILE",
    "PGSSLMODE",
    "PGOPTIONS",
    "PGCONNECT_TIMEOUT",
    "PGAPPNAME",
)

#: The variables this process actually removed — the probe's audit
#: trail (names only; a value is never printed).
SCRUBBED_ENV_VARS: list[str] = []


def _scrub_postgres_env() -> list[str]:
    """Remove the Postgres-shaped env vars — PER VARIABLE, before boot."""
    removed: list[str] = []
    for name in POSTGRES_ENV_VARS:
        if name in os.environ:
            os.environ.pop(name, None)
            removed.append(name)
    for name in removed:
        if name not in SCRUBBED_ENV_VARS:
            SCRUBBED_ENV_VARS.append(name)
    return removed


def _assert_sqlite_backend(engine, label: str) -> str:
    """Assert an engine is SQLite; return its backend name.

    A non-SQLite backend ABORTS the probe (SystemExit) — the probe's
    whole claim is that it drives the lane on its OWN file-backed
    SQLite, never on a real database.
    """
    backend = engine.url.get_backend_name()
    if backend != "sqlite":
        raise SystemExit(
            "passcode_url_param_probe: refusing to boot on a non-SQLite "
            f"backend — {label}: backend={backend!r} url={engine.url!r}. "
            "The probe MUST run on its own file-backed SQLite; an ambient "
            "POSTGRES_* / DATABASE_URL / PG* variable would point the "
            "public surface at a real database."
        )
    return backend


def _assert_tree() -> dict:
    """Fail loudly unless the imported daemon modules come from THIS tree."""
    import daemon
    from daemon.routers import live_views
    from daemon.services import view_passcode_service

    resolved = {
        "daemon": str(Path(daemon.__file__).resolve()),
        "live_views": str(Path(live_views.__file__).resolve()),
        "view_passcode_service": str(
            Path(view_passcode_service.__file__).resolve()
        ),
    }
    for name, path in resolved.items():
        if not path.startswith(str(_TREE_ROOT)):
            raise SystemExit(
                "passcode_url_param_probe: refusing to probe code from "
                f"another tree — {name}={path} is outside {_TREE_ROOT}."
            )
    return resolved


def _free_port() -> int:
    """Return a FREE TCP port on the loopback interface."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ── the captured log output (the redaction leg reads this) ────────

#: Every log line the probe captured (the daemon's own log stream).
CAPTURED_LOG: list[str] = []


class _LogCapture:
    """Capture the daemon's log output into :data:`CAPTURED_LOG`.

    A ``logging.Handler`` on the ``daemon`` logger hierarchy — the
    probe asserts the secret never reaches a log line (the redaction
    leg). The handler is attached to the ROOT logger so EVERY daemon
    logger (the router's ``daemon.routers.live_views``) lands here.
    """

    def __init__(self) -> None:
        import logging

        self._logging = logging
        self._handler = logging.Handler()
        self._handler.emit = self._emit  # type: ignore[method-assign]
        root = logging.getLogger()
        root.addHandler(self._handler)
        # The daemon's logger hierarchy must be at INFO for the deny
        # line to be emitted at all.
        logging.getLogger("daemon").setLevel(logging.INFO)
        self._root = root
        self._prev_level = root.level
        root.setLevel(logging.INFO)

    def _emit(self, record) -> None:  # noqa: ANN001
        try:
            CAPTURED_LOG.append(record.getMessage())
        except Exception:  # pragma: no cover — a capture failure never fails the probe
            pass

    def close(self) -> None:
        self._root.removeHandler(self._handler)
        self._root.setLevel(self._prev_level)


# ── the probe ─────────────────────────────────────────────────────


def _run_probe() -> int:
    """Boot the app + drive every leg. Returns the exit code."""
    import httpx
    import uvicorn
    from cryptography.fernet import Fernet
    from fastapi import FastAPI
    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.repositories.view_passcodes.models import (  # noqa: F401
        LiveViewPasscode,
        LiveViewPasscodeAudit,
    )
    from daemon.routers.live_views import build_router
    from daemon.services.live_views import LiveViewsService
    from daemon.services.view_passcode_service import (
        ViewPasscodeCipher,
        ViewPasscodeService,
        VerifyRateLimiter,
    )

    failures: list[str] = []

    def check(label: str, ok: bool, detail: str = "") -> None:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {label}{(' — ' + detail) if detail else ''}")
        if not ok:
            failures.append(label)

    # ── the workdir + the storage ────────────────────────────────
    workdir = Path(tempfile.mkdtemp(prefix="passcode-param-probe-"))
    reports_dir = workdir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    page_rel = "probe.html"
    page_body = "<h1>Probe Page</h1>\n"
    (reports_dir / page_rel).write_text(page_body, encoding="utf-8")
    db_path = workdir / "probe.db"
    engine = create_engine(f"sqlite:///{db_path}")
    db_backend = _assert_sqlite_backend(engine, "probe.engine")
    SQLModel.metadata.create_all(engine)

    # A FRESH Fernet key — the live SYSTEM_ENCRYPTION_KEY is never
    # read, and the probe's own key never leaves the process.
    cipher = ViewPasscodeCipher(Fernet.generate_key())
    passcode_service = ViewPasscodeService(engine=engine, cipher=cipher)
    limiter = VerifyRateLimiter(capacity=50, refill_per_minute=50)

    live_views_service = LiveViewsService(
        config=LiveViewsConfig(
            enabled=True,
            roots={
                "reports": LiveViewsRootConfig(
                    type="filesystem",
                    path=str(reports_dir.resolve()),
                    allowed_extensions=["html"],
                    description="passcode-param probe root (temp dir)",
                )
            },
        )
    )

    app = FastAPI(title="passcode-url-param probe")
    app.include_router(build_router())
    app.state.live_views_service = live_views_service
    app.state.view_passcode_service = passcode_service
    app.state.view_passcode_cipher = cipher
    app.state.view_passcode_grant_ttl_seconds = 86400
    app.state.verify_rate_limiter = limiter

    # ── mint the rows ────────────────────────────────────────────
    mint = passcode_service.mint("reports", page_rel, None)
    good_code = mint.passcode
    # A second row for the LOCKED leg (minted + locked through the
    # REAL service surface).
    locked_rel = "locked.html"
    (reports_dir / locked_rel).write_text("<h1>Locked</h1>\n", encoding="utf-8")
    passcode_service.mint("reports", locked_rel, None)
    from sqlmodel import Session, select

    with Session(engine) as session:
        locked_row = session.exec(
            select(LiveViewPasscode).where(
                LiveViewPasscode.root_name == "reports",
                LiveViewPasscode.rel_path == locked_rel,
            )
        ).one()
        locked_row.locked = True
        session.add(locked_row)
        session.commit()

    # ── boot the app on a FREE loopback port ─────────────────────
    host = "127.0.0.1"
    port = _free_port()
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30.0
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise SystemExit("passcode_url_param_probe: the app never started")
    base = f"http://{host}:{port}"
    print(f"probe_base={base}")
    print(f"probe_db_backend={db_backend}")
    print(f"probe_db_path={db_path}")

    page_path = f"/views/public/reports/{page_rel}"
    locked_path = f"/views/public/reports/{locked_rel}"

    capture = _LogCapture()
    try:
        with httpx.Client(base_url=base, follow_redirects=False) as client:
            # ── LEG 1: the good passcode via the URL param ──────
            resp = client.get(f"{page_path}?passcode={good_code}")
            print(f"leg1_get_with_good_param_status={resp.status_code}")
            set_cookie = resp.headers.get("set-cookie", "")
            location = resp.headers.get("location", "")
            check(
                "leg1: 303 on a good passcode param",
                resp.status_code == 303,
                f"status={resp.status_code}",
            )
            check(
                "leg1: the grant cookie is minted",
                "view_grant=" in set_cookie,
                f"set_cookie_name_present={'view_grant=' in set_cookie}",
            )
            check(
                "leg1: Location is the queryless public path",
                location == page_path,
                f"location={location!r}",
            )
            check(
                "leg1: the passcode is NOT echoed anywhere",
                good_code not in resp.text
                and good_code not in location
                and good_code not in set_cookie,
            )
            cookie_path_attrs = [
                part.strip()
                for part in set_cookie.split(";")
                if part.strip().lower().startswith("path=")
            ]
            check(
                "leg1: the cookie Path is the queryless path",
                cookie_path_attrs == [f"Path={page_path}"],
                f"path_attrs={cookie_path_attrs}",
            )

            # ── LEG 2: the clean URL with that cookie ───────────
            # httpx does not SEND a Secure cookie over http://, so
            # the jar is re-seeded exactly as a browser would store
            # it (the browser DOES store it on a loopback origin).
            token = set_cookie.split(";")[0].split("=", 1)[1]
            client.cookies.clear()
            client.cookies.set("view_grant", token, path=page_path)
            served = client.get(page_path)
            print(f"leg2_get_clean_url_with_cookie_status={served.status_code}")
            check(
                "leg2: 200 with the CONTENT on the clean URL",
                served.status_code == 200
                and "Probe Page" in served.text
                and "<form" not in served.text.lower(),
                f"status={served.status_code}",
            )

            # ── LEG 3: NEGATIVE CONTROL — a wrong passcode ──────
            client.cookies.clear()
            wrong = client.get(f"{page_path}?passcode=wrong-code-probe")
            print(f"leg3_get_with_wrong_param_status={wrong.status_code}")
            row = passcode_service.get_row("reports", page_rel)
            check(
                "leg3: the wrong param renders the gate form (200)",
                wrong.status_code == 200
                and "<form" in wrong.text.lower(),
                f"status={wrong.status_code}",
            )
            check(
                "leg3: the strike counter incremented",
                row is not None and row.failed_attempts == 1,
                f"failed_attempts={row.failed_attempts if row else None}",
            )

            # ── LEG 4: NEGATIVE CONTROL — a missing param ───────
            missing = client.get(page_path)
            print(f"leg4_get_without_param_status={missing.status_code}")
            row = passcode_service.get_row("reports", page_rel)
            check(
                "leg4: the missing param renders the gate form (200)",
                missing.status_code == 200
                and "<form" in missing.text.lower(),
                f"status={missing.status_code}",
            )
            check(
                "leg4: the missing param consumed NO strike",
                row is not None and row.failed_attempts == 1,
                f"failed_attempts={row.failed_attempts if row else None}",
            )

            # ── LEG 5: NEGATIVE CONTROL — a locked row ──────────
            locked = client.get(f"{locked_path}?passcode={good_code}")
            print(f"leg5_get_locked_row_status={locked.status_code}")
            locked_row_after = passcode_service.get_row("reports", locked_rel)
            check(
                "leg5: the locked row renders the locked page (200)",
                locked.status_code == 200
                and "<form" not in locked.text.lower(),
                f"status={locked.status_code}",
            )
            check(
                "leg5: the locked row consumed NO increment",
                locked_row_after is not None
                and locked_row_after.failed_attempts == 0,
                "failed_attempts="
                f"{locked_row_after.failed_attempts if locked_row_after else None}",
            )

            # ── LEG 6: the REDACTION leg ────────────────────────
            log_text = "\n".join(CAPTURED_LOG)
            check(
                "leg6: the passcode never reaches the log output",
                good_code not in log_text,
                f"captured_log_lines={len(CAPTURED_LOG)}",
            )
            check(
                "leg6: the deny log line carries the counter snapshot",
                "attempts=1" in log_text,
            )
    finally:
        capture.close()
        server.should_exit = True
        thread.join(timeout=15)
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)

    print("---")
    if failures:
        print(f"PROBE RESULT: FAIL ({len(failures)} leg(s) failed)")
        for name in failures:
            print(f"  failed: {name}")
        return 1
    print("PROBE RESULT: PASS (every leg observed the expected shape)")
    return 0


def main(argv: list[str] | None = None) -> int:
    # The scrub runs FIRST — before the daemon is imported, before the
    # config is read, before any engine is provisioned. Per-variable
    # (never a glob).
    scrubbed = _scrub_postgres_env()
    resolved = _assert_tree()
    print(
        "scrubbed_env_vars="
        + (",".join(scrubbed) if scrubbed else "none"),
    )
    for name, path in sorted(resolved.items()):
        print(f"module {name}={path}")
    code = _run_probe()
    print("scrubbed_env_vars_audit=" + (",".join(scrubbed) if scrubbed else "none"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
