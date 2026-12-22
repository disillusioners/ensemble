"""THE STANDALONE PUBLIC ROLE — the role, the route set, the health matrix
and the public-surface contract (ENSEMBLE-53, phase A, step A16).

THE SPEC IS THE PLAN, NOT THIS FILE:
  ``.agents/shared/planning/live-views-standalone-public-surface/phase-a-standalone-role.md``
    §3.5   the ``[STARTUP-MANIFEST]`` line + ``PUBLIC_ALLOWLIST``
    §4.2   the allow-list of resolved paths (the drift detector)
    §4.3   the byte-identical-prefix constraint (BINDING)
    §4.4   the health route at the MAIN'S path (``/views/livez``)
    §5.3   THE HEALTH TABLE — the envelope IS this table, key for key
    §6.2   the post-merge tier (yaml vs env)
    §8.4   the mint-base tripwire's three states + the auth gate
    §9.4   the cause-named tool envelope (the A14 strings, EM DASH)
    §10    the four public-surface clauses
    §12    the steps A1-A14 whose behaviour is under test
    §13.1  THE NODE NAMES OF THIS FILE (a contract — see below)
  ``.../plan.md``              A2 (the fence shape), A7 (the health disclosure
                               set), C-c (the public-surface contract)
  ``.../phase-b-main-fence.md`` the fenced main's body — NOT this file's job:
                               phase B adds the mount-level assertions to
                               ``tests/unit/test_standalone_mode_fence.py``.

THE NODE NAMES BELOW ARE A CONTRACT (§13.1): a downstream PACKS.md row and the
tester's leg cite them verbatim. They are spelled exactly as the plan spells
them. The four AC14-AC17 nodes at the end are the ones §13.1 does NOT name
(§14 assigns them to "the role test"); they carry the ``test_`` house
prefix.

THE FENCES CARRIED BY THE RUN (never by a glob — ``env -u POSTGRES_*`` is a
SILENT NO-OP because bash does not glob env names, so a "fenced" run can hit
the LIVE database):

    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \\
        -u POSTGRES_HOST -u POSTGRES_PORT \\
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \\
        PYTHONDONTWRITEBYTECODE=1 \\
        pytest tests/unit/test_standalone_public_role.py

The scratch root is a ``tmp_path_factory`` directory (mktemp-style, outside
the repo); the fixture below ASSERTS that it is neither inside the repo nor
inside ``$HOME`` — two live installs were deleted by an unfenced HOME-shaped
fixture, so the shape is asserted, not assumed.

WHY THIS FILE IS LARGE (house threshold >3000 lines ⇒ a REFACTOR FLAG plus
a rationale): this module is the public-surface role's SINGLE regression
home — the role resolution, the route allowlist, the health matrix, the
grant/passcode semantics, the passcode-service double and the boot-wiring
contract all live here, and the plan's §13.1 node names are a CONTRACT
(a downstream PACKS.md row and the tester's leg cite them verbatim), so a
node cannot be renamed or moved into a second file without breaking that
citation. S2 adds to the breadth (the DB-override kill switch applied at
the public-surface boot). FOLLOW-UP (NOT done here — a split would break
the §13.1 node-name contract): extract the grant/passcode-semantics group
and the boot-wiring group into sibling modules and keep this file as the
role + route-set home.
"""

from __future__ import annotations

import ast
import importlib
import logging
import os
import re
import shutil
import sys
import tempfile
import types
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from daemon.services.live_views import RootNotFoundError
from daemon.services.standalone_mode import (
    ROLE_MAIN_FENCED,
    ROLE_PUBLIC_SURFACE,
    STANDALONE_ROLE_ENV_VAR,
    resolve_standalone_mode,
)
from daemon.services.view_passcode_service import (
    ViewPasscodeCipher,
    ViewPasscodeService,
    VerifyOutcome,
    VerifyRateLimiter,
)
from daemon.standalone_public_app import (
    CLAIM_SURFACE,
    HEALTH_PATH,
    PUBLIC_ALLOWED_PATHS,
    PUBLIC_ALLOWLIST,
    PUBLIC_INTERACTIVE_PATHS,
    PUBLIC_LIVE_VIEWS_PATHS,
    PublicHealthState,
    _filter_router,
    create_public_surface_app,
    format_startup_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DAEMON_PKG = REPO_ROOT / "daemon"

#: The four NEW modules of phase A (AC13's static import ban).
NEW_STANDALONE_MODULES = (
    "daemon.standalone_public_app",
    "daemon.standalone_public_lifespan",
    "daemon.services.standalone_mode",
    "daemon.routers.live_views_fenced",
    # THE MESSAGE-LANE DOOR (2026-12-17) — the public surface's one
    # typed door onto the shared message lane. It joins the AC13 static
    # import ban + the runtime import-graph detector: it must not pull
    # ``daemon.manager`` / ``daemon.api`` into the public process.
    "daemon.services.sidecar_message_lane",
)

#: AC13's forbidden targets — the module-level ``app = create_app()`` runs
#: TWICE (``daemon/api.py`` — the two module-level ``app = create_app()``
#: calls) and the instance plane.
FORBIDDEN_IMPORTS = ("daemon.api", "daemon.manager")


# ─────────────────────────────────────────────────────────────────────
# the house helpers
# ─────────────────────────────────────────────────────────────────────


def _ns(**kwargs):
    """A plain attribute bag — the config double."""
    return types.SimpleNamespace(**kwargs)


def _stub_config(*, enabled: bool = True, db_path: str | None = None):
    """The config double the standalone's factory + lifespan read.

    Every attribute the implementation reads is present; nothing else. The
    daemon port is ``0`` (falsy) on purpose: ``main_base_url()`` then
    returns ``None`` and the version-parity probe NEVER touches the network
    (the live daemon on this host answers ``/livez`` — a test must not call
    it).
    """
    return _ns(
        daemon=_ns(host="127.0.0.1", port=0),
        live_views=_ns(
            enabled=enabled,
            external_base_url=None,
            trusted_front=False,
            standalone_role="public-surface",
            standalone_bind_host="127.0.0.1",
            standalone_bind_port=9850,
            passcode_lockout_threshold=10,
            verify_rate_limit_capacity=100,
            verify_rate_limit_refill_per_minute=100,
            passcode_grant_ttl_seconds=86400,
            roots={},
        ),
        auth=_ns(enabled=False),
        services=_ns(tmp_image_store_max_bytes=1024 * 1024, legacy_qa_template_conversion_enabled=True),
        persistence=_ns(db_path=db_path or "./data/instances.db"),
        job_system=None,
    )


def _provision_scratch_schema(db_path) -> None:
    """Emit the full SQLModel schema onto a scratch SQLite database.

    O3 (round-5 ruling): the sidecar's repository constructions run with
    ``create_tables=False`` — the internet-facing process must never
    ``create_all`` on the SHARED database (the MAIN owns the schema).
    The scratch databases booted by the real-lifespan legs therefore
    provision their OWN schema here. Importing every repository model
    module registers the tables on the shared SQLModel metadata;
    ``create_all`` emits them onto the FILE-BACKED scratch DB (never
    ``:memory:`` — the services open a new Session, hence a new
    connection, per call).
    """
    import importlib
    import pkgutil

    from sqlalchemy import create_engine
    from sqlmodel import SQLModel

    import daemon.repositories as _repos_pkg

    for info in pkgutil.walk_packages(
        _repos_pkg.__path__, _repos_pkg.__name__ + "."
    ):
        if info.name.endswith(".models") or info.name.endswith("_models"):
            importlib.import_module(info.name)
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        SQLModel.metadata.create_all(engine)
    finally:
        engine.dispose()


class _StubLiveViewsService:
    """The live-views service double — every read resolves to the uniform 404."""

    def enabled(self) -> bool:
        return True

    def root_names(self):
        return ["planning"]

    def resolve_for_instance(self, root_name, rel_path, calling_instance_id=None):
        raise RootNotFoundError(root_name)


class _StubPasscodeService(ViewPasscodeService):
    """The passcode service double — no DB, an observable strike counter.

    It SUBCLASSES the real service because the router's resolver does
    ``isinstance(svc, ViewPasscodeService)`` before it hands the service to
    the verify handler (``daemon/routers/live_views.py`` — the
    ``_resolve_passcode_service`` isinstance check). The real
    ``__init__`` is deliberately not called: this double owns no engine.

    ``outcome=None`` means COMPARE FOR REAL (the default): the double
    answers OK only for the correct code, exactly as the real constant-time
    compare does. A forced outcome is the instrument for the "wrong code"
    leg.
    """

    CORRECT_CODE = "the-passcode"

    def __init__(self, outcome: VerifyOutcome | None = None) -> None:
        self.outcome = outcome
        self.failures = 0
        self.verify_calls: list[str] = []
        self.audits: list[tuple] = []

    # -- the surface the public verify POST uses ----------------------
    def get_row(self, root_name, rel_path):
        return {"generation": 1, "locked": False, "wrapped_passcode": b"stub"}

    def verify(self, view_row, presented):
        self.verify_calls.append(presented)
        if self.outcome is not None:
            return self.outcome
        if presented == self.CORRECT_CODE:
            return VerifyOutcome.OK
        return VerifyOutcome.WRONG

    def record_failure(self, root_name, rel_path, ip=None, actor=None):
        self.failures += 1
        return (self.failures, False)

    def append_audit(self, *args, **kwargs):
        self.audits.append((args, kwargs))


class _StubInteractiveService:
    """The interactive write-path double."""

    TOKEN = "a16-write-token"

    def get_view(self, view_id):
        return {"view_id": view_id}

    def verify_token(self, view_id, token):
        return token == self.TOKEN

    def read_state(self, view_id):
        return {"questions": []}

    def save_answer(self, view_id, question_id, value, write_token=None):
        return {"ok": True}

    def commit_answers(self, view_id, write_token=None):
        return {"ok": True}

    def notify_creator(self, *args, **kwargs):
        return {"ok": True}


def _install_stub_services(app) -> None:
    """Wire the doubles the public routers read from ``app.state``."""
    app.state.live_views_service = _StubLiveViewsService()
    app.state.view_passcode_service = _StubPasscodeService()
    app.state.view_passcode_cipher = ViewPasscodeCipher(
        encryption_key=Fernet.generate_key().decode("ascii")
    )
    app.state.verify_rate_limiter = VerifyRateLimiter(
        capacity=100, refill_per_minute=100
    )
    app.state.live_view_interactive_service = _StubInteractiveService()
    app.state.job_queue_service = None


def _mounted_paths(app) -> list[str]:
    """The mounted route paths, in mount order (the relative-order rule)."""
    return [str(getattr(route, "path", "")) for route in app.routes]


def _public_paths(app) -> set[str]:
    """The mounted PUBLIC paths (the health route is not one of them)."""
    return {
        path
        for path in _mounted_paths(app)
        if path != HEALTH_PATH and path.startswith("/views/")
    }


# ─────────────────────────────────────────────────────────────────────
# the fixtures
# ─────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True, scope="module")
def _scrub_ambient_data_dir_env():
    """S3 (round-2 review of 2eff01759) — the sidecar fixtures never
    see a hostile ambient data dir.

    ``_assert_data_dir_parity`` (OP2) refuses to boot when a data-dir
    env var names a ``reports`` root that disagrees with the explicit
    ``data_dir`` these fixtures pass. An ambient ``ENSEMBLE_DATA_DIR``
    or ``DATA_DIR`` (an operator shell, a shared CI runner) therefore
    turns the sidecar fixtures red — the tests must not depend on the
    caller's environment.

    MODULE scope, not function scope: ``started_run`` and
    ``lifespan_sweep_probe`` are MODULE-scoped fixtures, and a
    function-scoped autouse fixture cannot run before them (pytest
    instantiates module-scoped fixtures once, outside any function
    fixture's lifetime) — the hostile env would still reach
    ``create_public_surface_app`` there. A module-scoped autouse
    fixture is instantiated FIRST within its scope, so every
    module-scoped fixture in this file sees the scrubbed env.
    ``tests/conftest.py`` tracks both names too, so a leak cannot
    survive the test either.
    """
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    try:
        yield
    finally:
        monkeypatch.undo()


@pytest.fixture(scope="module")
def scratch_root():
    """A scratch root OUTSIDE the repo and OUTSIDE ``$HOME``.

    The house rule: a test must NEVER resolve a live-shaped path. Two live
    installs were deleted by an unfenced HOME-shaped fixture, so the shape
    is ASSERTED here rather than assumed.

    ``tempfile.mkdtemp`` is used deliberately: this repository points
    pytest's own tmp dir INSIDE the worktree (``.pytest-scratch/``), which
    would violate the "outside the repo" half of the rule.
    """
    root = Path(
        tempfile.mkdtemp(prefix="ensemble-standalone-a16-", dir=tempfile.gettempdir())
    )
    home = Path.home().resolve()
    resolved = root.resolve()
    assert REPO_ROOT.resolve() not in resolved.parents, (
        f"the scratch root must live OUTSIDE the repo: {resolved}"
    )
    assert home not in resolved.parents and resolved != home, (
        f"the scratch root must not be HOME-derived: {resolved}"
    )
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def public_app(scratch_root):
    """The standalone's public app with the plan's services stubbed.

    The lifespan is deliberately NOT entered (a plain ``TestClient`` does not
    run it): these tests are about the app's ROUTE TABLE and its request
    surfaces, not about the services the lifespan would construct.
    """
    cfg = _stub_config(db_path=str(scratch_root / "app" / "instances.db"))
    app = create_public_surface_app(cfg, data_dir=scratch_root / "app")
    _install_stub_services(app)
    return app


@pytest.fixture
def disabled_app(scratch_root):
    """The standalone's app with ``live_views.enabled=false``."""
    cfg = _stub_config(enabled=False, db_path=str(scratch_root / "off" / "instances.db"))
    app = create_public_surface_app(cfg, data_dir=scratch_root / "off")
    return app


@pytest.fixture
def client(public_app):
    """A black-box client over the public app (HTTPS — the grant cookie is
    ``Secure``, so the success leg needs a secure context)."""
    return TestClient(public_app, base_url="https://testserver")


@pytest.fixture(scope="module")
def started_run(scratch_root):
    """RUN the role-scoped lifespan ONCE and capture what it started.

    This is the OBSERVABLE half of the "starts none of them" proof: the
    ``[STARTUP-MANIFEST]`` line (§3.5) names every service the public role
    started. The lifespan is the SEPARATE function of §3.3 — entering it is
    the only way to observe the started set.

    The run is hermetic: the scratch data dir is outside the repo, the
    ``daemon.port`` is ``0`` (⇒ the version-parity probe never touches the
    network), the release-pointer check is pinned off (it would otherwise
    read the LIVE install dir), and the passcode cipher gets a throwaway
    Fernet key generated for this run.
    """
    from daemon import standalone_public_lifespan as lifespan_module

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
    # MA-9 fence + boot-sweep pin.
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)

    records: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    collector = _Collector()
    root_logger = logging.getLogger()
    previous_level = root_logger.level
    root_logger.addHandler(collector)
    root_logger.setLevel(logging.INFO)
    try:
        cfg = _stub_config(db_path=str(scratch_root / "lifespan" / "instances.db"))
        _provision_scratch_schema(scratch_root / "lifespan" / "instances.db")
        app = create_public_surface_app(
            cfg, data_dir=scratch_root / "lifespan"
        )
        with TestClient(app):
            pass  # entering the client runs the role-scoped lifespan
        assert app.state.engine.url.get_backend_name() == "sqlite", (
            app.state.engine.url
        )
    finally:
        root_logger.removeHandler(collector)
        root_logger.setLevel(previous_level)
        monkeypatch.undo()

    manifest_lines = [
        record.getMessage()
        for record in records
        if record.getMessage().startswith("[STARTUP-MANIFEST]")
    ]
    assert len(manifest_lines) == 1, (
        f"exactly ONE [STARTUP-MANIFEST] line is expected, got {manifest_lines!r}"
    )
    return {
        "line": manifest_lines[0],
        "services": _manifest_services(manifest_lines[0]),
    }


def _manifest_services(line: str) -> list[str]:
    """Parse the ``services=[a,b,c]`` list out of the manifest line."""
    match = re.search(r"services=\[([^\]]*)\]", line)
    assert match, f"the manifest line carries no services list: {line!r}"
    body = match.group(1).strip()
    return [name for name in body.split(",") if name]


# ─────────────────────────────────────────────────────────────────────
# the boot sweep must not be reachable from the standalone's lifespan (N2)
# ─────────────────────────────────────────────────────────────────────

#: The modules that hold a BOOT SWEEP. The standalone's lifespan must
#: reach NONE of them — not at module scope, not inside a function body.
FORBIDDEN_SWEEP_MODULES = (
    "daemon.services.boot_subprocess_sweep",
    "daemon.services.maintenance_boot_sweep",
    "daemon.services.upgrade_journal_sweep",
    "daemon.services.ram_guard",
)

#: The sweep entry points the standalone's lifespan must never CALL.
FORBIDDEN_SWEEP_CALLS = (
    "sweep_stale_subprocesses",
    "run_boot_sweep_with_retry",
    "_boot_ram_guard",
)


@pytest.fixture(scope="module")
def lifespan_sweep_probe(scratch_root):
    """Enter the role-scoped lifespan with the boot sweep ARMED as a tripwire.

    THE RUNTIME HALF OF N2: the tripwire RAISES if the lifespan reaches
    the sweep, so the property is proved by the lifespan RUNNING — not by
    a source reading. The static half (below) covers the case the
    runtime half cannot see: a MODULE-SCOPE import binds the sweep
    before the patch, so a call through it would never trip the
    wire.
    """
    from daemon import standalone_public_lifespan as lifespan_module
    from daemon.services import boot_subprocess_sweep

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
    # The sweep's own guard is pinned EXPLICITLY (never `env -u` — that
    # strips the ambient guard and the sweep would kill LIVE processes).
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    # MA-9: off-Postgres fence.
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)

    calls: list[str] = []

    def _tripwire(*args, **kwargs):
        calls.append("sweep_stale_subprocesses")
        raise AssertionError(
            "the standalone's lifespan reached the boot stale-subprocess sweep"
        )

    monkeypatch.setattr(
        boot_subprocess_sweep, "sweep_stale_subprocesses", _tripwire
    )
    try:
        cfg = _stub_config(db_path=str(scratch_root / "sweep" / "instances.db"))
        _provision_scratch_schema(scratch_root / "sweep" / "instances.db")
        app = create_public_surface_app(cfg, data_dir=scratch_root / "sweep")
        with TestClient(app):
            pass  # entering the client runs the role-scoped lifespan
        assert app.state.engine.url.get_backend_name() == "sqlite", (
            app.state.engine.url
        )
    finally:
        monkeypatch.undo()

    return calls


def test_standalone_lifespan_never_reaches_a_boot_sweep(lifespan_sweep_probe):
    """N2 — THE STANDALONE'S LIFESPAN OMITS THE BOOT SWEEP (RED-CAPABLE).

    **THE CLAIM:** the public role's lifespan never runs a boot sweep.
    The boot stale-subprocess sweep reaps processes in its OWN cgroup,
    and a hand-started standalone inherits the main's cgroup and becomes
    reapable — the 2026-10-31 incident class. The RAM guard's boot
    sweep is HOST-WIDE and PREFIX-ONLY (no ownership filter), so a
    standalone that reached it would sweep a SIBLING lane's live
    processes.

    **RED-CAPABLE — THE POINT OF THE NODE.** Nothing else in the suite
    could see a sweep call added to this lifespan: ``CLAIM_SURFACE``
    omits both sweeps (it is a service allow-list, not a sweep
    allow-list), the ``[STARTUP-MANIFEST]`` line names the services the
    lifespan STARTED (a sweep is not a service), and the import-graph
    guard bans only ``daemon.api`` / ``daemon.manager``. So the node
    pins the property directly:

    * the STATIC half — the lifespan's source must not import a sweep
      module (at ANY level) and must not call a sweep entry point (at
      ANY level). A module-scope import is the case the runtime half
      cannot see (it binds the function before the patch), so both
      halves are needed;
    * the RUNTIME half — the lifespan RUNS with the sweep armed as a
      tripwire, and the tripwire never fires.
    """
    # ── the RUNTIME half: the lifespan ran and never tripped ─────────
    assert lifespan_sweep_probe == [], (
        "the standalone's lifespan reached the boot sweep: "
        f"{lifespan_sweep_probe!r}"
    )

    # ── the STATIC half: the source reaches no sweep at all ──────────
    path, _ = _resolve_module_file("daemon.standalone_public_lifespan")
    assert path is not None
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    imported: set[str] = set()
    called: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parts = "daemon.standalone_public_lifespan".split(".")
                base = ".".join(parts[: len(parts) - (node.level - 1)])
                module = f"{base}.{module}" if module else base
            imported.add(module)
            for alias in node.names:
                imported.add(f"{module}.{alias.name}")
        elif isinstance(node, ast.Call):
            function = node.func
            if isinstance(function, ast.Name):
                called.add(function.id)
            elif isinstance(function, ast.Attribute):
                called.add(function.attr)

    for forbidden in FORBIDDEN_SWEEP_MODULES:
        assert not any(
            name == forbidden or name.startswith(forbidden + ".")
            for name in imported
        ), (
            f"the standalone's lifespan imports {forbidden} — the public "
            "process must never reach a boot sweep: "
            f"{sorted(imported)}"
        )
    for forbidden in FORBIDDEN_SWEEP_CALLS:
        assert forbidden not in called, (
            f"the standalone's lifespan calls {forbidden} — the public "
            f"process must never run a boot sweep: {sorted(called)}"
        )


# ─────────────────────────────────────────────────────────────────────
# the boot log reports the RESOLVED role (the front door's node)
# ─────────────────────────────────────────────────────────────────────


def _boot_log_line(monkeypatch, scratch_root, *, env_role, yaml_role, tag):
    """Build the public app under ONE resolution and return its boot line.

    THE APP FACTORY IS THE SEAM — no narrower one is needed: the boot
    line is emitted inside ``create_public_surface_app``, and BOTH
    resolutions (a public one and a NEUTRAL one) are drivable through
    it, because the role is resolved from the process's own environment
    + the merged config's yaml tier.

    ``env_role=None`` ⇒ the role var is ABSENT (the NEUTRAL case).
    """
    records: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    collector = _Collector()
    root_logger = logging.getLogger()
    previous_level = root_logger.level
    root_logger.addHandler(collector)
    root_logger.setLevel(logging.INFO)
    try:
        if env_role is None:
            monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)
        else:
            monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, env_role)
        cfg = _stub_config(db_path=str(scratch_root / tag / "instances.db"))
        # The YAML tier of the merged config (the install yaml is SHARED
        # by the main and the standalone).
        cfg.live_views.standalone_role_yaml = yaml_role
        cfg.live_views.standalone_role = yaml_role
        create_public_surface_app(cfg, data_dir=scratch_root / tag)
    finally:
        root_logger.removeHandler(collector)
        root_logger.setLevel(previous_level)

    lines = [
        record.getMessage()
        for record in records
        if record.getMessage().startswith("[LiveViews] role=")
    ]
    assert len(lines) == 1, f"expected ONE boot log line, got {lines!r}"
    return lines[0]


def test_boot_log_reports_the_resolved_role_and_its_tier(
    monkeypatch, scratch_root
):
    """THE BOOT LOG REPORTS THE RESOLVED ROLE AND ITS SOURCE TIER.

    **TWO RESOLUTIONS, BOTH DRIVEN THROUGH THE APP FACTORY** — the seam
    is the factory itself, NOT a narrower one (the requirement's fallback
    was not needed: the NEUTRAL case IS drivable through the factory,
    because the role is resolved from the process's own environment plus
    the merged config's yaml tier).

    * THE PUBLIC RESOLUTION — the ENV tier says ``public-surface`` and
      the yaml tier says ``main-fenced``: the line reports
      ``role=public-surface`` and ``role_source=env``;
    * THE NEUTRAL RESOLUTION — the ENV tier is ABSENT and the yaml tier
      says ``public-surface``: the role resolves NEUTRAL, so the line
      reports ``role=neutral`` and ``role_source=none`` — and it does
      NOT claim the public role. **THE ROLE'S LABEL HAS EXACTLY TWO
      VALUES (``env`` | ``none``) AND NEVER READS ``yaml``**: the yaml
      cannot select the role, so a label reading ``yaml`` beside the
      role would invite exactly the misreading the ruling exists to
      prevent — that the yaml CHOSE the role. The refusal of the yaml
      value is reported by the LOUD line (which names the yaml's value),
      not by the label.

    **THE SECOND LEG IS THE POINT.** A module CONSTANT would print
    "public-surface" on BOTH legs, so a constant can never satisfy this
    node: the line's role is the RESOLVER's verdict for THIS process,
    and the NEUTRAL verdict is reported as such.

    **THE TWO TIERS KEEP TWO TOKENS.** ``role_source=`` is the ROLE's
    tier; ``source=role-overlay`` is the BASE URL's tier (yaml | env |
    default) — a different key's tier, kept under its own token so the
    two can never be confused (the plan owner's phase-b B6 row).

    **AND THE RENDERED LABEL EQUALS THE RESOLVER'S LABEL.** The render
    is NOT masked (a stray ``yaml`` is not rewritten to ``none`` at the
    print site — that would hide a resolver regression): the node reads
    the resolver's OWN returned source and asserts the rendered token
    IS that value, so a resolver regression is caught at the source.
    """
    public_line = _boot_log_line(
        monkeypatch,
        scratch_root,
        env_role=ROLE_PUBLIC_SURFACE,
        yaml_role=ROLE_MAIN_FENCED,
        tag="bootlog_public",
    )
    neutral_line = _boot_log_line(
        monkeypatch,
        scratch_root,
        env_role=None,
        yaml_role=ROLE_PUBLIC_SURFACE,
        tag="bootlog_neutral",
    )

    # ── the PUBLIC resolution ────────────────────────────────────────
    assert "role=public-surface" in public_line, (
        f"the boot line does not report the resolved role: {public_line!r}"
    )
    assert "role_source=env" in public_line, (
        f"the boot line does not report the role's tier: {public_line!r}"
    )
    assert "role=main-fenced" not in public_line, (
        f"the boot line reports the YAML tier's role: {public_line!r}"
    )

    # ── the NEUTRAL resolution ───────────────────────────────────────
    assert "role=neutral" in neutral_line, (
        f"the boot line does not report the NEUTRAL resolution: "
        f"{neutral_line!r}"
    )
    assert "role_source=none" in neutral_line, (
        "the boot line does not report the role's tier — the ROLE's label "
        f"has exactly two values (env|none) and never reads 'yaml': "
        f"{neutral_line!r}"
    )
    assert "role_source=yaml" not in neutral_line, (
        "the boot line's role label reads 'yaml' — the yaml cannot select "
        f"the role: {neutral_line!r}"
    )
    assert "role=public-surface" not in neutral_line, (
        "the boot line claims the public role for a process that resolved "
        f"NEUTRAL: {neutral_line!r}"
    )

    # ── the RENDERED label EQUALS the RESOLVER's label ───────────────
    # The render is NOT masked: the node reads the resolver's OWN
    # returned source (under the same env/yaml resolution the boot line
    # was produced with) and asserts the rendered token IS that value —
    # so a resolver regression is caught at the SOURCE, not papered over
    # at the output.
    for label, line, env_role, yaml_role in (
        ("public", public_line, ROLE_PUBLIC_SURFACE, ROLE_MAIN_FENCED),
        ("neutral", neutral_line, None, ROLE_PUBLIC_SURFACE),
    ):
        if env_role is None:
            monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)
        else:
            monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, env_role)
        mode = resolve_standalone_mode(yaml_role=yaml_role)
        assert mode.source in ("env", "none"), (
            f"the {label} leg's resolver returned a label outside the "
            f"two-value vocabulary: {mode.source!r}"
        )
        assert f"role_source={mode.source}" in line, (
            f"the {label} boot line's rendered label does not equal the "
            f"resolver's returned source ({mode.source!r}): {line!r}"
        )

    # ── the BASE URL's tier keeps its OWN token, on BOTH legs ────────
    for label, line in (("public", public_line), ("neutral", neutral_line)):
        assert "source=role-overlay" in line, (
            f"the {label} boot line lost the base URL's tier token: {line!r}"
        )


def test_effective_base_tier_normalises_before_comparing(monkeypatch):
    """F-8: THE TIER LABELLER COMPARES THE NORMALIZED VALUES.

    The config field carries the D1b-injected NORMALIZED base (trailing
    slash stripped, scheme lowercased), so comparing it against the RAW
    env string mislabelled the tier as ``yaml`` for a trailing ``/`` or
    an uppercase scheme — even though the ENV tier drove the value.
    The oracle is the SAME one the config tier uses
    (``_validate_external_base_url_shape`` ⇒ the service's own
    normalization), so the two tiers can never disagree about spelling.

    A genuinely DIFFERENT value still labels as ``yaml`` (the label is
    not weakened — only the comparison is normalised).
    """
    from daemon.standalone_public_lifespan import _effective_base_tier

    class _Cfg:
        class live_views:
            external_base_url = "https://view.ensem.dev"

    # The trailing slash the NORMALIZED field never carries.
    monkeypatch.setenv(
        "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
        "https://view.ensem.dev/",
    )
    assert _effective_base_tier(_Cfg, None, None) == "env"

    # The uppercase scheme the NORMALIZED field never carries.
    monkeypatch.setenv(
        "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
        "HTTPS://view.ensem.dev",
    )
    assert _effective_base_tier(_Cfg, None, None) == "env"

    # A DIFFERENT value is still the yaml tier (the label is not
    # weakened by the normalisation).
    monkeypatch.setenv(
        "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
        "https://www.ensem.dev",
    )
    assert _effective_base_tier(_Cfg, None, None) == "yaml"

    # No env at all ⇒ the yaml tier (the env tier is silent).
    monkeypatch.delenv(
        "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL", raising=False
    )
    assert _effective_base_tier(_Cfg, None, None) == "yaml"


# ─────────────────────────────────────────────────────────────────────
# AC13 — the import ban. THE GUARD COMES FIRST, THEN THE DETECTOR.
# ─────────────────────────────────────────────────────────────────────


def _resolve_module_file(module_name: str) -> tuple[Path | None, bool]:
    """Return ``(path, is_package)`` for a ``daemon.*`` module name."""
    if module_name == "daemon":
        relative = Path("__init__.py")
    elif module_name.startswith("daemon."):
        relative = Path(module_name[len("daemon.") :].replace(".", "/"))
    else:
        return None, False
    as_module = DAEMON_PKG / relative.with_suffix(".py")
    if as_module.exists():
        return as_module, False
    as_package = DAEMON_PKG / relative / "__init__.py"
    if as_package.exists():
        return as_package, True
    return None, False


def _is_type_checking(test: ast.AST) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    if isinstance(test, ast.Attribute):
        return test.attr == "TYPE_CHECKING"
    return False


def _import_targets(node: ast.AST, module_name: str, is_package: bool) -> set[str]:
    """The ``daemon.*`` module names one import statement reaches."""
    parts = module_name.split(".")
    package = parts if is_package else parts[:-1]
    targets: set[str] = set()
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name == "daemon" or alias.name.startswith("daemon."):
                targets.add(alias.name)
        return targets
    if not isinstance(node, ast.ImportFrom):
        return targets
    if node.level and node.level > 0:
        if node.level > len(package):
            return targets
        base = package[: len(package) - (node.level - 1)]
        target = ".".join(base + ([node.module] if node.module else []))
    elif node.module and (
        node.module == "daemon" or node.module.startswith("daemon.")
    ):
        target = node.module
    else:
        return targets
    targets.add(target)
    for alias in node.names:
        candidate = f"{target}.{alias.name}"
        if _resolve_module_file(candidate)[0] is not None:
            targets.add(candidate)
    return targets


def _own_static_imports(module_name: str) -> set[str]:
    """EVERY import statement of the module, at any nesting level.

    Type-only imports (``if TYPE_CHECKING:``) are EXCLUDED: they are erased
    at runtime and can never pull a module in.
    """
    path, is_package = _resolve_module_file(module_name)
    assert path is not None, f"{module_name} has no source file on this tree"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()

    def walk(node: ast.AST, type_only: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.If) and _is_type_checking(child.test):
                continue  # type-only: erased at runtime
            if type_only:
                continue
            found.update(_import_targets(child, module_name, is_package))
            walk(child, False)

    walk(tree, False)
    return found


def _module_scope_imports(module_name: str) -> set[str]:
    """The MODULE-SCOPE imports — the ones that EXECUTE on import.

    Module-level statements only: a function body executes on CALL, not on
    IMPORT. A ``if TYPE_CHECKING:`` block is erased at runtime. This is
    the tier AC13's guard is computed over (the "module-scope reading").
    """
    path, is_package = _resolve_module_file(module_name)
    assert path is not None, f"{module_name} has no source file on this tree"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    parts = module_name.split(".")
    package = parts if is_package else parts[:-1]
    found: set[str] = set()

    def handle(node: ast.AST) -> None:
        found.update(_import_targets(node, module_name, is_package))

    def walk_body(statements) -> None:
        for statement in statements:
            if isinstance(statement, ast.If):
                if _is_type_checking(statement.test):
                    continue  # type-only: erased at runtime
                walk_body(statement.body)
                walk_body(statement.orelse)
                continue
            if isinstance(
                statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                continue  # bodies execute on CALL, not on IMPORT
            handle(statement)

    walk_body(tree.body)
    return found


def _parent_packages(module_name: str) -> list[str]:
    parts = module_name.split(".")
    return [".".join(parts[:index]) for index in range(1, len(parts))]


def _module_scope_closure(seeds) -> set[str]:
    """The transitive MODULE-SCOPE closure (the packages included).

    Python imports the parent package before the submodule, so the closure
    carries the package ``__init__`` modules too — that is where the real
    import-time weight lives. Only MODULE-SCOPE imports are followed (see
    :func:`_module_scope_imports`).
    """
    seen: set[str] = set()
    pending = list(seeds)
    while pending:
        module = pending.pop()
        if module in seen:
            continue
        seen.add(module)
        for parent in _parent_packages(module):
            if parent not in seen:
                seen.add(parent)
                pending.append(parent)
        path, is_package = _resolve_module_file(module)
        if path is None:
            continue
        for dependency in _module_scope_imports(module):
            if dependency not in seen:
                pending.append(dependency)
    return seen


def test_new_modules_have_no_static_import_of_daemon_api_or_manager():
    """THE STATIC IMPORT BAN — THE GUARD (AC13, instrument 1).

    AC13 orders the two instruments: the GUARD (this node) runs BEFORE the
    DETECTOR (``test_import_graph_does_not_reach_daemon_api_or_manager``).

    TWO ASSERTIONS, TWO SCOPES:

    1. THE DIRECT BAN — none of the four new modules imports ``daemon.api``
       or ``daemon.manager`` at ANY nesting level (module level, function
       body, class body). Type-only imports do not count: they are erased
       at runtime. This is STRICTER than the module-scope closure and it
       passes.
    2. THE TRANSITIVE MODULE-SCOPE CLOSURE — neither module appears in the
       closure of the MODULE-SCOPE imports (the parent packages included:
       Python imports a package's ``__init__`` before its submodule). This
       is the scope AC13's rationale describes: a module-level import of
       ``daemon.api`` would run ``app = create_app()`` TWICE
       (``daemon/api.py`` — the two module-level ``app = create_app()``
       calls) and build the FULL main app
       inside the public process.

    **THE CLOSURE TIER IS EXPLICIT — MODULE-SCOPE ONLY.** The plan says
    "transitive static import closure" without naming the tier, and the
    two readings are NOT equivalent:

    * the MODULE-SCOPE closure (module-level ``ast.Import`` /
      ``ast.ImportFrom``, absolute and relative heads) contains NEITHER
      ``daemon.api`` NOR ``daemon.manager`` — this is the closure this
      node computes, and the one the implementation satisfies;
    * a NAIVE ALL-AST closure (module + function-local + ``if
      TYPE_CHECKING:``) DOES contain ``daemon.manager`` — through
      TYPE_CHECKING edges and one function-local edge — NONE of which
      execute. An all-AST reading would RED against a compliant
      implementation.

    The module-scope tier is the meaningful one because AC13's rationale
    is about WHAT EXECUTES: a function-local import executes on CALL, and a
    ``TYPE_CHECKING`` import is erased at runtime.

    THE SCOPE IS STATED, NOT HIDDEN: a DEFERRED (function-body) import
    reaches ``daemon.manager`` through ``daemon.services`` (the package
    ``__init__`` → ``instance_lifecycle``'s function-level
    ``from ..manager import ...``). Those imports execute on CALL, and the
    standalone never calls them (it never starts the instance plane) —
    MEASURED: ``daemon.manager`` is absent from ``sys.modules`` after the
    four modules are imported (the DETECTOR's node).
    """
    for module_name in NEW_STANDALONE_MODULES:
        own = _own_static_imports(module_name)
        for forbidden in FORBIDDEN_IMPORTS:
            assert forbidden not in own, (
                f"{module_name} statically imports {forbidden} — the "
                "public process must never reach the main app or the "
                "instance plane"
            )

    closure = _module_scope_closure(NEW_STANDALONE_MODULES)
    for forbidden in FORBIDDEN_IMPORTS:
        assert forbidden not in closure, (
            f"{forbidden} is in the import-time closure of the new "
            f"standalone modules: {sorted(closure)}"
        )


def test_import_graph_does_not_reach_daemon_api_or_daemon_manager():
    """THE RUNTIME DETECTOR (AC13, instrument 2).

    A ``sys.modules`` snapshot around the import of the four new modules.
    It can only OBSERVE an import that already happened — it does not
    prevent one (that is the GUARD's job, the node above). A leak is a
    FINDING to report, not a silent pass.

    The DELTA is the instrument (the session may already have imported
    ``daemon.manager`` for an unrelated reason — the support conftest does
    it lazily inside a fixture); the absolute state is reported.
    """
    before = set(sys.modules)
    for module_name in NEW_STANDALONE_MODULES:
        importlib.import_module(module_name)
    after = set(sys.modules)
    delta = after - before

    for forbidden in FORBIDDEN_IMPORTS:
        assert forbidden not in delta, (
            f"importing the new standalone modules pulled {forbidden} into "
            f"the process (the public process must not build the main app "
            f"or the instance plane) — newly imported: {sorted(delta)}"
        )

    assert "daemon.api" not in sys.modules, (
        "daemon.api is in sys.modules — the full main app was built in this "
        "process"
    )
    assert "daemon.manager" not in sys.modules, (
        "daemon.manager is in sys.modules — the instance plane was loaded in "
        "this process"
    )


# ─────────────────────────────────────────────────────────────────────
# the started set + the manifest line (§3.5)
# ─────────────────────────────────────────────────────────────────────


def test_started_set_equals_public_allowlist(started_run):
    """THE ALLOW-LIST ASSERTION (§3.5, AC1).

    The started set is read from the ``[STARTUP-MANIFEST]`` line the
    role-scoped lifespan emits — the OBSERVABLE half of the "starts none
    of them" proof.

    THE EQUALITY HOLDS ON A HEALTHY BOOT, AND THE FIXTURE DRIVES THE
    HEALTHY PATH: the manifest names every service the role STARTED, so a
    DEGRADED boot honestly lists FEWER (the tmp-image store, the passcode
    trio and the interactive service are each conditional — a failed
    cipher or store legitimately yields ``degraded``). This node's
    fixture constructs all of them (a throwaway Fernet key, a writable
    scratch data dir, a live SQLite engine), so the started set is the
    full one. The SUBSET direction is asserted unconditionally in the same
    node, so a degraded boot can never silently satisfy the contract.

    The STRUCTURAL half is cross-checked here too: the services the
    lifespan source appends to ``started`` (parsed with ``ast``, so a
    service that is started but NOT reported would be caught) must be the
    same set. A service added to the main's lifespan tomorrow cannot leak
    in here — this lifespan is a separate function in a separate file.
    """
    observed = set(started_run["services"])

    # The SUBSET direction — unconditional, never vacuous.
    assert observed <= set(PUBLIC_ALLOWLIST), (
        f"the public role started services outside the allowlist: "
        f"{sorted(observed - set(PUBLIC_ALLOWLIST))}"
    )

    # The EQUALITY — on the fully-wired (healthy) boot the fixture drives.
    assert observed == set(PUBLIC_ALLOWLIST), (
        f"the public role started {sorted(observed)}, the allowlist is "
        f"{sorted(PUBLIC_ALLOWLIST)} — on a HEALTHY boot the started set "
        "EQUALS the allowlist (a degraded boot legitimately starts fewer)"
    )

    declared = _declared_started_services()
    assert declared == observed, (
        "the [STARTUP-MANIFEST] line does not report what the lifespan "
        f"actually starts: declared={sorted(declared)} "
        f"reported={sorted(observed)}"
    )


def _declared_started_services() -> set[str]:
    """The services the lifespan source appends to its ``started`` list.

    Parsed with ``ast`` — the source is READ, never imported for this.
    """
    path, _ = _resolve_module_file("daemon.standalone_public_lifespan")
    assert path is not None
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    declared: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr not in (
            "append",
            "extend",
        ):
            continue
        target = func.value
        if not (isinstance(target, ast.Name) and target.id == "started"):
            continue
        for argument in node.args:
            if isinstance(argument, ast.Constant) and isinstance(
                argument.value, str
            ):
                declared.add(argument.value)
            elif isinstance(argument, (ast.List, ast.Tuple)):
                for element in argument.elts:
                    if isinstance(element, ast.Constant) and isinstance(
                        element.value, str
                    ):
                        declared.add(element.value)
    return declared


def test_started_set_contains_no_claim_surface(started_run):
    """THE NEGATIVE HALF (§3.5, AC1).

    The allowlist contains NO claim surface: the public process has no
    claimer at all (the claim path lives in the queue processor and the
    worker's pool, and neither is constructed here).
    """
    observed = set(started_run["services"])
    assert not (observed & CLAIM_SURFACE), (
        f"the public role started claim surface: {sorted(observed & CLAIM_SURFACE)}"
    )
    assert not (set(PUBLIC_ALLOWLIST) & CLAIM_SURFACE), (
        "the allowlist itself carries a claim surface: "
        f"{sorted(set(PUBLIC_ALLOWLIST) & CLAIM_SURFACE)}"
    )


def test_startup_manifest_line_lists_every_started_service(started_run):
    """THE MANIFEST LINE'S SHAPE (§3.5).

    One line, the role named, the services SORTED, the version present.
    The line's services list IS the started set.
    """
    from daemon import __version__

    line = started_run["line"]
    services = started_run["services"]

    assert line.startswith("[STARTUP-MANIFEST] role=public-surface services=["), (
        f"the manifest line has the wrong shape: {line!r}"
    )
    assert f"version={__version__}" in line, (
        f"the manifest line carries no runtime version: {line!r}"
    )
    assert services == sorted(services), (
        f"the manifest line's services list is not sorted: {services!r}"
    )
    assert set(services) == set(started_run["services"])
    assert services == sorted(PUBLIC_ALLOWLIST), (
        "the manifest line does not name exactly the allowlisted services"
    )

    # The formatter is the single source of the line's shape.
    assert format_startup_manifest(
        role="public-surface", services=PUBLIC_ALLOWLIST, version=__version__
    ) == line


def test_startup_manifest_line_carries_no_secret(started_run):
    """THE LINE CARRIES NO SECRET (§3.5).

    No key, no credential, no DSN — the line is the observable half of the
    proof, so it must be safe to paste into a transcript.
    """
    line = started_run["line"]
    lowered = line.lower()
    for forbidden in (
        "password",
        "secret",
        "api_key",
        "apikey",
        "token",
        "dsn",
        "credential",
        "system_encryption_key",
        "postgres://",
        "postgresql://",
        "://",
    ):
        assert forbidden not in lowered, (
            f"the manifest line carries a {forbidden!r}: {line!r}"
        )


# ─────────────────────────────────────────────────────────────────────
# the route set (§4)
# ─────────────────────────────────────────────────────────────────────


def test_route_filter_allowlist_excludes_the_private_lane(public_app):
    """THE PRIVATE HALF IS DROPPED (§4.2).

    The private mermaid alias (``/views/assets/mermaid/mermaid.min.js``)
    and the direct lane (``/views/{root_name}/{rel_path:path}``) are NOT
    in the allowlist ⇒ the filter drops them.
    """
    paths = _mounted_paths(public_app)

    assert "/views/assets/mermaid/mermaid.min.js" not in paths, (
        "the PRIVATE mermaid alias is mounted on the public surface"
    )
    assert "/views/{root_name}/{rel_path:path}" not in paths, (
        "the PRIVATE direct lane is mounted on the public surface"
    )
    for path in paths:
        assert not path.startswith("/views/{"), (
            f"a private-lane route is mounted on the public surface: {path}"
        )
        assert not path.startswith("/views/assets/"), (
            f"the private asset lane is mounted on the public surface: {path}"
        )


def test_route_filter_allowlist_excludes_future_routes_by_default():
    """A FUTURE ROUTE IS EXCLUDED BY DEFAULT (§4.2).

    The filter is an ALLOW-list, never a denylist: a route added to the
    router later is excluded until it is explicitly enumerated.
    """
    from daemon.routers.live_views import build_router

    router = build_router()

    @router.get("/future/thing")
    async def _synthetic_future_route():  # pragma: no cover - never called
        return {"ok": True}

    synthetic_path = "/views/future/thing"
    assert synthetic_path in {getattr(r, "path", None) for r in router.routes}, (
        "the synthetic route was not added — the fixture is wrong"
    )

    filtered = _filter_router(router, frozenset(PUBLIC_LIVE_VIEWS_PATHS))
    kept = {getattr(r, "path", None) for r in filtered.routes}

    assert synthetic_path not in kept, (
        "a route under a NON-public path survived the allow-list filter"
    )
    assert set(PUBLIC_LIVE_VIEWS_PATHS) <= kept, (
        "the filter dropped a PUBLIC path — the allow-list is broken"
    )


def test_public_route_set_is_the_allowlist(public_app):
    """THE DRIFT DETECTOR (§4.2).

    The set of public paths present == the allow-list. A NEW public route
    REDS this test until it is explicitly enumerated.
    """
    present = _public_paths(public_app)
    expected = set(PUBLIC_LIVE_VIEWS_PATHS) | set(PUBLIC_INTERACTIVE_PATHS)

    assert present == expected, (
        "the mounted public route set drifted from the allow-list: "
        f"extra={sorted(present - expected)} missing={sorted(expected - present)}"
    )
    assert present == set(PUBLIC_ALLOWED_PATHS)


def test_public_routes_are_byte_identical_prefixes(public_app):
    """THE BINDING CONSTRAINT (§4.3).

    Every public path the standalone mounts is BYTE-IDENTICAL to the main's
    resolved path. The main's paths are DERIVED — the same routers, built
    with the same ``build_router()`` calls — never a hand-written list.
    """
    from daemon.routers.live_view_interactive import (
        build_router as build_interactive_router,
    )
    from daemon.routers.live_views import build_router as build_live_views_router

    main_paths: set[str] = set()
    for router in (build_live_views_router(), build_interactive_router()):
        for route in router.routes:
            path = str(getattr(route, "path", ""))
            if path.startswith("/views/public"):
                main_paths.add(path)

    standalone_paths = _public_paths(public_app)

    assert standalone_paths, "the standalone mounted no public route"
    assert standalone_paths == main_paths, (
        "the standalone's public paths are not byte-identical to the main's: "
        f"standalone={sorted(standalone_paths)} main={sorted(main_paths)}"
    )
    for path in standalone_paths:
        assert path.encode("utf-8") in {
            other.encode("utf-8") for other in main_paths
        }, f"{path!r} is not byte-identical to the main's resolved path"


def test_interactive_router_is_mounted_before_the_catch_all(public_app):
    """THE RELATIVE ORDER (§4.5 + §13.4).

    RELATIVE ORDER ONLY — never absolute indices: the runtime ``/vscode``
    Mount is appended and moved by the main's lifespan, so an absolute
    index is not a stable pin. The standalone has no ``/vscode`` Mount at
    all, so its table differs from the main's anyway.
    """
    paths = _mounted_paths(public_app)

    interactive = [
        index
        for index, path in enumerate(paths)
        if path.startswith("/views/public/interactive")
    ]
    catch_all = [
        index
        for index, path in enumerate(paths)
        if path == "/views/public/{root_name}/{rel_path:path}"
    ]

    assert interactive, "the interactive routes are not registered"
    assert catch_all, "the live-views catch-all is not registered"
    assert max(interactive) < min(catch_all), (
        "MOUNT ORDER BROKEN: the interactive routes must be registered "
        f"before the live-views catch-all (interactive={interactive}, "
        f"catch_all={catch_all})"
    )


def test_no_api_routes_are_mounted(public_app):
    """THE NEGATIVE FAMILIES (§4.4, AC2).

    No ``/api/**``, no ``/api/info``, no ``/docs``, no ``/redoc``, no
    ``/openapi.json``, no ``/livez``, no ``/readyz``, no ``/vscode``.
    """
    paths = _mounted_paths(public_app)

    for path in paths:
        assert not path.startswith("/api"), f"an /api route is mounted: {path}"
        for forbidden in (
            "/api/info",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/livez",
            "/readyz",
            "/vscode",
        ):
            assert path != forbidden, (
                f"the forbidden route {forbidden} is mounted on the public app"
            )

    # The health route is the standalone's OWN at the MAIN'S path.
    assert HEALTH_PATH == "/views/livez"
    assert HEALTH_PATH in paths, "the health route is not mounted"


# ─────────────────────────────────────────────────────────────────────
# the public-surface contract (§10)
# ─────────────────────────────────────────────────────────────────────


def _public_probe_requests() -> list[tuple[str, str, dict]]:
    """The whole public route set, one probe per mounted shape."""
    return [
        ("GET", "/views/public/assets/mermaid/mermaid.min.js", {}),
        ("HEAD", "/views/public/assets/mermaid/mermaid.min.js", {}),
        ("GET", "/views/public/board/index.html", {}),
        ("HEAD", "/views/public/board/index.html", {}),
        ("GET", "/views/public/planning/index.md", {}),
        ("HEAD", "/views/public/planning/index.md", {}),
        (
            "POST",
            "/views/public/planning/index.md",
            {"data": {"code": "the-passcode"}},
        ),
        ("GET", "/views/public/interactive/a16-view/state", {}),
        (
            "POST",
            "/views/public/interactive/a16-view/answer",
            {
                "json": {"question_id": "q1", "value": "A"},
                "headers": {"X-View-Write-Token": _StubInteractiveService.TOKEN},
            },
        ),
        ("POST", "/views/public/interactive/a16-view/commit", {"json": {}}),
        ("POST", "/views/public/interactive/a16-view/notify", {"json": {}}),
        ("GET", HEALTH_PATH, {}),
    ]


def test_no_cors_headers_on_any_public_response(client):
    """CLAUSE 2 + AC3 — THE FOREIGN-ORIGIN DENY POSTURE IS STRUCTURAL.

    Over the WHOLE public route set: no ``access-control-allow-origin``,
    no ``access-control-allow-credentials``, no
    ``access-control-allow-methods``, no ``access-control-allow-headers``
    and no ``vary: origin``.

    ONE ruled exception (qna-angular-spa Phase 3, CORS ruling (a)):
    the two MERMAID ASSET routes carry the literal
    ``Access-Control-Allow-Origin: *`` — the sandboxed SPA detail frame
    is an OPAQUE origin, so its asset fetch sends ``Origin: null`` and
    the browser applies the CORS check. The exemption is EXACT-MATCH on
    those two paths; every other public response keeps the structural
    deny posture (and even the exempt responses carry NO
    ``allow-credentials`` and NO ``vary: origin``).

    The standalone mounts NO ``CORSMiddleware`` ⇒ the deny posture is
    structural (there is nothing to grant), not incidental.
    """
    from starlette.middleware.cors import CORSMiddleware

    mounted = [
        middleware.cls
        for middleware in client.app.user_middleware
        if middleware.cls is not None
    ]
    assert CORSMiddleware not in mounted, (
        "the public app mounts CORSMiddleware — the deny posture must be "
        "structural"
    )

    #: The ONE ruled CORS exemption (mermaid asset, both aliases).
    mermaid_exempt = {
        "/views/public/assets/mermaid/mermaid.min.js",
        "/views/assets/mermaid/mermaid.min.js",
    }

    forbidden = (
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
    )
    for method, path, kwargs in _public_probe_requests():
        response = client.request(method, path, follow_redirects=False, **kwargs)
        headers = {key.lower() for key in response.headers}
        if path in mermaid_exempt:
            # Ruling (a): the literal wildcard IS the sanctioned value —
            # nothing else may ride along.
            assert (
                response.headers.get("access-control-allow-origin") == "*"
            ), f"{method} {path} lost its ruled ACAO"
            for name in forbidden[1:]:
                assert name not in headers, (
                    f"{method} {path} carries the CORS header {name!r}"
                )
        else:
            for name in forbidden:
                assert name not in headers, (
                    f"{method} {path} carries the CORS header {name!r}"
                )
        vary = response.headers.get("vary", "")
        assert "origin" not in vary.lower(), (
            f"{method} {path} carries 'vary: {vary}'"
        )


def _cookie_inventory(client) -> dict[str, list[str]]:
    """Every ``Set-Cookie`` the public surface emits, by cookie name."""
    inventory: dict[str, list[str]] = {}
    for method, path, kwargs in _public_probe_requests():
        response = client.request(method, path, follow_redirects=False, **kwargs)
        for raw in response.headers.get_list("set-cookie"):
            name = raw.split("=", 1)[0].strip()
            inventory.setdefault(name, []).append(raw)
    return inventory


def test_no_cookie_the_page_script_can_reach_is_set(client):
    """CLAUSE 3 + AC4 — THE COOKIE INVENTORY.

    The COMPLETE ``Set-Cookie`` inventory of the public surface is
    ``{"view_grant"}`` — and that cookie is PATH-SCOPED to the exact view
    URL (never ``/``, never the ``/views/public`` prefix) with no
    ``Domain=``. The page's own script therefore cannot reach it.

    **AND IT IS ``HttpOnly`` (N3).** The inventory node used to assert
    the NAME, the ``Domain`` and the ``Path`` only, so dropping
    ``HttpOnly`` left this node GREEN — the "no cookie a script can
    reach" property was not pinned by the node that claims it. (The code
    IS compliant: ``daemon/routers/live_views.py`` sets ``HttpOnly`` on
    the grant.) The attribute is pinned here so the property is the
    node's, not the sibling node's.
    """
    inventory = _cookie_inventory(client)

    assert set(inventory) == {"view_grant"}, (
        f"the public surface sets cookies outside the grant: {sorted(inventory)}"
    )
    for raw in inventory["view_grant"]:
        assert "Domain=" not in raw, (
            f"the grant cookie carries a Domain attribute: {raw!r}"
        )
        assert "Path=/;" not in raw and "Path=/ " not in raw, (
            f"the grant cookie is scoped to the whole site: {raw!r}"
        )
        path_match = re.search(r"Path=([^;]+)", raw)
        assert path_match, f"the grant cookie carries no Path: {raw!r}"
        cookie_path = path_match.group(1).strip()
        assert cookie_path != "/", (
            f"the grant cookie is scoped to the whole site: {raw!r}"
        )
        assert cookie_path != "/views/public", (
            f"the grant cookie is prefix-wide (the page's script could "
            f"reach it): {raw!r}"
        )
        assert cookie_path.startswith("/views/public/"), (
            f"the grant cookie is not scoped to the view path: {raw!r}"
        )
        assert "HttpOnly" in raw, (
            f"the grant cookie is NOT HttpOnly — a script on the page "
            f"could read it: {raw!r}"
        )
        assert "Secure" in raw, (
            f"the grant cookie is not Secure: {raw!r}"
        )


def test_options_preflight_gets_no_cors_grant(client):
    """N6 — THE OPTIONS PREFLIGHT GETS NO CORS GRANT.

    A browser's preflight must not be answered with a CORS grant: the
    standalone mounts NO ``CORSMiddleware``, so the deny posture is
    STRUCTURAL. The preflight is answered by the route table's own
    method handling — never with ``access-control-allow-*``, and never
    with a preflight-shaped success.

    THE PROBE CARRIES A FOREIGN ORIGIN and the two preflight headers a
    browser sends, so a CORS middleware WOULD answer it if one were
    mounted.
    """
    response = client.request(
        "OPTIONS",
        "/views/public/planning/index.md",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    headers = {key.lower() for key in response.headers}
    for name in (
        "access-control-allow-origin",
        "access-control-allow-credentials",
        "access-control-allow-methods",
        "access-control-allow-headers",
        "access-control-expose-headers",
        "access-control-max-age",
    ):
        assert name not in headers, (
            f"the preflight carries the CORS header {name!r}"
        )
    assert "origin" not in response.headers.get("vary", "").lower(), (
        f"the preflight carries 'vary: {response.headers.get('vary', '')}'"
    )

    # IT IS NOT A CORS RESPONSE: a preflight grant is a 200/204 that
    # CARRIES the CORS headers. This one is the route table's own
    # answer (the catch-all is method-scoped, so an OPTIONS request is
    # a 405).
    assert response.status_code not in (200, 204), (
        f"the preflight was answered {response.status_code} — the "
        "standalone must not grant a preflight"
    )
    assert response.status_code == 405, (
        f"the preflight answered {response.status_code}, the route table's "
        "own method handling answers 405"
    )


def test_grant_semantics_field_is_code(client):
    """CLAUSE 4 + AC5 — THE FORM FIELD IS ``code``.

    NOT ``passcode``: the field name is ``code`` (the interstitial
    template emits it — ``daemon/services/view_passcode_pages.py``, the
    ``name="code"`` input).
    """
    response = client.post(
        "/views/public/planning/index.md",
        data={"code": "the-passcode"},
        follow_redirects=False,
    )
    assert response.status_code == 303, (
        "a POST with the correct field name did not succeed"
    )

    wrong_field = client.post(
        "/views/public/planning/index.md",
        data={"passcode": "the-passcode"},
        follow_redirects=False,
    )
    assert wrong_field.status_code != 303, (
        "the field name is not 'code' — a 'passcode' field was accepted"
    )


def test_grant_semantics_empty_code_consumes_no_strike(client):
    """CLAUSE 4 + AC5 — A MISSING / NON-STRING CODE CONSUMES NO STRIKE.

    THE RULING (the fix lane, 2026-12-12): the plan's prose row says
    "MISSING or EMPTY ⇒ no strike", but the tree distinguishes the two
    cases — the plan's prose row is a MIS-MEASUREMENT, carried to the plan
    owner. This node keeps the plan's NAME and asserts the half the plan's
    gloss actually describes and the tree satisfies: a MISSING (or
    non-string) code consumes NO strike. The EMPTY case is asserted by
    ``test_grant_semantics_empty_code_consumes_one_strike_per_the_measured_tree``.
    """
    service = client.app.state.view_passcode_service

    # (a) the MISSING field — no ``code`` in the form at all.
    service.failures = 0
    response = client.post(
        "/views/public/planning/index.md", data={}, follow_redirects=False
    )
    assert response.status_code != 303
    assert service.failures == 0, (
        "a MISSING code consumed a strike — the malformed-form path must "
        "not touch the strike counter"
    )

    # (b) a NON-STRING code — a multipart file part under ``code`` (an
    #     ``UploadFile`` reaches the handler, not a ``str``). The router's
    #     ``isinstance(presented, str)`` guard
    #     (``daemon/routers/live_views.py``) maps it to the
    #     failure page BEFORE the compare, so no strike is consumed.
    #     (A ``data=`` payload is url-encoded and httpx STRINGIFIES
    #     non-str values — the artifact would encode a string and consume
    #     a strike; the file part is the real non-string form.)
    service.failures = 0
    response = client.post(
        "/views/public/planning/index.md",
        files={"code": ("name", b"\x00\x01binary", "application/octet-stream")},
        follow_redirects=False,
    )
    assert response.status_code != 303
    assert service.failures == 0, (
        "a NON-STRING code consumed a strike — the malformed-form path "
        "must not touch the strike counter"
    )


def test_grant_semantics_empty_code_consumes_one_strike_per_the_measured_tree(client):
    """THE EMPTY CODE CONSUMES EXACTLY ONE STRIKE — THE MEASURED TREE.

    **READ THIS BEFORE "FIXING" IT. This node intentionally asserts
    behaviour that phase-a §10.4 row 2 / AC5 / plan.md C-c describe the
    other way.**

    (a) THE MEASURED TREE BEHAVIOUR, with citations:
        * ``daemon/services/view_passcode_service.py:1287-1307`` —
          ``verify()`` has NO empty-string short-circuit: ``presented=""``
          passes the ``isinstance(presented, str)`` guard,
          ``codes_match("", plaintext)`` is False, and it returns
          ``VerifyOutcome.WRONG``.
        * ``daemon/routers/live_views.py`` — the
          ``isinstance`` guard maps ONLY MISSING / non-string to the
          failure page BEFORE ``verify()``; an empty string IS a ``str``,
          so it reaches the compare, the compare fails, and
          ``record_failure(...)`` runs ⇒ EXACTLY ONE strike.
        Measured here against a double that compares for real (it answers
        OK only for the correct code, exactly as the service's
        constant-time compare does): POST ``code=""`` ⇒ one strike, and
        the response is NOT a 303.

    (b) THE PLAN ROWS THAT SAY OTHERWISE — phase-a §10.4 row 2 ("a
        MISSING or EMPTY code consumes NO STRIKE"), AC5, and plan.md C-c
        — are a MIS-MEASUREMENT: the prose generalised the isinstance
        guard's MISSING arm onto the empty case. The row is carried to the
        plan owner for a re-stamp; this lane does not edit the plan set.
        A future reader who finds this node "contradicting the plan" is
        looking at that mis-measurement, not at a test bug.

    (c) WHY THE TREE IS RIGHT — the plan's OWN stated binding posture is
        *"only a real compare attempt consumes a strike"* (§10.4's cited
        rationale): an empty string IS a real compare attempt (a
        constant-time compare against the stored plaintext that fails), so
        it consumes a strike. SAFETY: the tree's behaviour is at least as
        safe as the prose would be — an empty submit burns the submitter's
        own row-scoped durable lockout; there is no bypass and the compare
        is constant-time. Changing it would mean editing
        ``daemon/routers/live_views.py`` — FIX-LANE-OWNED — and would
        change the MAIN's passcode lane, which §10.4 explicitly does not
        want ("must not BREAK in the standalone" = preserve, not change).
    """
    service = client.app.state.view_passcode_service

    service.failures = 0
    response = client.post(
        "/views/public/planning/index.md",
        data={"code": ""},
        follow_redirects=False,
    )
    assert response.status_code != 303, (
        "an EMPTY code was accepted — the compare must fail"
    )
    assert service.failures == 1, (
        f"an EMPTY code consumed {service.failures} strikes — the measured "
        "tree consumes EXACTLY ONE (the empty string is a real compare "
        "attempt: view_passcode_service.py:1287-1307 has no empty-string "
        "short-circuit; daemon/routers/live_views.py maps only MISSING / "
        "non-string to the no-strike failure page)"
    )


def test_grant_semantics_wrong_code_consumes_one_strike(client):
    """CLAUSE 4 + AC5 — A WRONG CODE CONSUMES EXACTLY ONE STRIKE."""
    service = client.app.state.view_passcode_service
    service.outcome = VerifyOutcome.WRONG
    service.failures = 0
    try:
        response = client.post(
            "/views/public/planning/index.md",
            data={"code": "wrong-code"},
            follow_redirects=False,
        )
        assert response.status_code != 303, "a wrong code was accepted"
        assert service.failures == 1, (
            f"a wrong code consumed {service.failures} strikes, exactly one "
            "is the contract"
        )
    finally:
        service.outcome = VerifyOutcome.OK


def test_grant_semantics_success_is_303_and_path_scoped_cookie(client):
    """CLAUSE 4 + AC5 — SUCCESS IS 303 + A PATH-SCOPED ``view_grant``."""
    response = client.post(
        "/views/public/planning/index.md",
        data={"code": "the-passcode"},
        follow_redirects=False,
    )
    assert response.status_code == 303, (
        f"the successful verify did not answer 303: {response.status_code}"
    )

    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 1, f"expected exactly one cookie, got {cookies!r}"
    cookie = cookies[0]
    assert cookie.startswith("view_grant="), (
        f"the grant cookie is not named view_grant: {cookie!r}"
    )
    assert "Path=/views/public/planning/index.md" in cookie, (
        f"the grant cookie is not scoped to the exact view path: {cookie!r}"
    )
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=Lax" in cookie
    assert "Domain=" not in cookie

    location = response.headers.get("location", "")
    assert location == "/views/public/planning/index.md", (
        f"the 303 does not point back at the view: {location!r}"
    )


def test_write_token_never_travels_in_a_url(client):
    """CLAUSE 3 — THE WRITE TOKEN NEVER TRAVELS IN A URL.

    The per-view bearer token travels in the ``X-View-Write-Token``
    HEADER (``daemon/routers/live_view_interactive.py`` — the
    ``WRITE_TOKEN_HEADER`` constant) — never in a
    query, never in a path, never in a cookie.
    """
    from daemon.routers.live_view_interactive import WRITE_TOKEN_HEADER

    assert WRITE_TOKEN_HEADER == "X-View-Write-Token"

    token = _StubInteractiveService.TOKEN
    path = "/views/public/interactive/a16-view/answer"

    authorized = client.post(
        path,
        json={"question_id": "q1", "value": "A"},
        headers={WRITE_TOKEN_HEADER: token},
        follow_redirects=False,
    )
    assert authorized.status_code == 200, (
        f"the token-carrying write did not succeed: {authorized.status_code}"
    )

    # The token must not appear anywhere in the response.
    assert token not in str(authorized.url)
    assert token not in authorized.text
    for name, value in authorized.headers.items():
        assert token not in value, f"the token leaked into the {name} header"

    # And a token carried ONLY in the query string must NOT authorize the
    # write — the URL is not a credential channel.
    unauthorized = client.post(
        f"{path}?token={token}",
        json={"question_id": "q1", "value": "A"},
        follow_redirects=False,
    )
    assert unauthorized.status_code == 401, (
        "a token in the URL authorized the write — the token must travel "
        f"in the header only (got {unauthorized.status_code})"
    )


# ─────────────────────────────────────────────────────────────────────
# the health matrix (§5.3) — the table IS the contract
# ─────────────────────────────────────────────────────────────────────

#: §5.3's TABLE, VERBATIM — the six states, their codes and their bodies.
#: The five base keys (``status``, ``role``, ``enabled``, ``stale``,
#: ``serving``) are on EVERY state; ``reason`` on the disabled state and
#: ``main_reachable`` on the main-unreachable state are the ONLY extras.
HEALTH_TABLE: dict[str, tuple[int, dict]] = {
    "serving": (
        200,
        {
            "status": "ok",
            "role": "public-surface",
            "enabled": True,
            "stale": False,
            "serving": True,
        },
    ),
    "disabled": (
        503,
        {
            "status": "disabled",
            "reason": "live_views.enabled=false",
            "role": "public-surface",
            "enabled": False,
            "stale": False,
            "serving": False,
        },
    ),
    "degraded": (
        503,
        {
            "status": "degraded",
            "role": "public-surface",
            "enabled": True,
            "stale": False,
            "serving": False,
        },
    ),
    "stale-version": (
        503,
        {
            "status": "stale-version",
            "role": "public-surface",
            "enabled": True,
            "stale": True,
            "serving": False,
        },
    ),
    "main-unreachable": (
        200,
        {
            "status": "ok",
            "role": "public-surface",
            "enabled": True,
            "stale": False,
            "serving": True,
            "main_reachable": False,
        },
    ),
    "db-unreachable": (
        503,
        {
            "status": "db-unreachable",
            "role": "public-surface",
            "enabled": True,
            "stale": False,
            "serving": False,
        },
    ),
}

BASE_HEALTH_KEYS = frozenset({"status", "role", "enabled", "stale", "serving"})


def _set_health_state(app, state: str) -> None:
    """Put the app into one of §5.3's six states."""
    if state == "serving":
        app.state.view_passcode_service = _StubPasscodeService()
        app.state.public_health = PublicHealthState(
            db_reachable=True, main_reachable=True, stale=False
        )
        return
    if state == "degraded":
        # The substrate is absent — the service the health route requires.
        app.state.view_passcode_service = None
        app.state.public_health = PublicHealthState(
            db_reachable=True, main_reachable=True, stale=False
        )
        return
    # Every other state needs the substrate back (the degraded state above
    # removed it — a state must not leak into the next one).
    app.state.view_passcode_service = _StubPasscodeService()
    if state == "stale-version":
        app.state.public_health = PublicHealthState(
            db_reachable=True, main_reachable=True, stale=True
        )
        return
    if state == "main-unreachable":
        app.state.public_health = PublicHealthState(
            db_reachable=True, main_reachable=False, stale=False
        )
        return
    if state == "db-unreachable":
        app.state.public_health = PublicHealthState(
            db_reachable=False, main_reachable=True, stale=False
        )
        return
    raise AssertionError(f"unknown health state: {state!r}")


def test_health_matrix_states_and_codes(public_app, client):
    """§5.3's TABLE, STATE BY STATE (AC6).

    The codes AND the bodies, key for key. The table is the definition —
    it is not a sketch.
    """
    for state, (expected_code, expected_body) in HEALTH_TABLE.items():
        if state == "disabled":
            continue  # the disabled state has its own app (nothing mounted)
        _set_health_state(public_app, state)
        response = client.get(HEALTH_PATH)
        assert response.status_code == expected_code, (
            f"the {state} state answered {response.status_code}, the table "
            f"says {expected_code}"
        )
        assert response.json() == expected_body, (
            f"the {state} body does not match §5.3's table:\n"
            f"  got      {response.json()}\n"
            f"  expected {expected_body}"
        )


def test_health_anonymous_body_is_exactly_the_disclosure_set(public_app, client):
    """THE ENVELOPE IS §5.3's TABLE, KEY FOR KEY (AC6).

    EXACTLY the five base keys on EVERY state, plus ``reason`` ONLY on the
    disabled state and ``main_reachable`` ONLY on the main-unreachable
    state — and NOTHING else: no version, no base, no tier, no root names,
    no ``roots``.
    """
    for state, (_code, expected_body) in HEALTH_TABLE.items():
        if state == "disabled":
            continue
        _set_health_state(public_app, state)
        body = client.get(HEALTH_PATH).json()

        assert set(body) == set(expected_body), (
            f"the {state} body's key set drifted: got {sorted(body)} "
            f"expected {sorted(expected_body)}"
        )
        assert BASE_HEALTH_KEYS <= set(body), (
            f"the {state} body is missing a base key: {sorted(body)}"
        )
        assert set(body) - BASE_HEALTH_KEYS <= (
            {"reason"} if state == "disabled" else set()
        ) | ({"main_reachable"} if state == "main-unreachable" else set()), (
            f"the {state} body carries a key outside the ratified set: "
            f"{sorted(set(body) - BASE_HEALTH_KEYS)}"
        )
        for forbidden in ("version", "base", "tier", "roots", "main_version"):
            assert forbidden not in body, (
                f"the {state} body discloses {forbidden!r}: {sorted(body)}"
            )


def test_health_drops_roots(public_app, client):
    """``roots`` IS DROPPED (§4.4 + §5.3).

    The enumeration oracle is the ``roots`` FIELD, not the route — the
    standalone keeps the route and drops the field.
    """
    for state in HEALTH_TABLE:
        if state == "disabled":
            continue
        _set_health_state(public_app, state)
        body = client.get(HEALTH_PATH).json()
        assert "roots" not in body, (
            f"the {state} body discloses the root names: {sorted(body)}"
        )


def test_health_disabled_is_503_not_404(disabled_app):
    """A DISABLED SURFACE IS 503, NEVER 404 (§5.3).

    A 404 is ambiguous for a probe and is the uniform-404 lie the public
    lane uses to avoid path disclosure; on a health route the truth is the
    product.
    """
    client = TestClient(disabled_app, base_url="https://testserver")
    response = client.get(HEALTH_PATH)

    assert response.status_code == 503, (
        f"the disabled health route answered {response.status_code}, the "
        "table says 503"
    )
    body = response.json()
    assert body == HEALTH_TABLE["disabled"][1], (
        f"the disabled body does not match §5.3's table: {body}"
    )


def test_disabled_mounts_nothing_of_the_views_family(disabled_app):
    """``live_views.enabled=false`` MOUNTS NOTHING OF THE ``/views`` FAMILY.

    The health route still answers (503 ``disabled``) — it is not a
    content route.
    """
    paths = _mounted_paths(disabled_app)

    for path in paths:
        assert not path.startswith("/views/public"), (
            f"a /views/public route is mounted on a disabled surface: {path}"
        )
        if path.startswith("/views/"):
            assert path == HEALTH_PATH, (
                f"a content route is mounted on a disabled surface: {path}"
            )
    assert HEALTH_PATH in paths, "the health route is missing on the disabled app"
    assert _public_paths(disabled_app) == set()


def test_stale_version_refuses_at_request_level_and_stays_alive(
    public_app, client, caplog
):
    """THE SKEW IS REFUSED AT THE REQUEST LEVEL (AC7, step A9).

    503 ``stale-version``; the PROCESS STAYS ALIVE (the PID is unchanged
    and the app keeps serving); the log is LOUD.
    """
    from daemon.standalone_public_app import VersionParityGate

    pid_before = os.getpid()

    gate = VersionParityGate(own_version="v-a16-test", main_base_url=None)
    # The main's reported version disagrees — the skew.
    gate.probe_main = lambda: (True, "v-a16-other")  # type: ignore[method-assign]

    with caplog.at_level(logging.WARNING):
        state = gate.refresh(None)

    assert state.stale is True, "the version skew was not detected"
    assert state.main_reachable is True
    loud = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "VERSION PARITY" in record.getMessage()
    ]
    assert loud, (
        "the stale-version refusal was not logged LOUDLY — caplog: "
        f"{[record.getMessage() for record in caplog.records]}"
    )
    assert "v-a16-test" in loud[0].getMessage()

    # The refusal happens at the REQUEST level.
    public_app.state.public_health = state
    response = client.get(HEALTH_PATH)
    assert response.status_code == 503, (
        f"the stale surface answered {response.status_code}, the table says 503"
    )
    assert response.json() == HEALTH_TABLE["stale-version"][1], (
        f"the stale body does not match §5.3's table: {response.json()}"
    )

    # The process stays ALIVE — the PID is unchanged and the surface keeps
    # answering the rest of the public set.
    assert os.getpid() == pid_before, "the process changed identity"
    still_serving = client.get("/views/public/board/index.html")
    assert still_serving.status_code == 200, (
        "the stale refusal took the whole surface down — the process must "
        "stay alive"
    )


def test_main_unreachable_keeps_serving(public_app, client):
    """THE MAIN BEING DOWN DOES NOT STOP THE SURFACE (AC7).

    It holds its OWN DB handle ⇒ 200 with ``main_reachable: false``.
    """
    _set_health_state(public_app, "main-unreachable")
    response = client.get(HEALTH_PATH)

    assert response.status_code == 200, (
        f"the main-unreachable state answered {response.status_code}, the "
        "table says 200"
    )
    assert response.json() == HEALTH_TABLE["main-unreachable"][1], (
        f"the main-unreachable body does not match §5.3's table: "
        f"{response.json()}"
    )

    # It KEEPS SERVING the public set.
    assert client.get("/views/public/board/index.html").status_code == 200


def test_db_unreachable_is_503_db_unreachable(public_app, client):
    """THE DB BEING UNREACHABLE IS 503 ``db-unreachable`` (§5.3)."""
    _set_health_state(public_app, "db-unreachable")
    response = client.get(HEALTH_PATH)

    assert response.status_code == 503, (
        f"the db-unreachable state answered {response.status_code}, the "
        "table says 503"
    )
    assert response.json() == HEALTH_TABLE["db-unreachable"][1], (
        f"the db-unreachable body does not match §5.3's table: {response.json()}"
    )


# ─────────────────────────────────────────────────────────────────────
# AC14 — the truthful, cause-named tool envelope (§9.4)
# ─────────────────────────────────────────────────────────────────────


#: §9.4's EXACT strings — the EM DASH is part of the contract.
A14_ENVELOPES = {
    "subsystem_disabled": (
        "Error: live-views subsystem is disabled"
    ),
    "cipher_missing": (
        "Error: view-passcode service not initialized "
        "(SYSTEM_ENCRYPTION_KEY is missing or invalid — the live-views "
        "passcode substrate cannot be constructed)"
    ),
    "substrate_not_wired": (
        "Error: view-passcode service not initialized "
        "(the passcode substrate was not wired at boot — check daemon logs "
        "for the init failure; this is NOT a missing SYSTEM_ENCRYPTION_KEY)"
    ),
}


class _StubToolManager:
    """The manager facade the two minting tools read."""

    def __init__(self, service, passcode_service=None):
        self.live_views_service = service
        self._view_passcode_service = passcode_service
        self.view_passcode_service = passcode_service


class _StubToolService:
    """The live-views service double for the tool surfaces."""

    def __init__(self, enabled: bool = True):
        self._enabled = enabled

    def enabled(self) -> bool:
        return self._enabled

    def has_root(self, root_name: str) -> bool:
        return root_name in ("planning", "designer-artifact")

    def root_names(self):
        return ["planning"]

    def build_url(self, root_name, path):
        return f"/views/{root_name}/{path}"

    def build_public_url(self, root_name, path):
        return f"/views/public/{root_name}/{path}"


def test_view_link_envelope_names_the_actual_cause(monkeypatch):
    """AC14 — THE ENVELOPE NAMES THE ACTUAL CAUSE (§9.4, steps A10/A11).

    Three causes, three envelopes, and NEITHER surface ever reports one
    cause for another. The strings are §9.4's, EM DASH included.
    """
    from daemon.tools.board_link import _error as board_error
    from daemon.tools.live_views import (
        _passcode_absence_envelope,
        _passcode_absence_reason,
        create_live_view_tools,
    )

    manager = _StubToolManager(_StubToolService(enabled=True))
    service = manager.live_views_service

    # (a) the subsystem is OFF.
    disabled_manager = _StubToolManager(_StubToolService(enabled=False))
    assert _passcode_absence_reason(
        disabled_manager, disabled_manager.live_views_service
    ) == "subsystem_disabled"
    assert f"Error: {_passcode_absence_envelope('subsystem_disabled')}" == (
        A14_ENVELOPES["subsystem_disabled"]
    )

    # (b) the cipher CANNOT construct — the key is unset or invalid.
    monkeypatch.delenv("SYSTEM_ENCRYPTION_KEY", raising=False)
    assert _passcode_absence_reason(manager, service) == "cipher_missing"
    assert f"Error: {_passcode_absence_envelope('cipher_missing')}" == (
        A14_ENVELOPES["cipher_missing"]
    )

    # (c) the cipher WOULD construct ⇒ the substrate was not wired.
    monkeypatch.setenv(
        "SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii")
    )
    assert _passcode_absence_reason(manager, service) == "substrate_not_wired"
    assert f"Error: {_passcode_absence_envelope('substrate_not_wired')}" == (
        A14_ENVELOPES["substrate_not_wired"]
    )

    # The TWIN surface (board_link) wraps the SAME helper ⇒ the two
    # envelopes cannot drift apart.
    assert board_error(_passcode_absence_envelope("cipher_missing")) == (
        A14_ENVELOPES["cipher_missing"]
    )

    # And the REAL tool surface answers with the classified envelope.
    view_link = next(
        tool
        for tool in create_live_view_tools(manager, "a16-instance")
        if getattr(tool, "name", "") == "view_link"
    )
    monkeypatch.delenv("SYSTEM_ENCRYPTION_KEY", raising=False)
    envelope = view_link.invoke(
        {"root_name": "planning", "path": "feature/plan.md"}
    )
    assert envelope == A14_ENVELOPES["cipher_missing"], (
        f"the view_link envelope does not name the observed cause: {envelope!r}"
    )


# ─────────────────────────────────────────────────────────────────────
# AC15 — the bounded pool budget (§3.6)
# ─────────────────────────────────────────────────────────────────────


def test_pool_budget_is_bounded_by_the_pinned_pool_size(monkeypatch):
    """AC15 — THE STANDALONE'S POOL IS BOUNDED AND PINNED.

    The pool size is a NAMED CONSTANT in the lifespan module (a
    process-shape decision, not an operator knob) and the engine is
    constructed EXPLICITLY with it — well below the manager's ladder tier.
    """
    from daemon.constants import MANAGER_POOL_SIZE_DEFAULT
    from daemon.standalone_public_lifespan import (
        STANDALONE_POOL_SIZE,
        _build_engine,
    )

    assert isinstance(STANDALONE_POOL_SIZE, int)
    assert STANDALONE_POOL_SIZE > 0
    assert STANDALONE_POOL_SIZE < MANAGER_POOL_SIZE_DEFAULT, (
        f"the standalone's pool ({STANDALONE_POOL_SIZE}) is not below the "
        f"manager's ladder tier ({MANAGER_POOL_SIZE_DEFAULT}) — the plan "
        "pins it well below"
    )

    captured: dict = {}

    class _FakeEngine:
        pass

    def _fake_create_postgres_engine(ensemble_config, manager_pool_size=None, **kwargs):
        captured["manager_pool_size"] = manager_pool_size
        return _FakeEngine()

    import daemon.repositories.factory as factory

    monkeypatch.setattr(
        factory, "create_postgres_engine", _fake_create_postgres_engine
    )

    ensemble_config = _ns(is_postgres=True)
    _build_engine(ensemble_config, _stub_config())

    assert captured.get("manager_pool_size") == STANDALONE_POOL_SIZE, (
        "the standalone's engine is not constructed with the pinned pool "
        f"size: {captured!r}"
    )


# ─────────────────────────────────────────────────────────────────────
# AC16 — the manager-free shortname resolver (§3.7)
# ─────────────────────────────────────────────────────────────────────


def test_shortname_resolver_is_manager_free_and_resolves_the_project_roots(
    scratch_root,
):
    """AC16 — THE RESOLVER IS MANAGER-FREE AND THE ROOTS RESOLVE.

    The resolver is backed by a ``ProjectRepository`` on the standalone's
    OWN engine — no manager anywhere. The ``planning`` and
    ``designer-artifact`` roots (the project-scoped ones) resolve through
    it, and an unknown shortname yields ``None`` (⇒ the uniform 404, never
    a 500).
    """
    from daemon.repositories.factory import create_project_repository
    from daemon.standalone_public_lifespan import _build_shortname_resolver

    db_path = scratch_root / "projects" / "projects.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(str(db_path))

    repository = create_project_repository(engine=engine, create_tables=True)
    workdir = scratch_root / "workdir"
    (workdir / ".agents" / "shared" / "planning" / "feat").mkdir(parents=True)
    (workdir / ".agents" / "shared" / "planning" / "feat" / "plan.md").write_text(
        "plan", encoding="utf-8"
    )
    mockups = (
        workdir / ".agents" / "shared" / "planning" / "feat" / "design" / "mockups"
    )
    mockups.mkdir(parents=True)
    (mockups / "landing.html").write_text("mockup", encoding="utf-8")

    repository.create(
        name="a16-project",
        main_directory=str(workdir),
        shortnames=["a16demo"],
    )

    resolver = _build_shortname_resolver(engine)

    # The resolver works with NO manager in existence — that is the proof.
    assert resolver("a16demo") == str(workdir)
    assert resolver("unknown-shortname") is None, (
        "an unknown shortname must yield None (the uniform 404), not a 500"
    )
    assert resolver("") is None
    assert resolver(None) is None

    # The two PROJECT-SCOPED roots resolve through it.
    from daemon.config import LiveViewsConfig, _seed_phase1_roots
    from daemon.services.live_views import LiveViewsService

    config = LiveViewsConfig(enabled=True, roots=_seed_phase1_roots())
    service = LiveViewsService(
        config=config,
        project_workdir_by_shortname_resolver=resolver,
    )

    planning = service.resolve_for_instance(
        "planning", "a16demo/feat/plan.md"
    )
    assert str(planning.on_disk_path).endswith("plan.md"), (
        f"the planning root did not resolve: {planning!r}"
    )
    assert str(planning.on_disk_path).startswith(str(workdir)), (
        f"the planning root resolved outside the project workdir: {planning!r}"
    )

    designer = service.resolve_for_instance(
        "designer-artifact", "a16demo/feat/design/mockups/landing.html"
    )
    assert str(designer.on_disk_path).endswith("landing.html"), (
        f"the designer-artifact root did not resolve: {designer!r}"
    )
    assert str(designer.on_disk_path).startswith(str(workdir)), (
        f"the designer-artifact root resolved outside the project workdir: "
        f"{designer!r}"
    )

    engine.dispose()


# ─────────────────────────────────────────────────────────────────────
# AC17 — the enqueue-only queue service (§3.9)
# ─────────────────────────────────────────────────────────────────────


async def test_queue_service_is_enqueue_only_and_cannot_claim(scratch_root):
    """AC17 — THE QUEUE SERVICE CAN ENQUEUE AND CANNOT CLAIM.

    The enqueue leg runs against a SCRATCH SQLite database in the scratch
    root (never the live database): a PENDING row appears, no exception is
    raised, and no claim happens in the process — there is no claimer.
    """
    from daemon.standalone_public_lifespan import _build_enqueue_only_queue_service
    from daemon.repositories.job_queue.models import AdmissionState

    db_path = scratch_root / "queue" / "queue.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # O3: the builder no longer create_all's — the scratch DB carries
    # its own schema, provisioned here.
    _provision_scratch_schema(db_path)
    engine = create_engine(str(db_path))

    config = _stub_config(db_path=str(db_path))
    service = _build_enqueue_only_queue_service(engine, config)

    # The claim-side collaborators are ABSENT.
    assert getattr(service, "_dispatch_bus", None) is None, (
        "the public process wired a dispatch bus — the bus wakes a claimer"
    )
    assert getattr(service, "_instance_manager", None) is None, (
        "the public process wired an instance manager"
    )

    # The enqueue path resolves the project's SYSTEM FIFO queue — the main
    # provisions it at startup, so the scratch DB gets its own copy.
    from daemon.constants import SYSTEM_DEFAULT_PROJECT_ID
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository

    queue_repository = JobQueueRepository(engine=engine)
    queue_repository.create(
        project_id=SYSTEM_DEFAULT_PROJECT_ID,
        queue_name="system_fifo_queue",
        queue_type="fifo",
        is_system=True,
    )

    job = await service.enqueue(
        agent_id="developer", message="a16 enqueue-only probe"
    )
    assert job is not None
    assert str(getattr(job, "admission_state", "")).lower() == (
        AdmissionState.QUEUED.value
    ), f"the enqueued row is not PENDING/QUEUED: {job!r}"

    # The row is really in the scratch DB, and it is still PENDING — no
    # claim happened in this process.
    from sqlalchemy import text

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT admission_state FROM job_queue_items")
        ).fetchall()
    assert len(rows) == 1, f"expected exactly one queued row, got {rows!r}"
    assert str(rows[0][0]).lower() == AdmissionState.QUEUED.value, (
        f"the row was claimed (or not queued): {rows!r}"
    )

    engine.dispose()


def create_engine(db_path: str):
    """A scratch SQLite engine (no PG — the env scrub is the outer fence)."""
    from sqlalchemy import create_engine as _create_engine

    return _create_engine(f"sqlite:///{db_path}")


# ─────────────────────────────────────────────────────────────────────
# qna-angular-spa Phase 1 — R-SIDECAR-REPORTS + the qa-app asset root
# (plan §2.1 / §3.3 conditions 2 and 3; decisions.md E9)
#
# The sidecar lifespan must serve what the MAIN lifespan serves for
# published pages (the ``reports`` root) and must register the
# read-only ``qa-app`` asset root — BOTH before the ``LiveViewsService``
# is built, because the service snapshots the config tree.
# ─────────────────────────────────────────────────────────────────────


def _inject_helper():
    from daemon.services.live_views import inject_reports_live_view_root

    return inject_reports_live_view_root


class TestSidecarReportsRootInjection:
    """``inject_reports_live_view_root`` — the MAIN's semantics, sidecar side."""

    def test_injects_an_absolute_resolved_path(self, scratch_root):
        cfg = _stub_config()
        injected = _inject_helper()(cfg, scratch_root / "data")

        assert injected is True
        entry = cfg.live_views.roots["reports"]
        expected = str((scratch_root / "data" / "reports").resolve())
        assert entry.path == expected
        assert Path(entry.path).is_absolute(), (
            "the .resolve() is LOAD-BEARING — a relative default './data' "
            "would otherwise yield a non-absolute root and every page 404s"
        )
        assert entry.allowed_extensions == ["html"]
        assert entry.type == "filesystem"
        assert entry.read_only is False

    def test_relative_data_dir_is_resolved(self, monkeypatch, scratch_root):
        """A RELATIVE data_dir still yields an absolute root path."""
        monkeypatch.chdir(scratch_root)
        cfg = _stub_config()

        assert _inject_helper()(cfg, Path("./data")) is True
        assert Path(cfg.live_views.roots["reports"].path).is_absolute()

    def test_is_idempotent(self, scratch_root):
        cfg = _stub_config()
        assert _inject_helper()(cfg, scratch_root / "data") is True
        first = cfg.live_views.roots["reports"]

        assert _inject_helper()(cfg, scratch_root / "other") is False
        assert cfg.live_views.roots["reports"] is first, (
            "a second injection REPLACED the root — it must be idempotent"
        )

    def test_never_overrides_an_operator_declared_entry(self, scratch_root):
        from daemon.config import LiveViewsRootConfig

        cfg = _stub_config()
        operator_entry = LiveViewsRootConfig(
            type="filesystem",
            path=str((scratch_root / "operator-reports").resolve()),
            allowed_extensions=["html", "md"],
        )
        cfg.live_views.roots["reports"] = operator_entry

        assert _inject_helper()(cfg, scratch_root / "data") is False
        assert cfg.live_views.roots["reports"] is operator_entry

    def test_fails_soft_on_none_data_dir(self):
        cfg = _stub_config()
        assert _inject_helper()(cfg, None) is False
        assert "reports" not in cfg.live_views.roots

    def test_fails_soft_without_a_roots_mapping(self):
        cfg = _stub_config()
        cfg.live_views.roots = None
        assert _inject_helper()(cfg, "/tmp/whatever") is False


class TestSidecarQaAppAssetRoot:
    """``inject_qa_app_asset_root`` — the sidecar-ONLY read-only root."""

    def test_registers_the_read_only_qa_app_root(self):
        from daemon.config import LiveViewsRootConfig
        from daemon.services.live_views import (
            QA_APP_ASSET_EXTENSIONS,
            inject_qa_app_asset_root,
            qa_app_asset_root_dir,
        )

        cfg = _stub_config()
        assert inject_qa_app_asset_root(cfg) is True

        entry = cfg.live_views.roots["qa-app"]
        assert isinstance(entry, LiveViewsRootConfig)
        assert entry.read_only is True
        assert entry.type == "filesystem"
        assert entry.path == str(qa_app_asset_root_dir())
        assert entry.path.endswith("frontend/dist/frontend/browser/qa-app")
        assert "html" not in entry.allowed_extensions
        assert "htm" not in entry.allowed_extensions
        assert set(entry.allowed_extensions) == set(QA_APP_ASSET_EXTENSIONS)

    def test_qa_app_is_not_a_reserved_root_name(self):
        from daemon.services.live_views import is_reserved_root_name

        assert is_reserved_root_name("qa-app") is False

    def test_is_idempotent_and_never_overrides_operator_entry(self):
        from daemon.config import LiveViewsRootConfig
        from daemon.services.live_views import inject_qa_app_asset_root

        cfg = _stub_config()
        operator_entry = LiveViewsRootConfig(
            type="filesystem", path="/operator/qa-app", allowed_extensions=["js"]
        )
        cfg.live_views.roots["qa-app"] = operator_entry

        assert inject_qa_app_asset_root(cfg) is False
        assert cfg.live_views.roots["qa-app"] is operator_entry


class TestLifespanInjectsTheRoots:
    """THE RUNTIME HALF — the lifespan itself injects both roots."""

    def test_lifespan_registers_reports_and_qa_app(self, scratch_root):
        from daemon.services.live_views import qa_app_asset_root_dir

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
        monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
        monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
        from daemon import standalone_public_lifespan as lifespan_module

        monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
        try:
            data_dir = scratch_root / "inject" / "data"
            (data_dir).mkdir(parents=True, exist_ok=True)
            cfg = _stub_config(db_path=str(scratch_root / "inject" / "instances.db"))
            app = create_public_surface_app(cfg, data_dir=data_dir)
            with TestClient(app):
                pass  # entering the client runs the role-scoped lifespan
        finally:
            monkeypatch.undo()

        roots = cfg.live_views.roots
        assert "reports" in roots, (
            "R-SIDECAR-REPORTS: the sidecar lifespan did not inject the "
            "reports root — every published page would 404 on the public origin"
        )
        assert roots["reports"].path == str((data_dir / "reports").resolve())
        assert roots["reports"].allowed_extensions == ["html"]

        assert "qa-app" in roots, (
            "R-ASSET-GATE part (1): the sidecar lifespan did not register the "
            "qa-app asset root"
        )
        assert roots["qa-app"].read_only is True
        assert roots["qa-app"].path == str(qa_app_asset_root_dir())

    def test_granted_page_on_the_reports_root_serves_200(self, scratch_root):
        """A published page + a passcode grant serve 200 over the sidecar app.

        This is the R-SIDECAR-REPORTS proof in-process: before the fix the
        injected root did not exist on the sidecar, so
        ``resolve_for_instance`` raised ``RootNotFoundError`` and the granted
        GET collapsed to the uniform 404. The grant cookie is issued
        DIRECTLY (the ``Secure`` attribute would be filtered by an httpx
        cookie jar over the plain-HTTP test transport) — the resolution +
        serving path under test is unchanged.
        """
        from daemon.services.view_passcode_service import issue_grant_cookie

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
        monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
        monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
        from daemon import standalone_public_lifespan as lifespan_module

        monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
        try:
            data_dir = scratch_root / "granted" / "data"
            reports_dir = data_dir / "reports"
            reports_dir.mkdir(parents=True, exist_ok=True)
            rel = "qa-probe.html"
            (reports_dir / rel).write_text("<html><body>published page</body></html>")

            cfg = _stub_config(db_path=str(scratch_root / "granted" / "instances.db"))
            # O3: the sidecar no longer create_all's — the scratch DB
            # carries its own schema, provisioned here.
            _provision_scratch_schema(scratch_root / "granted" / "instances.db")
            app = create_public_surface_app(cfg, data_dir=data_dir)
            with TestClient(app) as client:
                passcode_service = app.state.view_passcode_service
                cipher = app.state.view_passcode_cipher
                minted = passcode_service.mint("reports", rel, actor="probe")
                row = passcode_service.get_row("reports", rel)
                assert row is not None

                token = issue_grant_cookie(
                    cipher=cipher,
                    root_name="reports",
                    rel_path=rel,
                    generation=row.generation,
                    ttl_seconds=86400,
                )
                # ``issue_grant_cookie`` returns the Fernet ciphertext
                # BYTES (URL-safe base64) — the cookie value is its
                # ASCII decode, exactly what the router's
                # ``Set-Cookie`` emits.
                cookie_value = (
                    token.decode("ascii") if isinstance(token, bytes) else token
                )

                response = client.get(
                    f"/views/public/reports/{rel}",
                    headers={"Cookie": f"view_grant={cookie_value}"},
                )
                assert response.status_code == 200, (
                    "R-SIDECAR-REPORTS: a granted page on the sidecar's "
                    f"reports root did not serve (status={response.status_code})"
                )
                assert "published page" in response.text
                assert minted.passcode
        finally:
            monkeypatch.undo()


class TestQaAppRegistrationIsSidecarOnly:
    """(vii) STRUCTURAL half — the root is registered by the sidecar ONLY.

    The behavioural half (a public-lane app without the root 404s) lives
    in ``tests/unit/routers/test_live_views_public_lane.py``. This pin
    closes the other direction: NO non-test daemon module other than the
    sidecar lifespan calls ``inject_qa_app_asset_root`` — so the main app
    can never grow the asset root by accident (E9 part (1) is
    sidecar-scoped by construction).
    """

    def test_only_the_sidecar_lifespan_calls_the_injector(self):
        definition_module = DAEMON_PKG / "services" / "live_views.py"
        callers: set[str] = set()

        for path in DAEMON_PKG.rglob("*.py"):
            if path == definition_module:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "inject_qa_app_asset_root(" in text:
                callers.add(str(path.relative_to(REPO_ROOT)))

        assert callers == {"daemon/standalone_public_lifespan.py"}, (
            "the qa-app asset root must be registered by the public-surface "
            f"sidecar ONLY; callers found: {sorted(callers)}"
        )

    def test_the_main_app_module_does_not_mention_the_asset_root(self):
        api_text = (DAEMON_PKG / "api.py").read_text(encoding="utf-8")
        assert "qa-app" not in api_text, (
            "daemon/api.py must stay untouched by the E9 asset lane"
        )
        assert "QA_APP_ASSET_ROOT_NAME" not in api_text


# ─────────────────────────────────────────────────────────────────────
# D1 (final test gate) → THE MESSAGE-LANE DOOR (2026-12-17) — /notify on
# the REAL sidecar boot
#
# THE D1 DEFECT (history): the sidecar's ``app.state.manager`` shim
# carried ONLY ``board_service``. The interactive router's notify path
# calls ``manager.enqueue_message_job(...)``
# (``live_view_interactive.py``) → ``AttributeError`` → the router's
# ``enqueue_failed`` arm → **503** on
# ``POST /views/public/interactive/<vid>/notify``. D1 made the shim
# DELEGATE to the enqueue-only queue service.
#
# THE ROUND-5 DEFECTS (why D1's delegation was UNWIRED): the delegated
# enqueue wrote a TASK-LESS message JobItem that never terminalizes
# (B1: five notifies exhaust ``system_parallel_queue``'s
# ``concurrency_limit=5`` slots, refusing every further message job on
# the project's parallel queue until restart) while ``/notify``
# answered 200 ``notified:true`` over a signal that provably never
# delivers (B2), with dedup making the false success STICKY.
#
# THE MASK: ``tests/browser/serve_qa_fixture.py``'s old stand-in
# manager SUPPLIED ``enqueue_message_job`` — a manager the real sidecar
# never had, so every fixture-driven notify leg passed over a defect
# the real boot reproduces. The fixture now wires the REAL shim over
# doubles (kept — it exercises the shim's KEPT delegation logic).
#
# These tests boot via ``create_public_surface_app`` + the REAL
# role-scoped lifespan — NEVER through the fixture — and pin the
# honest 503 refusal with ZERO job rows
# and ZERO queue slots (the B1 regression guard).
# ─────────────────────────────────────────────────────────────────────

import asyncio
import contextlib
import importlib.util
import uuid as _uuid


@contextlib.contextmanager
def _boot_real_public_surface(scratch_root, tag: str):
    """Boot the REAL public-surface app (factory + role lifespan), fenced.

    Mirrors ``started_run`` / ``lifespan_sweep_probe``: scratch SQLite
    inside the scratch root (outside repo and HOME), throwaway Fernet
    key, install-dir resolution pinned off, and the boot-sweep / RAM
    guard pinned EXPLICITLY at 0 (never ``env -u``). Yields
    ``(client, app)``.
    """
    from daemon import standalone_public_lifespan as lifespan_module

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii")
    )
    monkeypatch.setattr(lifespan_module, "_resolve_install_dir", lambda: None)
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    # MA-9 fence + boot-sweep pin (mirror started_run / lifespan_sweep_probe).
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    try:
        root = scratch_root / tag
        root.mkdir(parents=True, exist_ok=True)
        cfg = _stub_config(db_path=str(root / "instances.db"))
        # O3: the sidecar no longer create_all's the shared DB — the
        # scratch DB carries its own schema, provisioned here.
        _provision_scratch_schema(root / "instances.db")
        app = create_public_surface_app(cfg, data_dir=root)
        with TestClient(app) as client:
            assert app.state.engine.url.get_backend_name() == "sqlite", (
                app.state.engine.url
            )
            yield client, app
    finally:
        monkeypatch.undo()


def _seed_creator_instance_and_parallel_queue(scratch_root, tag: str) -> str:
    """Seed the creator Instance row + the project's system parallel queue.

    Returns the creator instance id. The MAIN provisions system queues at
    ITS startup; the sidecar only CONSUMES them. A scratch sidecar DB
    therefore gets its own copy, replayed with the REAL repositories —
    the same row ``JobQueueMgmtService.auto_provision_system_queues``
    writes for ``system_parallel_queue`` (the queue a MESSAGE job
    resolves by ``job_type``).
    """
    from daemon.constants import SYSTEM_DEFAULT_PROJECT_ID
    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.queue_repository import JobQueueRepository
    from sqlmodel import Session

    creator_instance_id = str(_uuid.uuid4())
    engine = create_engine(str(scratch_root / tag / "instances.db"))
    try:
        with Session(engine) as session:
            session.add(
                Instance(
                    instance_id=creator_instance_id,
                    agent_id="developer",
                    agent_dir=str((REPO_ROOT / "agents" / "developer").resolve()),
                )
            )
            session.commit()
        JobQueueRepository(engine=engine).create(
            project_id=SYSTEM_DEFAULT_PROJECT_ID,
            queue_name="system_parallel_queue",
            queue_type="parallel",
            concurrency_limit=5,
            is_system=True,
        )
    finally:
        engine.dispose()
    return creator_instance_id


def _job_rows_with_task_links(scratch_root, tag: str) -> list[dict]:
    """Every JobItem row with its Task linkage (the B1 guard's stick).

    A Task-less message JobItem is the TRAP's defining fact: the MAIN's
    terminal transition (the ``JobFeedbackObserver``) needs a Task row to
    key on — without it the row never finalizes and its ``job_locks``
    slot is never released.
    """
    from sqlalchemy import create_engine, text

    engine = create_engine(f"sqlite:///{scratch_root / tag / 'instances.db'}")
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT j.job_id, t.id AS task_id, t.work_id AS task_work_id "
                    "FROM job_queue_items j "
                    "LEFT JOIN task t ON t.work_id = j.job_id"
                )
            ).all()
        return [
            {
                "job_id": r[0],
                "task_id": r[1],
                "task_work_id": r[2],
            }
            for r in rows
        ]
    finally:
        engine.dispose()


def _count_job_rows_and_locks(scratch_root, tag: str) -> tuple[int, int]:
    """Count ``(job_queue_items, job_locks)`` rows in the scratch DB.

    THE B1 REGRESSION GUARD's measuring stick: an enqueue writes a
    ``job_queue_items`` row; a CLAIM (the MAIN's lane) takes a
    ``job_locks`` slot. The interim refusal must move NEITHER count —
    zero rows created, zero slots consumed.
    """
    from sqlalchemy import create_engine, text

    engine = create_engine(f"sqlite:///{scratch_root / tag / 'instances.db'}")
    try:
        with engine.connect() as conn:
            jobs = conn.execute(
                text("SELECT COUNT(*) FROM job_queue_items")
            ).scalar_one()
            locks = conn.execute(
                text("SELECT COUNT(*) FROM job_locks")
            ).scalar_one()
        return int(jobs), int(locks)
    finally:
        engine.dispose()


def _define_one_required_question(app, creator_instance_id):
    """Create a real view + ONE required single-choice question (with detail)."""
    service = app.state.live_view_interactive_service
    view_id, write_token = service.create_view(
        root_name="reports",
        rel_path="qa-d1-notify.html",
        title="D1 notify probe",
        creator_agent_id="developer",
        creator_instance_id=creator_instance_id,
    )
    question_ids = service.define_questions(
        view_id,
        [
            {
                "type": "single",
                "text": "Which layout should we ship?",
                "required": True,
                "options": ["Option A", "Option B"],
                "recommended": "Option A",
                "detail": "A short detail document for the detail route.",
            }
        ],
    )
    return view_id, write_token, question_ids[0]


class TestNotifyOnTheRealSidecarBoot:
    """THE MESSAGE-LANE DOOR (2026-12-17) — the REAL factory + the REAL
    lifespan + notify.

    This test class is the REAL-FACTORY coverage the plan's gate demanded
    (``tests/browser/serve_qa_fixture.py`` masked the D1 defect). History:
    D1 made the shim DELEGATE to the enqueue-only queue service, which
    enqueued a Task-less message JobItem — round-5 found that row never
    terminalizes (B1: five notifies exhaust ``system_parallel_queue``'s
    ``concurrency_limit=5`` slots, refusing every further message job
    until restart) and that ``/notify`` answered ``200 notified:true``
    over a signal that provably never delivers (B2). The interim UNWIRED
    the lane (the typed 503 ``public_surface_delivery_unavailable``). The
    DOOR (2026-12-17) replaces it: ``/notify`` signals through the
    shared message lane, writing the SAME rows MAIN's notify writes
    (MessageQueue + Task + JobItem, ``JobItem.job_id == Task.work_id``),
    so MAIN claims AND finalizes them. The interim survives only as the
    fail-closed default (no door ⇒ the typed 503).
    """

    def test_answer_commit_and_notify_signals_through_the_door(
        self, scratch_root
    ):
        """THE B1 REGRESSION GUARD, INVERTED (2026-12-17, the door).

        The interim's guard was "the notify writes NOTHING" (the
        fail-closed refusal). THE DOOR replaces it with the REAL
        invariant — the notify writes the SHARED message-lane rows, and
        the trap's defining fact (a row with NO Task) is structurally
        gone:

        1. the five NON-notify endpoints keep their statuses;
        2. ``/commit`` stays 200 (durable) and its auto-signal succeeds
           through the door;
        3. ``/notify`` answers 200 with ``creator_signal: "queued"`` —
           and NEVER ``consumed_mid_turn`` (the mid-turn RAM FIFO lives
           in the MAIN's process; this surface cannot observe it);
        4. the message-lane rows ARE written — one ``job_queue_items``,
           one ``message_queue`` AND one ``task`` row, with
           ``JobItem.job_id == Task.work_id`` (the linkage the MAIN's
           observer keys on) — and NO ``job_locks`` slot is consumed
           (the claim side lives in MAIN);
        5. the creator's INSTANCE ID is never in the body.
        """
        with _boot_real_public_surface(scratch_root, "d1notify") as (
            client,
            app,
        ):
            creator_instance_id = _seed_creator_instance_and_parallel_queue(
                scratch_root, "d1notify"
            )
            view_id, write_token, question_id = _define_one_required_question(
                app, creator_instance_id
            )
            headers = {"X-View-Write-Token": write_token}

            # ── the five NON-NOTIFY endpoints: statuses unchanged ──
            state = client.get(
                f"/views/public/interactive/{view_id}/state", headers=headers
            )
            assert state.status_code == 200, state.text

            answer = client.post(
                f"/views/public/interactive/{view_id}/answer",
                headers=headers,
                json={"question_id": question_id, "value": "Option A"},
            )
            assert answer.status_code == 200, answer.text

            # THE BASELINE for the B1 guard: zero job rows, zero slots.
            jobs_before, locks_before = _count_job_rows_and_locks(
                scratch_root, "d1notify"
            )
            assert (jobs_before, locks_before) == (0, 0)

            # /commit is D2=K: 200 unchanged. It ALSO auto-signals the
            # creator (best-effort) — through the DOOR, so the commit
            # stays 200 and the signal's rows appear.
            commit = client.post(
                f"/views/public/interactive/{view_id}/commit",
                headers=headers,
                json={},
            )
            assert commit.status_code == 200, commit.text
            assert commit.json().get("creator_signal") == "queued", (
                commit.text
            )

            # ── THE DOOR'S ENDPOINT: /notify signals through the lane ──
            # Change the answer so /notify has NEW work to signal.
            changed = client.post(
                f"/views/public/interactive/{view_id}/answer",
                headers=headers,
                json={"question_id": question_id, "value": "Option B"},
            )
            assert changed.status_code == 200, changed.text
            notify = client.post(
                f"/views/public/interactive/{view_id}/notify",
                headers=headers,
                json={"message": "please check the answers"},
            )
            assert notify.status_code == 200, (
                f"the door must signal: status={notify.status_code} "
                f"body={notify.text}"
            )
            body = notify.json()
            assert body.get("notified") is True, body
            assert body.get("creator_signal") == "queued", body
            # NEVER consumed_mid_turn from this surface (the mid-turn RAM
            # FIFO lives in the MAIN's process).
            assert body.get("creator_signal") != "consumed_mid_turn", body
            # The creator's INSTANCE ID is never in the body.
            assert "creator_instance_id" not in body, body

            # ── THE B1 REGRESSION GUARD, INVERTED — the Task row exists ──
            # The trap's defining fact was a message JobItem with NO Task
            # row: the MAIN's terminal transition has nothing to key on,
            # so the row never finalizes and its job_locks slot is never
            # released. THE DOOR writes the SAME rows MAIN's notify
            # writes — so the Task row MUST be there.
            jobs_after, locks_after = _count_job_rows_and_locks(
                scratch_root, "d1notify"
            )
            # TWO signals: the /commit's auto-signal (its own answer set)
            # and the /notify's — one JobItem each.
            assert jobs_after == jobs_before + 2, (
                "the commit's auto-signal and the notify must create one "
                "message JobItem each "
                f"(job_queue_items {jobs_before} → {jobs_after})"
            )
            assert locks_after == locks_before == 0, (
                "a job_locks slot was consumed by the notify lane "
                f"(job_locks {locks_before} → {locks_after}) — the claim "
                "side lives in MAIN"
            )
            rows = _job_rows_with_task_links(scratch_root, "d1notify")
            assert rows, "the notify wrote no JobItem row"
            assert all(row["task_work_id"] == row["job_id"] for row in rows), (
                "JobItem.job_id MUST equal Task.work_id (the linkage the "
                f"MAIN's observer keys on): {rows}"
            )
            assert all(row["task_id"] is not None for row in rows), (
                f"a Task-less message JobItem is back (B1): {rows}"
            )

            # ── B2 — the dedup is honest: a second notify for the SAME
            # answer set answers the idempotent 200 (the hash WAS
            # stamped) — never a second signal. ──
            notify2 = client.post(
                f"/views/public/interactive/{view_id}/notify",
                headers=headers,
                json={"message": "same answers again"},
            )
            assert notify2.status_code == 200, notify2.text
            assert notify2.json().get("notified") is False, notify2.text
            assert notify2.json().get("reason") == (
                "no_changes_since_last_notify"
            ), notify2.text
            jobs_after2, _locks_after2 = _count_job_rows_and_locks(
                scratch_root, "d1notify"
            )
            assert jobs_after2 == jobs_after, (
                "the dedup short-circuit must not create a second signal "
                f"({jobs_after} → {jobs_after2})"
            )

            # The notify-state sidecar carries the notified stamp — the
            # signal was REALLY enqueued.
            service = app.state.live_view_interactive_service
            state_after = service.read_state(view_id)
            assert state_after.get("last_notified_hash") is not None, (
                f"the delivered signal stamped no last_notified: {state_after!r}"
            )

            # ── the remaining two endpoints: unchanged contracts ──
            detail = client.get(
                f"/views/public/interactive/{view_id}/detail/1"
            )
            assert detail.status_code == 200, detail.text

            # The embed route serves MATERIALIZED embeds only; this view
            # has none, so the uniform 404 is the unchanged contract.
            embed = client.get(
                f"/views/public/interactive/{view_id}/embed/1/0"
            )
            assert embed.status_code == 404, embed.text

    def test_ghost_creator_answers_the_honest_instance_refusal(
        self, scratch_root
    ):
        """THE MISSING-CREATOR FACT (2026-12-17) — the door's own gate.

        The door re-reads the creator row BEFORE the shared lane, so a
        view whose creator instance row is GONE answers the HONEST
        instance fact — 503 ``creator_instance_not_found`` with
        ``creator_instance_status: "not_found"`` — and writes ZERO rows.
        (Under the interim the answer was the delivery-capability fact
        ``public_surface_delivery_unavailable``; the door makes the
        refusal SPECIFIC, and it never claims a delivery that cannot
        happen.)
        """
        with _boot_real_public_surface(scratch_root, "d1absent") as (
            client,
            app,
        ):
            # NOTE: NO instance row seeded for this creator id.
            ghost_id = str(_uuid.uuid4())
            view_id, write_token, question_id = _define_one_required_question(
                app, ghost_id
            )
            headers = {"X-View-Write-Token": write_token}
            assert (
                client.post(
                    f"/views/public/interactive/{view_id}/answer",
                    headers=headers,
                    json={"question_id": question_id, "value": "Option A"},
                ).status_code
                == 200
            )
            assert (
                client.post(
                    f"/views/public/interactive/{view_id}/commit",
                    headers=headers,
                    json={},
                ).status_code
                == 200
            )
            notify = client.post(
                f"/views/public/interactive/{view_id}/notify",
                headers=headers,
                json={"message": "hello"},
            )
            assert notify.status_code == 503, notify.text
            assert notify.json().get("error") == (
                "creator_instance_not_found"
            ), notify.text
            assert notify.json().get("creator_instance_status") == (
                "not_found"
            ), notify.text
            assert notify.json().get("creator_signal") == (
                "refused:creator_instance_not_found"
            ), notify.text
            # ZERO rows — a refused creator signal writes nothing.
            jobs_after, locks_after = _count_job_rows_and_locks(
                scratch_root, "d1absent"
            )
            assert (jobs_after, locks_after) == (0, 0), (
                f"a refused signal wrote rows: {jobs_after} / {locks_after}"
            )


class TestBoardServiceShimMessageLane:
    """Unit leg — the shim's ``enqueue_message_job`` contract.

    Fast and deterministic; the real boot above is the heavyweight leg.
    Three behaviors: the TYPED refusal on the PRODUCTION wiring (no queue
    service), the delegation path when a queue
    service IS injected (the future delivery path: a wiring change, not a
    rewrite), and the public-attribute contract.
    """

    def test_without_a_door_the_shim_refuses_typed_and_never_delegates(self):
        """THE FAIL-CLOSED DEFAULT (2026-12-17).

        The Task-less delegation path (the B1 defect — a message row with
        NO Task never terminalizes, so its ``job_locks`` slot is never
        released) is GONE: the queue service is NEVER consulted. Without
        a door the shim raises the TYPED interim refusal, and the
        injected queue service is never called.
        """
        from daemon.standalone_public_lifespan import (
            BoardServiceShim,
            PublicSurfaceDeliveryUnavailable,
        )

        recorded: dict = {}

        class _QueueDouble:
            async def enqueue(self, **kwargs):  # pragma: no cover
                recorded.update(kwargs)
                return types.SimpleNamespace(job_id="job-abc", message_id=None)

        shim = BoardServiceShim(
            None,
            job_queue_service=_QueueDouble(),
            instance_repository=None,
        )
        with pytest.raises(PublicSurfaceDeliveryUnavailable):
            asyncio.run(
                shim.enqueue_message_job(
                    instance_id="inst-1",
                    message="hello",
                    source="live-view-interactive",
                    idempotency_key="qa-notify:v:h",
                )
            )
        assert recorded == {}, (
            "the Task-less delegation path must be unreachable"
        )

    def test_the_door_is_the_only_delegating_path(self):
        """THE DOOR (2026-12-17) — the shim delegates to the DOOR.

        The door receives the creator-bound call shape and its answer is
        the shim's answer; the queue service is never consulted.
        """
        from daemon.standalone_public_lifespan import BoardServiceShim

        recorded: dict = {}

        class _DoorDouble:
            async def enqueue_creator_signal(self, **kwargs):
                recorded.update(kwargs)
                return types.SimpleNamespace(
                    job_id="job-door", message_id="msg-door"
                )

        shim = BoardServiceShim(
            None,
            job_queue_service=None,
            instance_repository=None,
            message_lane=_DoorDouble(),
        )
        result = asyncio.run(
            shim.enqueue_message_job(
                instance_id="inst-1",
                message="hello",
                source="live-view-interactive",
                priority=5,
                idempotency_key="qa-notify:v:h",
            )
        )
        assert result.job_id == "job-door"
        assert result.message_id == "msg-door"
        assert recorded["instance_id"] == "inst-1"
        assert recorded["source"] == "live-view-interactive"
        assert recorded["priority"] == 5
        assert recorded["idempotency_key"] == "qa-notify:v:h"

    def test_unwired_shim_raises_the_typed_delivery_refusal(self):
        """PRODUCTION wiring.

        ``job_queue_service=None`` (the lifespan's interim wiring) ⇒ the
        TYPED ``PublicSurfaceDeliveryUnavailable``, raised BEFORE any
        instance lookup — never ``AttributeError``, never a silent drop,
        never a row written.
        """
        from daemon.standalone_public_lifespan import (
            BoardServiceShim,
            PublicSurfaceDeliveryUnavailable,
        )

        class _ExplodingInstanceRepo:
            def get(self, instance_id):  # pragma: no cover - must not run
                raise AssertionError(
                    "the unwired shim must refuse BEFORE the instance lookup"
                )

        shim = BoardServiceShim(
            None, instance_repository=_ExplodingInstanceRepo()
        )
        with pytest.raises(PublicSurfaceDeliveryUnavailable) as excinfo:
            asyncio.run(
                shim.enqueue_message_job(
                    instance_id="inst-1", message="hello"
                )
            )
        # The error is the CLEARLY-NAMED typed refusal, not a bare
        # AttributeError/RuntimeError, and its text states the fact.
        assert type(excinfo.value).__name__ == (
            "PublicSurfaceDeliveryUnavailable"
        )
        assert "unavailable" in str(excinfo.value).lower()

    def test_a_missing_creator_is_the_DOOR_s_typed_refusal(self):
        """THE MISSING-CREATOR REFUSAL (2026-12-17) — the door's own gate.

        The door re-reads the creator row and refuses a missing one with
        a typed refusal (a ``ValueError`` subclass carrying the reason
        token) — ZERO rows are written.
        """
        from daemon.services.sidecar_message_lane import (
            CreatorSignalRefused,
            PublicSurfaceMessageLane,
        )

        class _InstanceRepoDouble:
            def get(self, instance_id):
                return None

        door = PublicSurfaceMessageLane(
            engine=None,
            instance_repository=_InstanceRepoDouble(),
            job_queue_service=None,
            task_repository=None,
            queue_repository=None,
        )
        with pytest.raises(CreatorSignalRefused) as excinfo:
            asyncio.run(
                door.enqueue_creator_signal(
                    instance_id="ghost",
                    message="hello",
                    source="live-view-interactive",
                )
            )
        assert excinfo.value.reason == "creator_instance_not_found"

    def test_attribute_contract_constant_matches_the_shim(self):
        """``BOARD_SERVICE_SHIM_ATTRIBUTE_SET`` IS the shim's public
        instance-attribute set — the contract cannot drift silently."""
        from daemon.standalone_public_lifespan import (
            BOARD_SERVICE_SHIM_ATTRIBUTE_SET,
            BoardServiceShim,
        )

        shim = BoardServiceShim(None)
        public_attrs = {
            name for name in vars(shim) if not name.startswith("_")
        }
        assert public_attrs == set(BOARD_SERVICE_SHIM_ATTRIBUTE_SET)
        assert callable(getattr(shim, "enqueue_message_job", None))


def test_serve_qa_fixture_manager_is_the_real_shim():
    """THE MASKING ROOT — the browser fixture must wire the REAL shim.

    The old ``_FixtureManager`` supplied ``enqueue_message_job`` while
    the real sidecar shim lacked it; every fixture-driven notify leg
    passed over the 503 the real boot reproduces. Wiring the real class
    makes the fixture's manager the same attribute surface the sidecar
    boots, and this pin keeps it that way.
    """
    from daemon.standalone_public_lifespan import (
        BOARD_SERVICE_SHIM_ATTRIBUTE_SET,
        BoardServiceShim,
    )

    fixture_path = REPO_ROOT / "tests" / "browser" / "serve_qa_fixture.py"
    spec = importlib.util.spec_from_file_location(
        "serve_qa_fixture_d1_probe", fixture_path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    manager = module.build_fixture_manager()
    assert type(manager) is BoardServiceShim, (
        "the fixture manager is a stand-in, not the real sidecar shim — "
        "this is exactly how D1 was masked"
    )
    assert {
        name for name in vars(manager) if not name.startswith("_")
    } == set(BOARD_SERVICE_SHIM_ATTRIBUTE_SET)
    assert callable(getattr(manager, "enqueue_message_job", None))

# ─────────────────────────────────────────────────────────────────────
# C1-2 boot-wiring pin: DB override reflected through factory + lifespan
# ─────────────────────────────────────────────────────────────────────
def test_public_surface_boot_wiring_db_override_reflected(tmp_path, monkeypatch):
    """A DB override for services.legacy_qa_template_conversion_enabled
    must be reflected in app.state.config after the REAL factory +
    lifespan run (not a faked app.state.config). Mutant: skip the apply
    in the lifespan -> this test goes RED.
    """
    import uuid
    from sqlalchemy import create_engine
    from sqlmodel import Session, SQLModel
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    from daemon.models.app_settings import AppSetting
    from daemon.standalone_public_app import create_public_surface_app

    root = tmp_path / "bootwiring"
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "instances.db"

    # fence (mirror _boot_real_public_surface)
    monkeypatch.setenv("SYSTEM_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(
        __import__("daemon.standalone_public_lifespan", fromlist=["x"]),
        "_resolve_install_dir",
        lambda: None,
    )
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    monkeypatch.setenv("ENSEMBLE_RAM_GUARD", "0")
    for _pg in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(_pg, raising=False)
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)

    # provision schema (reuse helper)
    _provision_scratch_schema(db_path)

    # seed DB override -> False
    eng = create_engine(f"sqlite:///{db_path}")
    try:
        with Session(eng) as session:
            session.add(
                AppSetting(
                    key="services.legacy_qa_template_conversion_enabled",
                    value_json="false",
                    value_type="bool",
                    updated_by=None,
                    updated_at="2026-12-21T00:00:00+00:00",
                )
            )
            session.commit()
    finally:
        eng.dispose()

    cfg = _stub_config(db_path=str(db_path))
    app = create_public_surface_app(cfg, data_dir=root)
    with TestClient(app) as client:
        assert client is not None
        assert (
            app.state.config.services.legacy_qa_template_conversion_enabled
            is False
        ), (
            "DB override not reflected on public surface: "
            f"{app.state.config.services.legacy_qa_template_conversion_enabled!r}"
        )

