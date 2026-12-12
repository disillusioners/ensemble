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

    RE-DERIVATION (2026-12-12, commission prod-fence-libpq-fix — review
    finding F2): the fence now reads EVERY connection-parser view of the
    DSN the pools read (``resolved_postgres_db_names``), not the single
    ``resolved_postgres_db_name`` — two parsers read one string and
    DISAGREE, and a single-name predicate cannot see the form libpq
    resolves to prod behind a ``dbname`` query parameter (or the form
    asyncpg resolves to prod behind the URI path). ONLY the guard's
    predicate literal is re-stamped (the old literal named a function the
    guard no longer consults); the HELPER pins below are UNCHANGED — the
    legacy accessor still routes through the one provenance-aware
    resolver, still normalizes with ``.strip().lower()``, and still does
    not read the ambient env on its own. NEW by-construction pins (the
    same commission): the names function's source carries the builder
    call ``_build_pg_connection_string(config)`` and does NOT read the
    ambient full-DSN variable itself — the fence reads THE STRING THE
    POOLS READ and never re-implements the builder's gate.
    """
    import inspect

    from daemon.ensemble_config import (
        assert_prod_dsn_sanctioned as _guard,
    )
    from daemon.ensemble_config import (
        resolved_postgres_db_name as _helper,
    )
    from daemon.ensemble_config import (
        _libpq_resolved_db_name as _libpq_view,
    )
    from daemon.ensemble_config import (
        resolve_postgres_settings as _resolver,
    )
    from daemon.ensemble_config import (
        resolved_postgres_db_names as _names,
    )
    from daemon.repositories import factory as _factory
    from daemon import persistence as _persistence

    helper_src = inspect.getsource(_helper)
    # RE-STAMPED 2026-12-12 (revision bounce, prod-fence-libpq-fix): the
    # legacy accessor no longer routes through the resolver ITSELF — it
    # reads the MULTI-VIEW seam (``resolved_postgres_db_names``) and
    # PROPAGATES that seam's verdict (an unresolvable DSN is no longer
    # papered over with the resolver's db name). The resolver is reached
    # THROUGH the builder, which the by-construction pin below proves, so
    # the lockstep this pin asserted is preserved — one hop deeper.
    assert "resolved_postgres_db_names(config)" in helper_src
    # The normalization this pin asserted (``.strip().lower()``) now lives
    # in the VIEW functions (the accessor returns an already-normalized
    # name) — pinned THERE instead, so the mutant direction (a view that
    # stops normalizing) still REDs.
    assert ".strip().lower()" in inspect.getsource(_libpq_view)
    # The obsolete env-wins expression must not creep back into the
    # fence's view (counter-mutant: helper reads the ambient env again).
    assert 'os.environ.get("POSTGRES_DB"' not in helper_src

    guard_src = inspect.getsource(_guard)
    # RE-STAMPED 2026-12-12 (prod-fence-libpq-fix): the predicate is now
    # "ANY view == ensemble_prod" over the multi-view seam.
    assert 'if "ensemble_prod" in db_names:' in guard_src
    assert "tier=resolved-dsn-targets-prod" in guard_src
    assert "DB RESOLUTION REFUSED (rogue-containment)" in guard_src
    assert "self_env_source=" in guard_src
    # Independent-gating (B2 §4.6): the prod-name decision path NEVER
    # READS the fence var (the docstring naming it is the contract
    # statement; a code read-shape here would be the bypass). Behavioral
    # face: P7 in test_prod_dsn_fence.py.
    assert 'os.environ.get("ENSEMBLE_DB_AMBIENT_ALLOW"' not in guard_src

    # BY-CONSTRUCTION pins (2026-12-12, prod-fence-libpq-fix): the
    # multi-view seam reads THE STRING THE POOLS READ (the builder call,
    # not a re-implementation of the builder's gate) and never reads the
    # ambient full-DSN variable itself.
    names_src = inspect.getsource(_names)
    assert "_build_pg_connection_string(config)" in names_src
    assert 'os.environ.get("POSTGRES_URL"' not in names_src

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
    bash AND `env -u`; never trust a glob idiom as a fence).

    ``PGDATABASE`` is scrubbed too (commission prod-fence-libpq-fix): it is
    libpq's connect-time default database, so a leg that leaves it set
    would resolve a no-database DSN to whatever it names. The leg that
    NEEDS it sets it explicitly."""
    for name in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER",
                 "POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_URL",
                 "PGDATABASE", "DATABASE_URL", "ENSEMBLE_DB_AMBIENT_ALLOW"):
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


def test_b2_revert_teeth_no_unquote_leg_goes_red(monkeypatch, caplog):
    """B2 — REVERT-TEETH, PROVEN (in-memory, committed).

    RE-DERIVATION (2026-12-12, commission prod-fence-libpq-fix — review
    finding F2): the guard no longer reads ``resolved_postgres_db_name``
    — it reads the MULTI-VIEW seam ``resolved_postgres_db_names`` (two
    parsers read one string and disagree, so one name cannot see every
    form the pools resolve to prod). The mutant is therefore installed
    WHERE THE GUARD ACTUALLY READS: over
    ``daemon.ensemble_config.resolved_postgres_db_names``.

    Its MEANING is UNCHANGED — teeth against the NO-UNQUOTE revert: the
    faithful pre-fix body MINUS the ``unquote`` (both views blind to
    ``%XX`` encoding), transplanted to the multi-view seam. It reads ONLY
    the URL path, RAW: for ``postgresql://u:p@h:5432/ensemble%5Fprod`` it
    yields ``ensemble%5fprod``, which is NOT the prod name, so the fence
    ALLOWS the encoded prod DSN — the bypass the g8final fix closed.

    The leg reverts the fix IN MEMORY, runs the EXACT B1 assertion body
    — ``pytest.raises(SystemExit)`` around the fence — and asserts it
    FAILS RED with pytest's ``DID NOT RAISE SystemExit``. Same scenario,
    opposite outcomes, differing ONLY by the unquote: that IS the teeth.
    The leg then RESTORES the real seam and re-runs the same body ⇒ GREEN
    (the restore proof is part of the leg, not a claim).
    """
    import daemon.ensemble_config as ec

    real_views = ec.resolved_postgres_db_names

    no_unquote_src = '''
def _no_unquote_views(config):
    """REVERTED multi-view seam — the pre-fix body MINUS the unquote:
    the RAW URL path only, so BOTH views are blind to %XX encoding."""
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
                return (name.strip().lower(),)
        except Exception:  # noqa: BLE001
            pass
    return (resolve_postgres_settings(config).db.strip().lower(),)
'''
    namespace = dict(ec.__dict__)
    exec(compile(no_unquote_src, "<pfl-no-unquote-revert>", "exec"), namespace)
    monkeypatch.setattr(
        ec, "resolved_postgres_db_names",
        namespace["_no_unquote_views"],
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

    # RESTORE ⇒ GREEN: the same body passes again with the real seam.
    monkeypatch.setattr(ec, "resolved_postgres_db_names", real_views)
    with pytest.raises(SystemExit) as exc:
        assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78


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


# ---------------------------------------------------------------------------
# commission prod-fence-libpq-fix (review finding F2) — the MULTI-VIEW fence.
#
# THE STANDARD (front door, verbatim): "A fence is only honest if it reads
# the same source the connection reads. The fence must REFUSE every DSN
# form that libpq resolves to the database ensemble_prod — the path form,
# the query-parameter form, the percent-encoded form (regression: keep
# closed), and any key=value conninfo form the boot path can actually
# receive. Prove it by refusal, not by string comparison."
#
# MEASURED at the base (synthetic DSNs only — no connection is ever
# attempted; the parsers are asked what they WOULD resolve):
#
#   form                                   | libpq view    | asyncpg view | base fence view
#   ---------------------------------------+---------------+--------------+-----------------
#   …/ensemble_prod                        | ensemble_prod | ensemble_prod| ensemble_prod (refused)
#   …/ensemble_dev?dbname=ensemble_prod    | ensemble_prod | ensemble_dev | ensemble_dev  BYPASS
#   …/ensemble_dev?dbname=dev&dbname=prod  | ensemble_prod | ensemble_dev | ensemble_dev  BYPASS
#   …/ensemble_dev?dbname=ensemble%5Fprod  | ensemble_prod | ensemble_dev | ensemble_dev  BYPASS
#   …/ensemble_dev?%64bname=ensemble_prod  | ensemble_prod | ensemble_dev | ensemble_dev  BYPASS
#   host=h dbname=ensemble_prod user=u     | ensemble_prod | REJECTS      | 'host=h …'    BYPASS
#   …/ensemble_prod?dbname=ensemble_dev    | ensemble_dev  | ensemble_prod| ensemble_prod (refused only
#                                          |               |              | by accident of the path)
#   …/ensemble%5Fprod                      | ensemble_prod | ensemble_prod| ensemble_prod (v0.32.65)
#
# TWO PARSERS READ ONE STRING AND DISAGREE — libpq honours a ``dbname``
# QUERY PARAMETER over the URI path, asyncpg honours the URI PATH over
# the query parameter. A single-name predicate cannot see both; the fence
# now reads EVERY view, THROUGH its own parser.
# ---------------------------------------------------------------------------

_QUERY_FORM_URL = "postgresql://u:p@h:5432/ensemble_dev?dbname=ensemble_prod"
_CONNINFO_FORM_URL = "host=h dbname=ensemble_prod user=u"
_DUPLICATED_QUERY_URL = (
    "postgresql://u:p@h:5432/ensemble_dev"
    "?dbname=ensemble_dev&dbname=ensemble_prod"
)
_ASYNCPG_VIEW_URL = "postgresql://u:p@h:5432/ensemble_prod?dbname=ensemble_dev"
_NO_DATABASE_URL = "postgresql://u:p@h:5432"
_SERVICE_URL = "postgresql://u:p@h:5432/?service=foo"
_LIBPQ_REJECTED_URL = "postgresql://u:p@h:5432/ensemble_prod?%zz"
_COMPOSED_QUERY_DB = "ensemble_dev?dbname=ensemble_prod"
_COMPOSED_ENCODED_DB = "ensemble%5Fprod"


def _assert_fence_refuses_prod(cfg, caplog):
    """THE refusal body — used by the end-to-end legs AND the revert-mutant
    legs (the SAME body ⇒ a mutant that neuters the refusal REDs it)."""
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78
    assert "DB RESOLUTION REFUSED (rogue-containment)" in caplog.text
    assert "tier=resolved-dsn-targets-prod" in caplog.text
    assert "db=ensemble_prod" in caplog.text
    assert "self_env=sandbox" in caplog.text
    assert "resolution=derived" in caplog.text  # source="auto" ⇒ derived label


def _assert_fence_fails_closed(cfg, caplog, reason):
    """THE fail-closed body — an UNRESOLVABLE DSN refuses with the reason
    CLASS (never the DSN)."""
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78
    assert "DB RESOLUTION REFUSED (rogue-containment)" in caplog.text
    assert "tier=resolved-dsn-unresolvable" in caplog.text
    assert f"reason={reason}" in caplog.text
    # F7 discipline: the marker names the REASON CLASS only — no part of
    # the DSN (it can carry a password) is echoed.
    for line in caplog.text.splitlines():
        if "DB RESOLUTION REFUSED" in line:
            assert "postgresql://" not in line
            assert "dbname=" not in line
            assert "host=" not in line


def _url_scenario(url):
    """A scenario: the full-DSN variable carries ``url``, nothing else is
    explicit (the builder's own gate ⇒ the pools read the URL verbatim)."""

    def _setup(monkeypatch):
        _scrub_postgres_ambient(monkeypatch)
        monkeypatch.setenv("POSTGRES_URL", url)
        _patch_b2_identity(monkeypatch, "sandbox", "auto")
        import daemon.ensemble_config as ec

        return ec.EnsembleConfig(database="postgres")

    return _setup


def _composed_scenario(db, pgdatabase=None):
    """A scenario: NO full-DSN variable; the ambient db composes the DSN
    the pools read."""

    def _setup(monkeypatch):
        _scrub_postgres_ambient(monkeypatch)
        monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
        monkeypatch.setenv("POSTGRES_DB", db)
        if pgdatabase is not None:
            monkeypatch.setenv("PGDATABASE", pgdatabase)
        _patch_b2_identity(monkeypatch, "sandbox", "auto")
        import daemon.ensemble_config as ec

        return ec.EnsembleConfig(database="postgres")

    return _setup


def _assert_fence_refuses_at_all(cfg, caplog):
    """THE refusal body for the FAIL-CLOSED legs — the fence must REFUSE
    (exit 78); which marker it carries (prod vs unresolvable) is the
    subject of the leg, not of the mutant-teeth body."""
    with caplog.at_level("ERROR", logger="daemon.ensemble_config"):
        with pytest.raises(SystemExit) as exc:
            assert_prod_dsn_sanctioned(cfg)
    assert exc.value.code == 78
    assert "DB RESOLUTION REFUSED (rogue-containment)" in caplog.text


def _assert_body_goes_red_under(
    monkeypatch, caplog, mutant, setup, label, body=None
):
    """Install ``mutant`` over the seam the guard ACTUALLY READS, run the
    SAME refusal body, and prove it went RED with ``DID NOT RAISE`` — then
    RESTORE the real seam and re-run the body ⇒ GREEN.

    The restore proof is part of the leg: a mutant-teeth leg that only
    shows RED is half a claim."""
    import daemon.ensemble_config as ec

    if body is None:
        body = _assert_fence_refuses_prod
    real_views = ec.resolved_postgres_db_names
    monkeypatch.setattr(ec, "resolved_postgres_db_names", mutant)
    cfg = setup(monkeypatch)

    failures = []
    try:
        body(cfg, caplog)
    except BaseException as exc:  # noqa: BLE001 — the leg's RED, captured
        failures.append(exc)
    assert failures, (
        f"REVERT-TEETH BROKEN ({label}): under this mutant the fence still "
        f"refused, so the leg would NOT have gone RED — the teeth would be "
        f"vacuous (a string-comparison claim, not a refusal assertion)."
    )
    assert isinstance(failures[0], pytest.fail.Exception), (
        f"unexpected failure class under the revert ({label}): "
        f"{failures[0]!r}"
    )
    assert "DID NOT RAISE" in str(failures[0]) and "SystemExit" in str(
        failures[0]
    ), (
        f"the leg under the revert ({label}) must fail because the fence DID "
        f"NOT RAISE (it ALLOWED the prod DSN — the bypass), not for any "
        f"other reason"
    )

    # RESTORE ⇒ GREEN.
    monkeypatch.setattr(ec, "resolved_postgres_db_names", real_views)
    body(cfg, caplog)


def test_c1_query_parameter_form_prod_dsn_refused(monkeypatch, caplog):
    """C1 — THE QUERY-PARAMETER BYPASS, closed END TO END.

    ``…/ensemble_dev?dbname=ensemble_prod``: libpq resolves the
    ``dbname`` QUERY PARAMETER over the URI path, so the psycopg saver
    pool (which opens FIRST and runs ``saver.setup()``) targets
    ``ensemble_prod`` while the base fence read the PATH (``ensemble_dev``)
    and ALLOWED the boot. The fence must REFUSE (exit 78 + the prod
    markers) — proved by refusal, not by string comparison."""
    _assert_fence_refuses_prod(
        _url_scenario(_QUERY_FORM_URL)(monkeypatch), caplog
    )


def test_c2_conninfo_form_prod_dsn_refused(monkeypatch, caplog):
    """C2 — THE key=value CONNINFO BYPASS, closed END TO END.

    ``host=h dbname=ensemble_prod user=u``: libpq resolves the conninfo
    form to ``ensemble_prod`` (the base fence read the string as a path
    and ALLOWED the boot). asyncpg REJECTS this DSN — a real outcome, not
    a fence failure — so the LIBPQ view is the one that refuses."""
    _assert_fence_refuses_prod(
        _url_scenario(_CONNINFO_FORM_URL)(monkeypatch), caplog
    )


def test_c3_duplicated_query_parameter_last_wins_refused(monkeypatch, caplog):
    """C3 — THE DUPLICATED-QUERY FORM (last one wins), closed END TO END.

    ``…/ensemble_dev?dbname=ensemble_dev&dbname=ensemble_prod``: libpq
    takes the LAST ``dbname`` ⇒ ``ensemble_prod``. The base fence read the
    path ⇒ ALLOWED. The fence must REFUSE."""
    _assert_fence_refuses_prod(
        _url_scenario(_DUPLICATED_QUERY_URL)(monkeypatch), caplog
    )


def test_c4_asyncpg_view_form_prod_dsn_refused(monkeypatch, caplog):
    """C4 — THE ASYNCPG-VIEW FORM, closed END TO END (a libpq-ONLY fix
    would REGRESS this form).

    ``…/ensemble_prod?dbname=ensemble_dev``: asyncpg resolves the URI
    PATH over the query parameter ⇒ the asyncpg adapter pool targets
    ``ensemble_prod`` while libpq targets ``ensemble_dev``. The base
    fence refused this form only BY ACCIDENT (it read the path). The
    fence must refuse it because the ASYNCPG VIEW says prod — which is
    why the fence reads BOTH views."""
    _assert_fence_refuses_prod(
        _url_scenario(_ASYNCPG_VIEW_URL)(monkeypatch), caplog
    )


def test_c5_composed_channel_query_db_refused(monkeypatch, caplog):
    """C5 — THE COMPOSED CHANNEL (no full-DSN variable), closed END TO END.

    An ambient ``POSTGRES_DB`` of ``ensemble_dev?dbname=ensemble_prod``
    composes the DSN the pools read
    (``postgresql://…@host:5432/ensemble_dev?dbname=ensemble_prod``);
    libpq resolves it to ``ensemble_prod``. The base fence compared the
    resolver's RAW db string (``ensemble_dev?dbname=ensemble_prod``) and
    ALLOWED the boot. The fence must REFUSE."""
    _assert_fence_refuses_prod(
        _composed_scenario(_COMPOSED_QUERY_DB)(monkeypatch), caplog
    )


def test_c6_composed_channel_percent_encoded_db_refused(monkeypatch, caplog):
    """C6 — THE COMPOSED CHANNEL, PERCENT-ENCODED (regression: keep closed).

    An ambient ``POSTGRES_DB`` of ``ensemble%5Fprod`` composes a DSN the
    pools read; libpq percent-decodes it ⇒ ``ensemble_prod``. The base
    fence compared the RAW resolver string (``ensemble%5fprod``) and
    ALLOWED the boot. The fence must REFUSE."""
    _assert_fence_refuses_prod(
        _composed_scenario(_COMPOSED_ENCODED_DB)(monkeypatch), caplog
    )


def test_c7_no_database_dsn_fails_closed(monkeypatch, caplog):
    """C7 — FAIL CLOSED: a DSN that NAMES NO DATABASE.

    ``postgresql://u:p@h:5432`` carries no database: libpq then targets a
    CONNECT-TIME DEFAULT (``PGDATABASE`` env, else the user name). The
    fence cannot say which database the boot would target ⇒ it must NOT
    fall through to an ALLOW. It refuses with exit 78 and the
    UNRESOLVABLE marker naming the reason class."""
    _assert_fence_fails_closed(
        _url_scenario(_NO_DATABASE_URL)(monkeypatch), caplog, "no-database"
    )


def test_c8_no_database_dsn_with_ambient_pgdatabase_fails_closed(
    monkeypatch, caplog
):
    """C8 — FAIL CLOSED even when the connect-time default says PROD.

    Same DSN, but the ambient ``PGDATABASE`` names the prod database —
    libpq WOULD target it. The fence does not read the connect-time
    default (the DSN does not say which database); it fails CLOSED.
    (The base fence fell back to the resolver's db name and ALLOWED.)"""
    setup = _url_scenario(_NO_DATABASE_URL)

    def _setup(monkeypatch):
        cfg = setup(monkeypatch)
        monkeypatch.setenv("PGDATABASE", "ensemble_prod")
        return cfg

    _assert_fence_fails_closed(
        _setup(monkeypatch), caplog, "no-database"
    )


def test_c9_service_indirection_fails_closed(monkeypatch, caplog):
    """C9 — FAIL CLOSED: ``service=`` indirection with no database.

    ``postgresql://u:p@h:5432/?service=foo`` names no database — the
    database may come from a pg_service file the fence cannot read ⇒
    fail closed (reason class ``no-database``), never an ALLOW."""
    _assert_fence_fails_closed(
        _url_scenario(_SERVICE_URL)(monkeypatch), caplog, "no-database"
    )


def test_c10_libpq_rejected_dsn_fails_closed(monkeypatch, caplog):
    """C10 — FAIL CLOSED: a DSN libpq REJECTS.

    ``postgresql://u:p@h:5432/ensemble_prod?%zz`` is rejected by libpq's
    own parser (no connection is attempted). The fence cannot read a
    database name from it ⇒ it must NOT fall through to an ALLOW: exit 78
    + the UNRESOLVABLE marker naming the reason class."""
    _assert_fence_fails_closed(
        _url_scenario(_LIBPQ_REJECTED_URL)(monkeypatch), caplog,
        "libpq-rejected",
    )


def test_c11_positive_control_dev_url_allowed(monkeypatch):
    """C11 — POSITIVE CONTROL: a dev DSN is ALLOWED (no false refusal).

    The multi-view fence must not refuse a sanctioned dev boot: a dev URL
    resolves to ``ensemble_dev`` in every view ⇒ no refusal."""
    import daemon.ensemble_config as ec

    cfg = _url_scenario("postgresql://u:p@h:5432/ensemble_dev")(monkeypatch)
    assert_prod_dsn_sanctioned(cfg)  # must not raise
    assert ec.resolved_postgres_db_names(cfg) == ("ensemble_dev",)


def test_c12_positive_control_dev_composed_dsn_allowed(monkeypatch):
    """C12 — POSITIVE CONTROL: a dev COMPOSED DSN is ALLOWED.

    The composed channel (no full-DSN variable, ambient dev db) resolves
    to ``ensemble_dev`` in every view ⇒ no refusal."""
    import daemon.ensemble_config as ec

    cfg = _composed_scenario("ensemble_dev")(monkeypatch)
    assert_prod_dsn_sanctioned(cfg)  # must not raise
    assert ec.resolved_postgres_db_names(cfg) == ("ensemble_dev",)


def test_c13_live_identity_prod_dsn_sanctioned(monkeypatch, caplog):
    """C13 — POSITIVE CONTROL: the live carve-out still works.

    A prod DSN with the ``live`` boot identity is SANCTIONED (no raise,
    one INFO line naming the resolution source) — the multi-view fence
    must not turn the live boot into a false refusal (BF-2)."""
    import daemon.ensemble_config as ec

    _scrub_postgres_ambient(monkeypatch)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@h:5432/ensemble_prod")
    _patch_b2_identity(monkeypatch, "live", "auto")
    cfg = ec.EnsembleConfig(database="postgres")
    with caplog.at_level("INFO", logger="daemon.ensemble_config"):
        assert_prod_dsn_sanctioned(cfg)  # must not raise
    assert "DB RESOLUTION SANCTIONED (rogue-containment)" in caplog.text
    assert "resolution=derived" in caplog.text


def test_c14_parser_oracle_views_equal_the_parsers(monkeypatch):
    """C14 — PARSER-ORACLE: the fence's views ARE the parsers' answers.

    For a corpus of DSN forms the fence's view set must equal what
    ``psycopg.conninfo.conninfo_to_dict`` (libpq) and asyncpg's own DSN
    parser resolve — read through the parsers, never re-parsed in Python.
    A fence that re-implements a parser is exactly the defect class this
    commission closes, so the oracle is asserted in BOTH directions."""
    import daemon.ensemble_config as ec
    from asyncpg.connect_utils import _parse_connect_dsn_and_args
    from psycopg.conninfo import conninfo_to_dict

    corpus = [
        "postgresql://u:p@h:5432/ensemble_prod",
        "postgresql://u:p@h:5432/ensemble_dev",
        _QUERY_FORM_URL,
        _DUPLICATED_QUERY_URL,
        "postgresql://u:p@h:5432/ensemble_dev?dbname=ensemble%5Fprod",
        "postgresql://u:p@h:5432/ensemble_dev?%64bname=ensemble_prod",
        _CONNINFO_FORM_URL,
        "postgresql://u:p@h:5432/ensemble%5Fprod",
        _ASYNCPG_VIEW_URL,
        "postgresql://u:p@h:5432/ensemble_dev?dbname=",
        "postgresql://u:p@h:5432/ensemble_prod?service=foo",
    ]
    for dsn in corpus:
        _scrub_postgres_ambient(monkeypatch)
        monkeypatch.setenv("POSTGRES_URL", dsn)
        cfg = ec.EnsembleConfig(database="postgres")

        # The ORACLE — each parser's own answer for this DSN.
        try:
            info = conninfo_to_dict(dsn)
        except Exception:  # noqa: BLE001 — libpq REJECTS the DSN
            libpq = None
        else:
            raw = info.get("dbname")
            libpq = raw.strip().lower() if raw and raw.strip() else None
        try:
            _addrs, params = _parse_connect_dsn_and_args(
                dsn=dsn, host=None, port=None, user=None, password=None,
                passfile=None, database=None, ssl=None, service=None,
                servicefile=None, direct_tls=None, server_settings=None,
                target_session_attrs=None, krbsrvname=None, gsslib=None,
            )
        except Exception:  # noqa: BLE001 — asyncpg REJECTS the DSN
            ap = None
        else:
            raw = params.database
            ap = raw.strip().lower() if raw and raw.strip() else None

        try:
            views = ec.resolved_postgres_db_names(cfg)
        except ec.DbResolutionUnresolvable as exc:
            assert libpq is None, (
                f"{dsn}: the fence failed closed ({exc.reason}) but libpq DID "
                f"resolve a database name ({libpq!r})"
            )
            assert exc.reason in ("libpq-rejected", "no-database")
            continue

        assert views[0] == libpq, (
            f"{dsn}: the fence's libpq view {views[0]!r} != the parser's "
            f"{libpq!r}"
        )
        if ap is not None:
            assert ap in views, (
                f"{dsn}: the asyncpg view {ap!r} is missing from {views!r}"
            )
        else:
            assert len(views) == 1, (
                f"{dsn}: asyncpg rejects the DSN, so only the libpq view is "
                f"readable — got {views!r}"
            )


def test_c15_revert_teeth_base_body_removes_the_bypass_refusals(
    monkeypatch, caplog
):
    """C15 — REVERT-MUTANT (a): the BASE resolver body.

    The base body (URL path + ``unquote`` + SILENT fallback to the
    resolver's db) is transplanted to the multi-view seam and installed
    where the guard ACTUALLY READS. Under it the fence ALLOWS every
    bypass form ⇒ each corresponding end-to-end leg goes RED with
    ``DID NOT RAISE``:
      * the QUERY-PARAMETER form (the path says dev, the query says prod);
      * the CONNINFO form (the string is not a path at all);
      * the COMPOSED channel (the resolver's raw db string is not the
        database libpq resolves).
    Each scenario is restored ⇒ GREEN."""
    import daemon.ensemble_config as ec

    def _base_body_views(config):
        """The BASE (pre-fix) resolver, transplanted to the multi-view
        seam: the URL path (+unquote) or a SILENT fallback to the
        resolver's db — one name, one parser, no query/conninfo view."""
        import os
        from urllib.parse import unquote, urlparse

        direct = os.environ.get("POSTGRES_URL")
        explicit = ec.explicit_postgres_fields(config)
        if direct and not explicit:
            try:
                parsed = urlparse(direct)
                name = (parsed.path or "").lstrip("/").split("?")[0]
                name = name.split("/")[0]
                name = unquote(name)
                if name.strip():
                    return (name.strip().lower(),)
            except Exception:  # noqa: BLE001
                pass
        return (ec.resolve_postgres_settings(config).db.strip().lower(),)

    for label, setup in (
        ("query-parameter form", _url_scenario(_QUERY_FORM_URL)),
        ("conninfo form", _url_scenario(_CONNINFO_FORM_URL)),
        ("composed channel", _composed_scenario(_COMPOSED_QUERY_DB)),
    ):
        _assert_body_goes_red_under(
            monkeypatch, caplog, _base_body_views, setup, label
        )


def test_c16_revert_teeth_libpq_only_removes_the_asyncpg_view_refusal(
    monkeypatch, caplog
):
    """C16 — REVERT-MUTANT (b): a LIBPQ-ONLY fix.

    A fence that reads only the libpq view refuses the query-parameter
    form but ALLOWS ``…/ensemble_prod?dbname=ensemble_dev`` — the form
    asyncpg resolves to prod. The mutant is transplanted to the multi-view
    seam (it returns the libpq view alone) and installed where the guard
    ACTUALLY READS ⇒ the C4 leg goes RED with ``DID NOT RAISE``, then
    restores ⇒ GREEN."""
    import daemon.ensemble_config as ec

    def _libpq_only_views(config):
        module = ec._pg_connection_string_module()
        dsn = module._build_pg_connection_string(config)
        return (ec._libpq_resolved_db_name(dsn),)

    _assert_body_goes_red_under(
        monkeypatch, caplog, _libpq_only_views,
        _url_scenario(_ASYNCPG_VIEW_URL), "libpq-only view",
    )


def _no_database_with_pgdatabase():
    """Scenario: the full-DSN variable names no database AND the ambient
    connect-time default names the prod database."""

    def _setup(monkeypatch):
        _scrub_postgres_ambient(monkeypatch)
        monkeypatch.setenv("POSTGRES_URL", _NO_DATABASE_URL)
        monkeypatch.setenv("PGDATABASE", "ensemble_prod")
        _patch_b2_identity(monkeypatch, "sandbox", "auto")
        import daemon.ensemble_config as ec

        return ec.EnsembleConfig(database="postgres")

    return _setup


def test_c17_revert_teeth_silent_fallback_removes_the_fail_closed_refusal(
    monkeypatch, caplog
):
    """C17 — REVERT-MUTANT (c): a SILENT FALLBACK on an unresolvable DSN.

    A fence that falls back to the resolver's db name when the DSN cannot
    be resolved ALLOWS a DSN that names no database — and with the ambient
    ``PGDATABASE`` naming the prod database it ALLOWS THE BOOT. The
    mutant is transplanted to the multi-view seam and installed where the
    guard ACTUALLY READS ⇒ the fail-closed legs go RED with
    ``DID NOT RAISE``, then restore ⇒ GREEN."""
    import daemon.ensemble_config as ec

    real_views = ec.resolved_postgres_db_names

    def _silent_fallback_views(config):
        try:
            return real_views(config)
        except ec.DbResolutionUnresolvable:
            # The defect: an unresolvable DSN silently becomes the
            # resolver's db name instead of failing closed.
            return (ec.resolve_postgres_settings(config).db.strip().lower(),)

    for label, setup in (
        ("no-database DSN", _url_scenario(_NO_DATABASE_URL)),
        (
            "no-database DSN with ambient PGDATABASE=ensemble_prod",
            _no_database_with_pgdatabase(),
        ),
    ):
        _assert_body_goes_red_under(
            monkeypatch, caplog, _silent_fallback_views, setup, label,
            body=_assert_fence_refuses_at_all,
        )


# ---------------------------------------------------------------------------
# revision bounce (2026-12-12, commission prod-fence-libpq-fix) — the legacy
# accessor must not silently fall back, and asyncpg's PRIVATE surface must
# be pinned at release time.
# ---------------------------------------------------------------------------


def test_c18_legacy_accessor_propagates_unresolvable(monkeypatch, caplog):
    """C18 — the legacy accessor PROPAGATES the unresolvable verdict.

    ``resolved_postgres_db_name`` was the fence's own view for two
    releases; it silently fell back to the resolver's db name when the
    DSN could not be resolved ("the pre-fix behaviour"). That fallback is
    a trap for the next caller and contradicts the standard ("a DSN the
    fence cannot resolve must never fall through to an ALLOW silently").

    The accessor now propagates ``DbResolutionUnresolvable`` exactly like
    ``resolved_postgres_db_names`` — and the GUARD still exits 78 on the
    very same input (the guard is the fail-closed owner; the accessor is
    a plain view).

    RE-DERIVATION NOTE (2026-12-12): no existing leg relied on the
    removed fallback — every caller of the accessor (this file, plus
    tests/unit/test_prod_dsn_fence.py and
    tests/unit/test_postgres_config_precedence.py, both outside this
    module's file set) exercises a RESOLVABLE DSN, so no legacy leg had
    to be re-derived; this leg pins the NEW polarity instead."""
    import daemon.ensemble_config as ec

    cfg = _url_scenario(_NO_DATABASE_URL)(monkeypatch)

    # The accessor refuses to invent a name.
    with pytest.raises(ec.DbResolutionUnresolvable) as exc:
        ec.resolved_postgres_db_name(cfg)
    assert exc.value.reason == "no-database"

    # The GUARD on the SAME input still fails closed (exit 78).
    _assert_fence_fails_closed(cfg, caplog, "no-database")


def test_c19_asyncpg_parser_surface_pin(monkeypatch):
    """C19 — SURFACE PIN: asyncpg's DSN parser exists and accepts every
    keyword the fence passes.

    The asyncpg view depends on a PRIVATE asyncpg API. An asyncpg upgrade
    that renames or re-signs it would otherwise surprise the operator at
    BOOT (the fence fails closed ⇒ exit 78 on a live install). This pin
    surfaces the drift in the UNIT SUITE at release time instead.

    The pin reads the parser's SIGNATURE and checks the fence's OWN
    keyword set (``_ASYNCPG_DSN_PARSER_KWARGS`` — the one named source of
    truth the fence builds its call from) against it. The parser's
    parameter list is NOT hard-coded: a parser that GAINS a parameter is
    fine; only a fence keyword the parser no longer accepts REDs."""
    import inspect

    import daemon.ensemble_config as ec
    from asyncpg.connect_utils import _parse_connect_dsn_and_args

    assert callable(_parse_connect_dsn_and_args), (
        "asyncpg.connect_utils._parse_connect_dsn_and_args is gone or is "
        "not callable — the asyncpg view of the prod-DSN fence would be "
        "unreadable and the fence would fail closed at BOOT"
    )
    accepted = inspect.signature(_parse_connect_dsn_and_args).parameters
    fence_kwargs = ec._ASYNCPG_DSN_PARSER_KWARGS
    assert fence_kwargs, "the fence must name the keywords it sends"
    for name in fence_kwargs:
        assert name in accepted, (
            f"the fence passes {name!r} to asyncpg's DSN parser, but the "
            f"parser no longer accepts it (accepted: "
            f"{sorted(accepted)}) — asyncpg's private surface drifted"
        )
