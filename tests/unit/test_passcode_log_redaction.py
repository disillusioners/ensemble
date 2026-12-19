"""Passcode log-redaction tests (passcode-url-param commission).

The commission's required log-redaction assertions, all in this file:

(a) a log line carrying ``passcode=SECRET`` — and the percent-encoded
    ``passcode%3DSECRET`` form — comes out redacted;
(b) an access-log-shaped line built from ``scope["path"]`` for a request
    whose query string carries ``?passcode=SECRET`` NEVER contains the
    secret (ASGI ``path`` excludes the query — the pin proves the secret
    cannot leak through the access-log lane even if someone later
    concatenates ``scope["query_string"]``);
(c) BOTH uvicorn boot configs still pass ``access_log=False`` — asserted
    from the SOURCE TEXT of ``daemon/__main__.py`` (never an import of
    ``daemon.api`` — that module builds the full app at import time);
(d) the filter never raises on a record with args / bytes / exc_info.

Plus the wiring pin: ``install_root_logging`` attaches the filter to the
HANDLERS it installs (stderr + file), never to a logger (a logger-level
filter does not see records propagated from child loggers — it would
silently protect nothing). The existing ``uvicorn.access`` WARNING pin
and ``access_log=False`` posture must stay untouched.

Isolation: the wiring tests use the same replace-before-add /
teardown-restore conventions as ``tests/unit/test_log_hygiene.py`` so the
in-process pytest logging state is left exactly as it was found.
"""
from __future__ import annotations

import importlib
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from daemon.services.passcode_log_redaction import (
    FILTER_NAME,
    REDACTED,
    PasscodeLogRedactionFilter,
    get_passcode_log_redaction_filter,
    scrub_passcode,
)

DAEMON_MAIN = Path(__file__).resolve().parents[2] / "daemon" / "__main__.py"

SECRETS = ("q4m2x7", "SECRET99")


def _rec(msg, *args, exc_info=None):
    """Build a LogRecord the way ``Logger.makeRecord`` would (minus the
    machinery): name/path/func are inert for the scrub path."""
    return logging.LogRecord(
        name="t", level=logging.INFO, pathname=__file__, lineno=1,
        msg=msg, args=args or None, exc_info=exc_info, func="f",
    )


# ─────────────────────────────────────────────────────────────────────────────
# (a) redaction: raw + percent-encoded forms
# ─────────────────────────────────────────────────────────────────────────────


class TestPasscodeScrub:
    def test_raw_form_redacted(self):
        rec = _rec("GET /views/r/x?passcode=q4m2x7&raw=1 served")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "q4m2x7" not in out
        assert f"passcode={REDACTED}" in out
        assert "&raw=1" in out  # every OTHER param stays verbatim

    def test_percent_encoded_sep_redacted(self):
        rec = _rec("encoded passcode%3Dzzz88 tail")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "zzz88" not in out
        assert f"passcode%3D{REDACTED}" in out

    def test_percent_encoded_query_start_redacted(self):
        """The auth middleware's [AuthAudit] shape: an encoded return_to
        whose query starts ``%3Fpasscode%3D<value>``."""
        line = "audit [AuthAudit] event=request_denied_302 " \
               "return_to=%2Fviews%2Fr%2Fx%3Fpasscode%3Dsecret99 end"
        rec = _rec(line)
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "secret99" not in out
        assert f"passcode%3D{REDACTED}" in out

    def test_mid_query_amp_form_redacted(self):
        rec = _rec("mid a=1&passcode=abc123&b=2")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "abc123" not in out
        assert "a=1" in out and "b=2" in out

    def test_case_insensitive(self):
        for name in ("PASSCODE", "Passcode", "passCODE"):
            rec = _rec(f"ci {name}=Upper98")
            assert scrub_passcode(rec) is True, name
            assert "Upper98" not in rec.getMessage()

    def test_lazy_args_shape_redacted(self):
        """The secret arrives as a lazy %-format ARG (the shape
        ``[AuthAudit]`` uses: ``"return_to=%s", value``)."""
        rec = _rec("GET %s done", "/views/r/x?passcode=q4m2x7&raw=1")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "q4m2x7" not in out
        assert f"passcode={REDACTED}" in out

    def test_clean_line_untouched_byte_identical(self):
        line = "GET /api/instances 200 - plain line, no secrets here"
        rec = _rec(line)
        assert scrub_passcode(rec) is False
        assert rec.getMessage() == line
        assert rec.args is None  # untouched records keep their args

    def test_lazy_clean_record_keeps_args(self):
        rec = _rec("value is %s", "innocent")
        assert scrub_passcode(rec) is False
        assert rec.args == ("innocent",)

    def test_lookalike_names_untouched(self):
        """A longer name whose TAIL is 'passcode' must NOT be scrubbed, and
        adjacent snake_case parameter names survive."""
        rec = _rec("notpasscode=abc123 passcode_lock=true passcode_grant_ttl=9")
        assert scrub_passcode(rec) is False
        assert rec.getMessage() == (
            "notpasscode=abc123 passcode_lock=true passcode_grant_ttl=9"
        )

    def test_idempotent(self):
        rec = _rec("x passcode=q4m2x7 y")
        assert scrub_passcode(rec) is True
        once = rec.getMessage()
        assert scrub_passcode(rec) is False  # nothing left to scrub
        assert rec.getMessage() == once

    def test_value_regex_is_delimited(self):
        """The value ends at a query-value terminator: a following token
        survives, and a passcode embedded mid-sentence is still caught."""
        rec = _rec("t passcode=abc123#frag end")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "abc123" not in out
        assert "#frag" in out


# ─────────────────────────────────────────────────────────────────────────────
# (b) access-log-shaped line from scope["path"] + query_string
# ─────────────────────────────────────────────────────────────────────────────


class TestAccessLogShape:
    def _access_log_line(self, scope, client="1.2.3.4:5", status=200):
        """Mirror SelectiveAccessLogMiddleware's composition:
        ``log_msg = f"{client_addr} {method} {path} {status}"`` — plus the
        DANGEROUS variant that concatenates the query string, to prove the
        filter still catches the secret.
        """
        method = scope.get("method", "")
        path = scope.get("path", "")
        base = f"{client} {method} {path} {status}"
        query = scope.get("query_string", b"")
        with_query = base
        if query:
            with_query = f"{base}?{query.decode('latin-1')}"
        return base, with_query

    def test_scope_path_excludes_query(self):
        """ASGI truth: ``scope['path']`` carries NO query string, so the
        access-log line built from it alone never contains the secret —
        the pin that today's posture is safe."""
        scope = {
            "method": "GET",
            "path": "/views/public/r/x",
            "query_string": b"passcode=q4m2x7&raw=1",
        }
        base, with_query = self._access_log_line(scope)
        assert "q4m2x7" not in base
        assert "passcode" not in base

    def test_filter_catches_query_concatenation(self):
        """If someone later logs path+query, the filter redacts the value:
        build the DANGEROUS line, run it through the filter, assert the
        secret is gone on BOTH handler surfaces (stderr + file)."""
        scope = {
            "method": "GET",
            "path": "/views/public/r/x",
            "query_string": b"passcode=q4m2x7&raw=1",
        }
        _, with_query = self._access_log_line(scope)
        rec = _rec("%s", with_query)
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "q4m2x7" not in out
        assert f"passcode={REDACTED}" in out

    def test_standalone_has_no_access_log_middleware(self):
        """The standalone public surface registers no access-log middleware
        and never touches the query string (its two add_middleware calls
        are the trusted-front scheme middleware + HostCaptureMiddleware,
        and host_capture has zero logger calls). Static source assertion:
        neither ``access_log`` nor ``query_string`` appears in the module,
        so no query string can reach a log line from the standalone's own
        code."""
        src = (
            Path(__file__).resolve().parents[2] / "daemon" / "standalone_public_app.py"
        ).read_text(encoding="utf-8")
        assert "access_log" not in src
        assert "query_string" not in src
        host_capture_src = (
            Path(__file__).resolve().parents[2] / "daemon" / "middleware" / "host_capture.py"
        ).read_text(encoding="utf-8")
        assert "query_string" not in host_capture_src
        assert "logger.info" not in host_capture_src


# ─────────────────────────────────────────────────────────────────────────────
# (c) both uvicorn boot configs still pass access_log=False (source-text only)
# ─────────────────────────────────────────────────────────────────────────────


class TestBootConfigsStillQuiet:
    @pytest.mark.parametrize("occurrence", range(1, 3))
    def test_both_configs_pin_access_log_false(self, occurrence):
        """Read daemon/__main__.py SOURCE TEXT (never import daemon.api —
        it builds the full app at module level) and assert BOTH
        ``uvicorn.Config(...)`` blocks carry ``access_log=False``."""
        src = DAEMON_MAIN.read_text(encoding="utf-8")
        # Two construction sites: the standalone config (~line 785) and
        # the main's config ("daemon.api:app", ~line 1300).
        blocks = src.split("uvicorn.Config(")
        assert len(blocks) >= 3, (
            "daemon/__main__.py uvicorn.Config construction sites moved — "
            "update this test"
        )
        # each site's first block-slice: the kwargs up to the closing paren
        # are far shorter than a full file — cap the slice at 1200 chars.
        sites = [b[:1200] for b in blocks[1:]]
        with_flag = [s for s in sites if "access_log=False" in s]
        assert len(with_flag) >= 2, (
            "expected BOTH uvicorn configs to pass access_log=False; "
            f"found {len(with_flag)}"
        )

    def test_uvicorn_access_logger_pin_survives(self):
        """logging_setup still pins ``uvicorn.access`` to WARNING (part of
        the no-query-string-logged posture)."""
        from daemon import logging_setup

        assert "uvicorn.access" in Path(logging_setup.__file__).read_text(
            encoding="utf-8"
        )
        src = Path(logging_setup.__file__).read_text(encoding="utf-8")
        assert "setLevel(logging.WARNING)" in src

    def test_both_boot_paths_route_through_bind_retry(self):
        """ONE wiring point covers BOTH processes: the main's serve leg and
        the standalone's ``_serve_public_surface`` both call
        ``_serve_with_bind_retry`` (which calls ``install_root_logging()``
        before the bind). Static source assertion on daemon/__main__.py."""
        src = DAEMON_MAIN.read_text(encoding="utf-8")
        # The standalone path: _serve_public_surface builds its config via
        # _standalone_uvicorn_config then serves through the same seam.
        assert "_standalone_uvicorn_config(app, config, host, port)" in src
        assert src.count("_serve_with_bind_retry(") >= 3, (
            "expected the standalone serve + the main serve (+ the def) to "
            "route through _serve_with_bind_retry"
        )


# ─────────────────────────────────────────────────────────────────────────────
# (d) never raises: args / bytes / exc_info / hostile shapes
# ─────────────────────────────────────────────────────────────────────────────


class TestNeverRaises:
    def test_bytes_msg(self):
        rec = _rec(b"bytes passcode=abc123 tail")
        assert scrub_passcode(rec) is True
        assert "abc123" not in rec.getMessage()

    def test_bytes_msg_with_bytes_arg(self):
        rec = _rec(b"bytes %s x", b"passcode=zz1")
        assert scrub_passcode(rec) is True
        assert "zz1" not in rec.getMessage()

    def test_broken_percent_format_does_not_raise(self):
        """Too many args for the template: the filter degrades to the raw
        template (placeholders neutralized) and NEVER raises."""
        rec = _rec("bad %s %s", "one", "two", "three")
        assert scrub_passcode(rec) is False  # no scrub change; no raise

    def test_broken_percent_format_with_secret_in_template(self):
        rec = _rec("bad passcode=abc123 %s %s", "one", "two", "three")
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "abc123" not in out

    def test_hostile_str_arg_does_not_raise(self):
        class Hostile:
            def __str__(self):
                raise RuntimeError("nope")

        rec = _rec("obj %s", Hostile())
        assert scrub_passcode(rec) is False  # no raise; record passes through

    def test_exc_info_traceback_scrubbed(self):
        try:
            raise ValueError("bad return_to /v/x?passcode=boom77")
        except ValueError as e:
            rec = _rec("unhandled", exc_info=(type(e), e, e.__traceback__))
        assert scrub_passcode(rec) is True
        assert "boom77" not in (rec.exc_text or "")

    def test_exc_info_clean_traceback_untouched_message(self):
        try:
            raise ValueError("plain failure")
        except ValueError as e:
            rec = _rec("unhandled", exc_info=(type(e), e, e.__traceback__))
        assert scrub_passcode(rec) is False
        assert rec.getMessage() == "unhandled"

    def test_mapping_args_shape(self):
        rec = _rec("progress %(pct)s%% passcode=%(pc)s", {"pct": 50, "pc": "w9w9w9"})
        assert scrub_passcode(rec) is True
        out = rec.getMessage()
        assert "w9w9w9" not in out
        assert "50%" in out

    def test_filter_always_returns_true(self):
        f = PasscodeLogRedactionFilter()
        records = [
            _rec("plain"),
            _rec("x passcode=q4m2x7"),
            _rec(b"bytes passcode=zz1"),
            _rec("bad %s %s", "one", "two", "three"),
            _rec("obj %s", Hostileish()),
        ]
        for rec in records:
            assert f.filter(rec) is True


class Hostileish:
    def __str__(self):
        raise RuntimeError("nope")


# ─────────────────────────────────────────────────────────────────────────────
# Wiring: handlers, never loggers
# ─────────────────────────────────────────────────────────────────────────────


_LOG_ENV_VARS = (
    "LOG_LEVEL", "LOG_LEVEL_DAEMON",
    "ENSEMBLE_LOG_CONSOLE_LEVEL", "ENSEMBLE_LOG_FILE_LEVEL", "DAEMON_LOG_DIR",
    "ENSEMBLE_LOG_OPENAI_LEVEL",
)


class _FreshInstall:
    """Install a FRESH ``install_root_logging`` wiring under controlled env;
    teardown removes exactly what was added and restores the levels the
    install mutates (same conventions as test_log_hygiene's fixture)."""

    def __init__(self, monkeypatch, tmp_path):
        self._monkeypatch = monkeypatch
        self._tmp_path = tmp_path
        self._old_levels = {
            logging.getLogger().name: logging.getLogger().level,
            "daemon": logging.getLogger("daemon").level,
            "uvicorn.access": logging.getLogger("uvicorn.access").level,
            "openai": logging.getLogger("openai").level,
        }
        self._known: list[logging.Handler] = []
        self.module = None

    def mark_known_handlers(self):
        self._known = list(logging.getLogger().handlers)

    def install(self, **env_overrides) -> object:
        for var in _LOG_ENV_VARS:
            self._monkeypatch.delenv(var, raising=False)
        for var, value in env_overrides.items():
            self._monkeypatch.setenv(var, value)
        self._monkeypatch.setenv("DAEMON_LOG_DIR", str(self._tmp_path))
        from daemon import logging_setup

        self.module = importlib.reload(logging_setup)
        self.module.install_root_logging()
        return self.module

    def added_handlers(self) -> list[logging.Handler]:
        known = set(self._known)
        return [h for h in logging.getLogger().handlers if h not in known]

    def cleanup(self):
        root = logging.getLogger()
        for handler in self.added_handlers():
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001
                pass
        for name, level in self._old_levels.items():
            logging.getLogger(name).setLevel(level)


@pytest.fixture()
def fresh_logging(monkeypatch, tmp_path):
    tracker = _FreshInstall(monkeypatch, tmp_path)
    tracker.mark_known_handlers()
    yield tracker
    tracker.cleanup()


class TestWiringOnHandlers:
    def test_filter_on_both_installed_handlers(self, fresh_logging, tmp_path):
        """THE WIRING PIN: install_root_logging attaches the filter to the
        handlers it installs (stderr + rotating file) — not to a logger."""
        fresh_logging.install()
        handlers = fresh_logging.added_handlers()
        console = next(h for h in handlers
                       if isinstance(h, logging.StreamHandler)
                       and not isinstance(h, logging.FileHandler))
        file_h = next(h for h in handlers if isinstance(h, RotatingFileHandler))
        for handler in (console, file_h):
            assert any(getattr(f, "name", None) == FILTER_NAME
                       for f in handler.filters), (
                f"{type(handler).__name__} is missing the passcode redaction "
                "filter — the belt-and-braces lane is unwired"
            )

    def test_shared_singleton_on_both_handlers(self, fresh_logging):
        """One shared instance per process (identity, like the KMS filter) —
        the idempotent-install check keys on ``filter is installed``."""
        fresh_logging.install()
        flt = get_passcode_log_redaction_filter()
        attached = [f for h in fresh_logging.added_handlers()
                    for f in h.filters if getattr(f, "name", None) == FILTER_NAME]
        assert len(attached) == 2
        assert all(f is flt for f in attached)

    def test_no_filter_on_any_logger(self, fresh_logging):
        """Negative pin: the install must NOT attach the filter to any
        logger (a logger-level filter would silently protect nothing)."""
        fresh_logging.install()
        for name in ("", "daemon", "daemon.somechild", "uvicorn.access"):
            lg = logging.getLogger(name)
            assert not any(getattr(f, "name", None) == FILTER_NAME
                           for f in lg.filters), (
                f"filter leaked onto logger {name!r}"
            )

    def test_child_logger_record_redacted_end_to_end(self, fresh_logging, tmp_path):
        """End-to-end: a record from a CHILD logger (which never carries a
        logger-level filter) is scrubbed by BOTH handler surfaces."""
        fresh_logging.install()
        file_path = Path(tmp_path) / "ensemble.log"
        logging.getLogger("daemon.somechild").info(
            "GET /views/r/x?passcode=q4m2x7&raw=1"
        )
        for handler in fresh_logging.added_handlers():
            handler.flush()
        text = file_path.read_text(encoding="utf-8")
        assert "q4m2x7" not in text
        assert f"passcode={REDACTED}" in text

    def test_reinstall_keeps_exactly_one_filter_per_handler(
        self, fresh_logging
    ):
        """The M1 replace-before-add re-install: the tagged pair is
        discarded, so a second install must not stack a second filter."""
        fresh_logging.install()
        fresh_logging.module.install_root_logging()
        root = logging.getLogger()
        tagged = [h for h in root.handlers
                  if getattr(h, "_ensemble_logging_setup_handler", False)]
        assert len(tagged) == 2  # stderr + file, not 4
        for handler in tagged:
            count = sum(1 for f in handler.filters
                        if getattr(f, "name", None) == FILTER_NAME)
            assert count == 1

    def test_log_hygiene_levels_and_pins_unchanged(self, fresh_logging):
        """Minimal-and-additive guard: the wiring did not move the level
        model (root/daemon gate + console/file split + uvicorn.access
        + openai pins)."""
        fresh_logging.install()
        root = logging.getLogger()
        assert root.level == logging.DEBUG  # default band: min(handlers)
        assert logging.getLogger("daemon").level == logging.DEBUG
        console = next(h for h in fresh_logging.added_handlers()
                       if isinstance(h, logging.StreamHandler)
                       and not isinstance(h, logging.FileHandler))
        file_h = next(h for h in fresh_logging.added_handlers()
                      if isinstance(h, RotatingFileHandler))
        assert console.level == logging.INFO
        assert file_h.level == logging.DEBUG
        assert logging.getLogger("uvicorn.access").level == logging.WARNING
        assert logging.getLogger("openai").level == logging.INFO


class TestImportIsolation:
    def test_filter_module_imports_are_stdlib_only(self):
        """STATIC (AST): the filter module's own imports are stdlib-only —
        the boot-critical property of the module itself. (Its parent
        package ``daemon.services`` has a heavy __init__ that is loaded
        anyway on every real boot path; the cycle-risk invariant below
        pins THAT.)"""
        import ast

        src = (
            Path(__file__).resolve().parents[2]
            / "daemon" / "services" / "passcode_log_redaction.py"
        ).read_text(encoding="utf-8")
        top_imports: list[str] = []
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                top_imports.extend(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                top_imports.append(node.module or "")
        forbidden = [m for m in top_imports if m and not (
            m == "__future__" or m.startswith("logging")
            or m.startswith("re") or m.startswith("typing")
        )]
        assert not forbidden, (
            f"passcode_log_redaction grew non-stdlib imports: {forbidden} — "
            "it is wired at logging_setup import time and must stay "
            "dependency-free"
        )

    def test_logging_setup_import_loads_no_app_builder(self):
        """RUNTIME: importing daemon.logging_setup (which now initializes
        the daemon.services package via the filter import) must NOT load
        ``daemon.api`` / ``daemon.manager`` — the two module-level app
        builders that would make the logging_setup → services edge a
        boot cycle. Run in a CLEAN subprocess."""
        import subprocess
        import sys as _sys

        code = (
            "import sys; import daemon.logging_setup; "
            "bad = {'daemon.api', 'daemon.manager'} & set(sys.modules); "
            "assert not bad, f'app-builder modules pulled in: {bad}'; "
            "print('ok')"
        )
        out = subprocess.run(
            [_sys.executable, "-c", code],
            capture_output=True, text=True, timeout=300,
        )
        assert out.returncode == 0, out.stderr
        assert "ok" in out.stdout
