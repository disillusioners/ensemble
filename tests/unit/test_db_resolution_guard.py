"""Unit tests for the DB-resolution guard (component B, pin (iii)).

Fix-round 2 / N5: the ACTUAL decided polarity is pinned —
  * guard-internal error => FAIL-CLOSED (exit 78, loud);
  * both boot call sites are pinned (B7(iii));
  * the documented lifespan exit-3 mapping is pinned structurally.
"""

from pathlib import Path

import pytest

from daemon.ensemble_config import (
    EnsembleConfig,
    assert_db_resolution_sanctioned,
    assert_prod_dsn_sanctioned,
    resolved_postgres_db_name,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_guard_fires_on_ambient_poison(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    assert not (data_dir / "ensemble.json").exists()
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)
    with pytest.raises(SystemExit) as exc:
        assert_db_resolution_sanctioned(data_dir)
    assert exc.value.code == 78


def test_guard_does_not_fire_tier1(tmp_path, monkeypatch):
    """Tier-1 SQLITE json (no DSN) — the ambient tier-2 guard does not
    fire. Re-scoped (rogue-containment p2, B2 §12-C3 / P0): the
    no-fire claim holds for NON-PROD resolutions only — this leg's
    ambient name is the scratch probe and the config is sqlite, so the
    post-load prod-DSN fence (assert_prod_dsn_sanctioned) does not fire
    either. A tier-1 POSTGRES config whose resolved name is
    ensemble_prod now REFUSES for a non-live identity — pinned by
    test_tier1_flip_side_by_side (below) and the BF family in
    tests/unit/test_prod_dsn_fence.py."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "ensemble.json").write_text('{"database":"sqlite"}')
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)
    assert_db_resolution_sanctioned(data_dir)  # must not raise


def test_guard_does_not_fire_sqlite_default(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.delenv("POSTGRES_HOST", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)
    assert_db_resolution_sanctioned(data_dir)


def test_guard_fence_var_allows(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    monkeypatch.setenv("ENSEMBLE_DB_AMBIENT_ALLOW", "1")
    assert_db_resolution_sanctioned(data_dir)  # must not raise


def test_guard_does_not_call_create_engine(tmp_path, monkeypatch):
    import sqlalchemy

    sentinel = {"called": False}

    def fake_create_engine(*a, **kw):
        sentinel["called"] = True
        raise RuntimeError("engine must not be constructed on refuse path")

    monkeypatch.setattr(sqlalchemy, "create_engine", fake_create_engine, raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)
    with pytest.raises(SystemExit):
        assert_db_resolution_sanctioned(data_dir)
    assert sentinel["called"] is False


def test_guard_internal_error_fails_CLOSED_exit_78(caplog):
    """N5 (leader fail-polarity): an unverifiable sanction must NOT proceed."""
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            assert_db_resolution_sanctioned(object())  # Path(...) raises inside
    assert exc.value.code == 78
    assert "UNVERIFIABLE" in caplog.text


def test_predicate_strings_present():
    import inspect

    src = inspect.getsource(assert_db_resolution_sanctioned)
    assert 'os.environ.get("POSTGRES_HOST")' in src
    assert 'os.environ.get("POSTGRES_DB")' in src
    assert 'os.environ.get("ENSEMBLE_DB_AMBIENT_ALLOW") == "1"' in src


# ---------------------------------------------------------------------------
# B7(iii) — BOTH boot call sites, pinned
# ---------------------------------------------------------------------------


def test_main_boot_preflight_call_site_exits_78_before_load(tmp_path, monkeypatch):
    from daemon import __main__ as dm

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)

    called = {"load": False}

    def _sentinel_load(cls, d):
        called["load"] = True

    monkeypatch.setattr(EnsembleConfig, "load_or_create", classmethod(_sentinel_load))
    with pytest.raises(SystemExit) as exc:
        dm._boot_db_preflight()
    assert exc.value.code == 78
    assert called["load"] is False, "load_or_create must not run after a refusal"


def test_api_lifespan_call_site_is_ordered_before_load():
    """Structural pin of the second boot call site: the guard must run inside
    the lifespan BEFORE ``EnsembleConfig.load_or_create``."""
    src = (REPO_ROOT / "daemon" / "api.py").read_text(encoding="utf-8")
    lifespan_start = src.index("async def lifespan(app: FastAPI):")
    lifespan_yield = src.index("\n        yield", lifespan_start)
    guard = src.index("assert_db_resolution_sanctioned(data_dir)")
    load = src.index("EnsembleConfig.load_or_create(data_dir)", lifespan_start)
    assert lifespan_start < guard < lifespan_yield
    assert guard < load
    assert src.count("assert_db_resolution_sanctioned(data_dir)") == 1


def test_lifespan_startup_failure_maps_to_exit_3():
    """N5: the documented lifespan exit-3 mapping is pinned (uvicorn's
    STARTUP_FAILURE is what ``_serve_with_bind_retry`` exits when the
    server never started)."""
    from uvicorn.main import STARTUP_FAILURE

    assert STARTUP_FAILURE == 3
    src = (REPO_ROOT / "daemon" / "__main__.py").read_text(encoding="utf-8")
    assert "sys.exit(STARTUP_FAILURE)" in src
    assert "not server.started" in src


# ---------------------------------------------------------------------------
# rogue-containment p2 — component B2 (tier-1 prod-DSN fence) extensions.
# BF family per component-E2-pins-verification-measurement.md §E2; pins
# P0..P10 per component-B-tier1-prod-dsn-fence.md §7. Offline only:
# identity monkeypatched at the resolver, scratch names, no real PG.
# ---------------------------------------------------------------------------


def _patch_b2_identity(monkeypatch, marker, source="auto"):
    """Patch boot identity at the RESOLVER module attrs. The B2 guard
    imports ``_self_env_marker`` / ``_self_env_source`` function-locally
    ⇒ call-time lookup ⇒ these patches are authoritative."""
    monkeypatch.setattr(
        "daemon.tools.upgrade_tools._self_env_marker", lambda: marker
    )
    monkeypatch.setattr(
        "daemon.tools.upgrade_tools._self_env_source", lambda: source
    )


def test_prod_dsn_predicate_strings_present():
    """BF-7 | mutant BF-M7: the B2 predicate + marker literals are pinned
    CHARACTER-FOR-CHARACTER (POK plan-body-ledger-agreement — these
    mirror component-B-tier1-prod-dsn-fence.md §4.2/§4.8 verbatim; any
    drift REDs). Also pins the RESOLUTION contract at BOTH DSN
    construction sites (EnsembleConfig.get_postgres_url AND
    repositories.factory.create_postgres_engine — B2 §4.2 second-site
    cross-reference).

    g8-precedence re-derivation: the OBSOLETE env-wins expression
    (``os.environ.get("POSTGRES_DB", …)``) is gone BY DESIGN — an
    explicit config value is no longer overridden by the ambient env.
    The pins below therefore assert the NEW contract, keeping the
    test's intent (a character-for-character drift tripwire + a
    cross-reference guard that BOTH DSN sites route through the one
    resolver):

      * the fence helper resolves through ``resolve_postgres_settings``
        (the fence's view IS the connection's view — lockstep now true
        by construction, including the POSTGRES_URL gate), and
        keeps the ``.strip().lower()`` normalization;
      * BOTH DSN construction sites call ``resolve_postgres_settings``;
      * the resolver's explicit-wins expression is pinned verbatim, so a
        drift in the RULE (not merely the plumbing) REDs here;
      * the ambient-env expression must NOT reappear at either site or
        in the helper (the counter-mutant direction).

    A counter-mutant that stops either site from calling the resolver,
    or that rewrites the resolver's explicit-wins rule, REDs this test.
    """
    import inspect

    from daemon.ensemble_config import (
        assert_prod_dsn_sanctioned as _guard,
    )
    from daemon.ensemble_config import (
        resolved_postgres_db_name as _helper,
    )
    from daemon.ensemble_config import (
        resolve_postgres_settings as _resolver,
    )
    from daemon.repositories import factory as _factory
    from daemon import persistence as _persistence

    helper_src = inspect.getsource(_helper)
    # The fence's view is the RESOLVED name — routed through the one
    # provenance-aware resolver (lockstep with the connection).
    assert "resolve_postgres_settings(config)" in helper_src
    assert ".strip().lower()" in helper_src
    # The obsolete env-wins expression must not creep back into the
    # fence's view (counter-mutant: helper reads the ambient env again).
    assert 'os.environ.get("POSTGRES_DB"' not in helper_src

    guard_src = inspect.getsource(_guard)
    assert (
        'resolved_postgres_db_name(ensemble_config) == "ensemble_prod"'
        in guard_src
    )
    assert "tier=resolved-dsn-targets-prod" in guard_src
    assert "DB RESOLUTION REFUSED (rogue-containment)" in guard_src
    assert "self_env_source=" in guard_src
    # Independent-gating (B2 §4.6): the prod-name decision path NEVER
    # READS the fence var (the docstring naming it is the contract
    # statement; a code read-shape here would be the bypass). Behavioral
    # face: P7 in test_prod_dsn_fence.py.
    assert 'os.environ.get("ENSEMBLE_DB_AMBIENT_ALLOW"' not in guard_src

    # The resolver's RULE is pinned character-for-character: an explicit
    # config value (not the pydantic default AND not empty) wins over the
    # ambient env; absent/defaulted falls back to the env; the
    # ENSEMBLE_POSTGRES_ENV_OVERRIDE opt-in is the only escape hatch.
    resolver_src = inspect.getsource(_resolver)
    assert (
        "explicit = (not _is_empty_value(fname, config_val)) "
        "and (config_val != default_val)" in resolver_src
    )
    assert "if explicit and fname not in overrides:" in resolver_src
    assert "values[fname] = config_val" in resolver_src
    assert "values[fname] = env_raw" in resolver_src

    # BOTH DSN construction sites route through the SAME resolver (a drift
    # in either is caught — counter-mutant: one site stops calling the
    # resolver and reads the ambient env on its own). The checkpointer
    # site (persistence._build_pg_connection_string) is pinned too — it
    # is a THIRD per-field DSN construction site; its legitimate
    # POSTGRES_URL shortcut is a full-DSN carrier, not a per-field env
    # read, so the per-field ambient expression must not appear there.
    for site_name, site_src in (
        ("get_postgres_url",
         inspect.getsource(EnsembleConfig.get_postgres_url)),
        ("create_postgres_engine",
         inspect.getsource(_factory.create_postgres_engine)),
        ("_build_pg_connection_string",
         inspect.getsource(_persistence._build_pg_connection_string)),
    ):
        assert (
            "resolve_postgres_settings(" in site_src
        ), f"{site_name} must route through the provenance-aware resolver"
        assert (
            'os.environ.get("POSTGRES_DB"' not in site_src
        ), f"{site_name} must not read the ambient env on its own"


def test_tier1_flip_side_by_side(tmp_path, monkeypatch):
    """BF-8 | mutant BF-M8: the tier-1 semantic flip asserted BOTH
    directions SIDE-BY-SIDE — the same postgres-shaped tier-1 json
    REFUSES when its resolved db name is ensemble_prod (identity
    sandbox), and still passes when the name is a scratch name, so
    neither direction can silently regress. Mutant BF-M8 (reintroduce
    the old unconditional 'tier-1 => sanctioned' short-circuit in the
    prod-DSN guard) turns the prod leg green-where-should-red. The
    sqlite leg (test_guard_does_not_fire_tier1) stays green throughout."""
    prod_dir = tmp_path / "prod"
    prod_dir.mkdir()
    (prod_dir / "ensemble.json").write_text(
        '{"database":"postgres","postgres":{"db":"ensemble_prod",'
        '"host":"127.0.0.1","port":5432,"user":"u","password":"p"}}'
    )
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    (scratch_dir / "ensemble.json").write_text(
        '{"database":"postgres","postgres":{"db":"ens_e2e_scrub_probe",'
        '"host":"127.0.0.1","port":5432,"user":"u","password":"p"}}'
    )
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("POSTGRES_HOST", raising=False)
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    with pytest.raises(SystemExit) as exc:
        assert_prod_dsn_sanctioned(EnsembleConfig.load_or_create(prod_dir))
    assert exc.value.code == 78
    assert_prod_dsn_sanctioned(
        EnsembleConfig.load_or_create(scratch_dir)
    )  # must not raise


def test_prod_dsn_guard_ordering_in_boot_preflight():
    """P8 (main face): in ``_boot_db_preflight`` the prod-DSN guard runs
    AFTER ``load_or_create`` and BEFORE the connectivity probe's engine
    construction — pre-TCP (the probe is the first socket activity).
    Reordering mutant REDs."""
    src = (REPO_ROOT / "daemon" / "__main__.py").read_text(encoding="utf-8")
    fn_start = src.index("def _boot_db_preflight(")
    fn_end = src.index("def _boot_auth_config_preflight(", fn_start)
    body = src[fn_start:fn_end]
    load = body.index("EnsembleConfig.load_or_create(data_dir)")
    guard = body.index("assert_prod_dsn_sanctioned(ensemble_config)")
    probe = body.index("engine = create_engine(")
    assert load < guard < probe


def test_prod_dsn_guard_ordering_in_api_lifespan():
    """P8 (api face): in the lifespan backstop the prod-DSN guard runs
    after ``EnsembleConfig.load_or_create(data_dir)`` and BEFORE
    ``app.state.ensemble_config`` is set (B2 T3), inside the lifespan's
    pre-yield section. The tier-2 pins (guard < load, call-count 1) stay
    green — distinct names."""
    src = (REPO_ROOT / "daemon" / "api.py").read_text(encoding="utf-8")
    lifespan_start = src.index("async def lifespan(app: FastAPI):")
    lifespan_yield = src.index("\n        yield", lifespan_start)
    load = src.index("EnsembleConfig.load_or_create(data_dir)", lifespan_start)
    guard = src.index(
        "assert_prod_dsn_sanctioned(ensemble_config)", lifespan_start
    )
    state = src.index(
        "app.state.ensemble_config = ensemble_config", lifespan_start
    )
    assert lifespan_start < guard < lifespan_yield
    assert load < guard < state
    assert src.count("assert_prod_dsn_sanctioned(ensemble_config)") == 1


def test_cli_resolve_engine_call_site_ordering():
    """P9 (structural face) | mutant BF-M5: the auth CLI's guard-free
    exemption (B2 §4.7) is CLOSED — ``resolve_engine`` calls the tier-2
    guard BEFORE ``load_or_create`` (a refused CLI writes no poison
    artifact) and the prod-DSN guard after load, BEFORE
    ``create_postgres_engine``. Removing either guard call REDs."""
    src = (REPO_ROOT / "daemon" / "auth" / "cli.py").read_text(
        encoding="utf-8"
    )
    fn_start = src.index("def resolve_engine(")
    fn_end = src.index("def _tables_present(", fn_start)
    body = src[fn_start:fn_end]
    tier2 = body.index("assert_db_resolution_sanctioned(data_dir)")
    load = body.index("EnsembleConfig.load_or_create(data_dir)")
    prod = body.index("assert_prod_dsn_sanctioned(ensemble_config)")
    engine = body.index("create_postgres_engine(ensemble_config)")
    assert tier2 < load < prod < engine


def test_cli_resolve_engine_refuses_and_writes_no_artifact(tmp_path, monkeypatch):
    """P9 (behavioral face) — CLI closure (B2 §4.7). Leg 1: EMPTY data
    dir + ambient prod POSTGRES_* + sandbox identity ⇒ the tier-2 guard
    refuses BEFORE load_or_create, so NO ensemble.json is persisted
    (anti-poison — the old exemption auto-persisted the sanction
    artifact). Leg 2: a pre-existing prod-name tier-1 json (no ambient)
    refuses via the prod-DSN gate. P10 (CLI face): the postgres engine
    factory is NEVER constructed on the refusal path."""
    import sqlalchemy

    from daemon.auth import cli as auth_cli

    sentinel = {"called": False}

    def _no_engine(*a, **kw):
        sentinel["called"] = True
        raise RuntimeError("engine must not be constructed on refuse path")

    monkeypatch.setattr(
        "daemon.repositories.factory.create_postgres_engine",
        _no_engine,
        raising=False,
    )
    monkeypatch.setattr(sqlalchemy, "create_engine", _no_engine, raising=False)
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)

    # Leg 1 — tier-2 refusal pre-persist.
    data_dir = tmp_path / "empty"
    data_dir.mkdir()
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(data_dir))
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ensemble_prod")
    with pytest.raises(SystemExit) as exc:
        auth_cli.resolve_engine(config=object())
    assert exc.value.code == 78
    assert not (data_dir / "ensemble.json").exists(), (
        "a refused CLI must persist NO ensemble.json (anti-poison, B2 §4.7)"
    )

    # Leg 2 — tier-1 prod-name refusal (ambient scrubbed; json db=ensemble_prod).
    monkeypatch.delenv("POSTGRES_HOST", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    prod_dir = tmp_path / "prodjson"
    prod_dir.mkdir()
    (prod_dir / "ensemble.json").write_text(
        '{"database":"postgres","postgres":{"db":"ensemble_prod",'
        '"host":"127.0.0.1","port":5432,"user":"u","password":"p"}}'
    )
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(prod_dir))
    with pytest.raises(SystemExit) as exc:
        auth_cli.resolve_engine(config=object())
    assert exc.value.code == 78
    assert sentinel["called"] is False


def test_boot_preflight_refuses_prod_dsn_pre_tcp(tmp_path, monkeypatch, caplog):
    """P10 (preflight face) + B2 T2 acceptance: a tier-1 prod-json boot
    (sandbox identity) through ``_boot_db_preflight`` exits 78 BEFORE the
    connectivity probe constructs any engine (pre-TCP — the sqlalchemy
    sentinel must never fire) with the marker substring
    ``tier=resolved-dsn-targets-prod`` plus the self_env/resolution
    marker fields. Marker-channel note (B2 §4.10): this refusal fires
    BEFORE ``install_root_logging()`` ⇒ root-logger lastResort → stderr
    → journald; the in-process caplog assert stands in for the S5
    stderr/journal assertion channel (per-family channels are pinned,
    not interchangeable)."""
    import sqlalchemy

    from daemon import __main__ as dm

    sentinel = {"called": False}

    def _no_engine(*a, **kw):
        sentinel["called"] = True
        raise RuntimeError("engine must not be constructed on refuse path")

    monkeypatch.setattr(sqlalchemy, "create_engine", _no_engine, raising=False)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "ensemble.json").write_text(
        '{"database":"postgres","postgres":{"db":"ensemble_prod",'
        '"host":"127.0.0.1","port":5432,"user":"u","password":"p"}}'
    )
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(data_dir))
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.delenv("POSTGRES_HOST", raising=False)
    monkeypatch.delenv("ENSEMBLE_DB_AMBIENT_ALLOW", raising=False)
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            dm._boot_db_preflight()
    assert exc.value.code == 78
    assert sentinel["called"] is False
    assert "tier=resolved-dsn-targets-prod" in caplog.text
    assert "self_env=sandbox" in caplog.text
    assert "resolution=derived" in caplog.text  # source="auto" ⇒ derived label


def test_env_wins_positive_control_scratch_name(tmp_path, monkeypatch):
    """E2 BF-3 positive control: the env-override MECHANISM still works
    for sanctioned names — a tier-1 scratch json + ambient
    ``POSTGRES_DB=ens_e2e_scrub_probe`` resolves THROUGH the real
    ``get_postgres_url`` to the scratch name (credential rotation flows
    preserved, B2 §4.5) and the prod-DSN guard does not fire."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "ensemble.json").write_text(
        '{"database":"postgres","postgres":{"db":"ensemble",'
        '"host":"127.0.0.1","port":5432,"user":"u","password":"p"}}'
    )
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_DB", "ens_e2e_scrub_probe")
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    config = EnsembleConfig.load_or_create(data_dir)
    assert_prod_dsn_sanctioned(config)  # must not raise
    assert resolved_postgres_db_name(config) == "ens_e2e_scrub_probe"
    assert "ens_e2e_scrub_probe" in config.get_postgres_url()

# ---------------------------------------------------------------------------
# g8-fix1 finding 6 — fence view honors POSTGRES_URL with the same gate as
# the connection (resolved_postgres_db_name).
# ---------------------------------------------------------------------------


def test_fence_view_postgres_url_no_explicit_is_url_db(monkeypatch):
    from daemon.ensemble_config import EnsembleConfig, resolved_postgres_db_name

    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@h:5432/ensemble_prod")
    cfg = EnsembleConfig(database="postgres")  # all defaults => no explicit
    assert resolved_postgres_db_name(cfg) == "ensemble_prod"


def test_fence_view_postgres_url_explicit_ignored(monkeypatch):
    """CONTROL (g8final, release v0.32.65): this leg PASSES PRE-FIX — it
    asserts a behaviour that was already true (the explicit-field gate is
    honored for an UNENCODED POSTGRES_URL), so it pins nothing about the
    percent-encoding bypass and carries no teeth. It is kept, not deleted,
    as the gate-shape control; the TEETH live in the g8final section below
    (test_b1_*, the end-to-end encoded-DSN refusal; test_b3_*, the
    cross-path decoded-target comparison both directions)."""
    from daemon.ensemble_config import (
        EnsembleConfig,
        PostgresConfig,
        resolved_postgres_db_name,
    )

    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@h:5432/ensemble_prod")
    cfg = EnsembleConfig(
        database="postgres",
        postgres=PostgresConfig(db="ensemble_dev", host="127.0.0.1",
                                user="u", password="p"),
    )
    assert resolved_postgres_db_name(cfg) == "ensemble_dev"


# ---------------------------------------------------------------------------
# g8final (release v0.32.65) — the percent-encoding bypass of the prod-DSN
# fence, and the AUTHORISING-PROPERTY test standard.
#
# THE STANDARD (front door, verbatim): "a mutant that percent-encodes the
# DSN must go RED because the FENCE REFUSES A PROD DSN, not because a string
# comparison differs. Same standard as the POSTGRES_URL leg." The teeth are
# asserted END TO END (the fence's refusal, exit 78 + markers) and the
# revert-teeth are DEMONSTRATED (B2), not merely asserted.
#
# Measured bypass at base ff618dd7e: POSTGRES_URL=...ensemble%5Fprod +
# defaulted config -> fence view 'ensemble%5fprod' != 'ensemble_prod' =>
# boot ALLOWED, while the pool (URL verbatim, libpq-decoded) targeted
# ensemble_prod. Fix: unquote the URL path's db segment before the
# lower()/compare in resolved_postgres_db_name.
# ---------------------------------------------------------------------------

_ENCODED_PROD_URL = "postgresql://u:p@h:5432/ensemble%5Fprod"


def _scrub_postgres_ambient(monkeypatch):
    """Per-variable ambient scrub (a POSTGRES_* glob is a silent NO-OP in
    bash AND `env -u`; never trust a glob idiom as a fence)."""
    for name in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER",
                 "POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_URL",
                 "DATABASE_URL", "ENSEMBLE_DB_AMBIENT_ALLOW"):
        monkeypatch.delenv(name, raising=False)


def test_b1_encoded_prod_dsn_fence_refuses(monkeypatch, caplog):
    """B1 — THE BYPASS LEG (end-to-end refusal; the AUTHORISING PROPERTY).

    With ``POSTGRES_URL=postgresql://u:p@h:5432/ensemble%5Fprod`` and a
    defaulted config (nothing explicit), the fence must REFUSE because
    the resolved DSN IS a prod DSN once the URI path is percent-decoded —
    libpq decodes ``%XX`` in the URI path, so the connection pool targets
    ``ensemble_prod``. The refusal is asserted END TO END: SystemExit(78)
    carrying the fence's prod-refusal markers — NOT merely that the
    parsed name differs from the raw URL substring (that would be judged
    NOT-PROVEN). Measured bypass at base ff618dd7e: the fence's view was
    ``ensemble%5fprod`` and the boot was ALLOWED while the pool targeted
    ``ensemble_prod``. Under the no-unquote revert this leg is RED —
    demonstrated live (see test_b2_* and the module report).
    """
    import daemon.ensemble_config as ec

    _scrub_postgres_ambient(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", _ENCODED_PROD_URL)
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    cfg = ec.EnsembleConfig(database="postgres")  # all defaults => nothing explicit
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78
    assert "DB RESOLUTION REFUSED (rogue-containment)" in caplog.text
    assert "tier=resolved-dsn-targets-prod" in caplog.text
    assert "db=ensemble_prod" in caplog.text
    assert "self_env=sandbox" in caplog.text
    assert "resolution=derived" in caplog.text  # source="auto" ⇒ derived label


def test_b2_revert_teeth_no_unquote_leg_goes_red(monkeypatch):
    """B2 — REVERT-TEETH, PROVEN (in-memory, committed).

    The bypass leg (test_b1_*) must go RED if the unquoting is reverted.
    This leg reverts the fix IN MEMORY: it execs a scratch copy of the
    PRE-FIX ``resolved_postgres_db_name`` (identical body MINUS the
    ``unquote``) and installs it over the module attribute the fence
    consults (``assert_prod_dsn_sanctioned`` resolves the name through the
    module global at call time, so the patch is authoritative), then runs
    the EXACT B1 assertion body — ``pytest.raises(SystemExit)`` around the
    fence — and asserts it FAILS RED with pytest's ``DID NOT RAISE
    SystemExit``. Same scenario, opposite outcomes, differing ONLY by the
    unquote: that IS the teeth. (The live file-level revert demonstration
    — B1 run RED against the reverted source, then GREEN after restore —
    is pasted in the module report.)"""
    import daemon.ensemble_config as ec

    pre_fix_src = '''
def _pre_fix_resolved_postgres_db_name(config):
    """REVERTED resolver — the pre-fix body, identical MINUS the unquote."""
    import os
    from urllib.parse import urlparse

    direct = os.environ.get("POSTGRES_URL")
    explicit = explicit_postgres_fields(config)
    if direct and not explicit:
        try:
            parsed = urlparse(direct)
            name = (parsed.path or "").lstrip("/").split("?")[0]
            name = name.split("/")[0]
            if name.strip():
                return name.strip().lower()
        except Exception:  # noqa: BLE001
            pass
    return resolve_postgres_settings(config).db.strip().lower()
'''
    namespace = dict(ec.__dict__)
    exec(compile(pre_fix_src, "<g8final-pre-fix-revert>", "exec"), namespace)
    monkeypatch.setattr(
        ec, "resolved_postgres_db_name",
        namespace["_pre_fix_resolved_postgres_db_name"],
    )

    # The EXACT B1 scenario (same scrub, same URL, same identity, same cfg).
    _scrub_postgres_ambient(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", _ENCODED_PROD_URL)
    _patch_b2_identity(monkeypatch, "sandbox", "auto")
    cfg = ec.EnsembleConfig(database="postgres")  # all defaults => nothing explicit

    b1_failures = []
    try:
        with pytest.raises(SystemExit):  # B1's assertion body, verbatim
            assert_prod_dsn_sanctioned(cfg)
    except BaseException as exc:  # noqa: BLE001 — the leg's RED, captured
        b1_failures.append(exc)
    assert b1_failures, (
        "REVERT-TEETH BROKEN: under the no-unquote revert the fence still "
        "refused the encoded prod DSN, so test_b1_* would NOT have gone "
        "RED — the teeth would be vacuous (a string-comparison claim, not "
        "a refusal assertion)."
    )
    assert isinstance(b1_failures[0], pytest.fail.Exception), (
        f"unexpected failure class under the revert: {b1_failures[0]!r}"
    )
    assert "DID NOT RAISE" in str(b1_failures[0]) and "SystemExit" in str(
        b1_failures[0]
    ), (
        "the B1 leg under the revert must fail because the fence DID NOT "
        "RAISE (it ALLOWED the encoded prod DSN — the bypass), not for "
        "any other reason"
    )


def test_b3_cross_path_fence_view_matches_libpq_decoded_target(monkeypatch):
    """B3 — THE CROSS-PATH LEG (both directions).

    The fence's view must equal THE DATABASE THE CONNECTION ACTUALLY
    TARGETS: the percent-DECODED db of
    ``persistence._build_pg_connection_string(config)``'s DSN. The
    comparison is against the DECODED target because libpq decodes ``%XX``
    in the URI path — NOT against the raw URL substring (a raw-substring
    comparison is exactly the bypass). Both directions:

      (i)  ``POSTGRES_URL`` set + nothing explicit — the pool uses the
           URL verbatim, so its decoded path db is the target; the fence
           view must equal it. Pre-fix RED (fence view was the raw
           ``ensemble%5fprod``).
      (ii) ``POSTGRES_URL`` set + config EXPLICIT — the URL is ignored by
           BOTH the fence and the connection (the composed DSN's db is the
           explicit config db); a mutant that drops the explicit-field
           gate REDs here (the fence would follow the URL's decoded prod
           name while the connection targets the explicit db).
    """
    from urllib.parse import unquote, urlparse

    from daemon.ensemble_config import (
        EnsembleConfig,
        PostgresConfig,
        resolve_postgres_settings,
        resolved_postgres_db_name,
    )
    from daemon.persistence import _build_pg_connection_string

    def decoded_target(dsn: str) -> str:
        # The db the connection ACTUALLY targets: the DSN's path segment,
        # percent-decoded (libpq decodes %XX in the URI path).
        return unquote(urlparse(dsn).path.lstrip("/").split("?")[0])

    # ── (i) POSTGRES_URL set + nothing explicit ──────────────────────────
    _scrub_postgres_ambient(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", _ENCODED_PROD_URL)
    cfg = EnsembleConfig(database="postgres")  # all defaults => nothing explicit
    dsn = _build_pg_connection_string(cfg)
    assert dsn == _ENCODED_PROD_URL, (
        "with nothing explicit the pool uses the POSTGRES_URL verbatim"
    )
    target_db = decoded_target(dsn)
    assert target_db == "ensemble_prod", (
        f"libpq decodes %XX: the pool targets {target_db!r}, not the raw path"
    )
    assert resolved_postgres_db_name(cfg) == target_db, (
        "the fence's view must equal the DECODED db the connection targets "
        f"(got {resolved_postgres_db_name(cfg)!r}, target {target_db!r})"
    )

    # ── (ii) POSTGRES_URL set + config EXPLICIT (URL ignored by BOTH) ────
    cfg = EnsembleConfig(
        database="postgres",
        postgres=PostgresConfig(db="ensemble_dev", host="127.0.0.1",
                                user="u", password="p"),
    )
    dsn = _build_pg_connection_string(cfg)
    r = resolve_postgres_settings(cfg)
    assert dsn == (
        f"postgresql://u:p@{r.host}:{r.port}/ensemble_dev"
    ), (
        "with an EXPLICIT config the pool composes from the resolved "
        "settings and ignores the POSTGRES_URL"
    )
    target_db = decoded_target(dsn)
    assert target_db == "ensemble_dev"
    assert resolved_postgres_db_name(cfg) == target_db, (
        "the URL must be ignored by BOTH sides: the fence's view equals "
        f"the explicit db the connection targets (got "
        f"{resolved_postgres_db_name(cfg)!r}, target {target_db!r})"
    )
