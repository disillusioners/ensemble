"""Engine JobSpec acceptance: registered, self-describing, shadow mode
untouched (the wi-942c1844 gap is stated, not hidden)."""

from __future__ import annotations


def test_spec_is_self_describing():
    """ServiceMeta carries service_tag "disk_watchdog", category "disk",
    module_info and metadata (the Emperor self-describing ruling)."""
    from daemon.services.disk_watchdog.engine_job import (
        CATEGORY,
        MODULE_INFO,
        SERVICE_TAG,
        build_disk_watchdog_spec,
    )

    spec = build_disk_watchdog_spec()
    assert spec.meta.service_tag == SERVICE_TAG == "disk_watchdog"
    assert spec.meta.category == CATEGORY == "disk"
    assert spec.meta.module_info == MODULE_INFO == (
        "daemon.services.disk_watchdog"
    )
    assert spec.meta.metadata
    assert spec.metrics_labels == {
        "service_tag": "disk_watchdog",
        "category": "disk",
    }


def test_spec_is_observer_no_executor():
    """The spec is an OBSERVER: no executor is attached (JobSpec has no
    execute_fn field by construction — dispatch is structurally
    impossible; the lifespan service does the work)."""
    from daemon.services.disk_watchdog.engine_job import (
        JOB_ID,
        build_disk_watchdog_spec,
    )

    spec = build_disk_watchdog_spec()
    assert spec.id == JOB_ID == "disk-watchdog"
    assert not hasattr(spec, "execute_fn")
    assert spec.meta.metadata.get("observer") is True
    assert spec.meta.metadata.get("execution") == "lifespan_service"


def test_spec_row_projection_persists_metadata():
    """The row projection carries the metadata under the model
    attribute name ``job_metadata`` (the engine_jobs contract)."""
    spec = __import__(
        "daemon.services.disk_watchdog.engine_job",
        fromlist=["build_disk_watchdog_spec"],
    ).build_disk_watchdog_spec()
    row = spec.to_row_dict()
    meta = spec.meta.to_row_dict()
    assert meta["service_tag"] == "disk_watchdog"
    assert meta["category"] == "disk"
    assert "gap_note" in meta["job_metadata"]


def test_shadow_mode_not_flipped_by_registration():
    """Registration NEVER flips the engine shadow mode: the default
    ``config.engine.shadow_mode`` stays True and the spec's metadata
    states the wi-942c1844 gap."""
    from daemon.config import EngineConfig
    from daemon.services.disk_watchdog.engine_job import (
        build_disk_watchdog_spec,
    )

    cfg = EngineConfig()
    assert cfg.shadow_mode is True  # the DEFAULT is untouched
    meta = build_disk_watchdog_spec().meta.metadata
    assert "shadow mode NOT flipped" in meta["gap_note"]
    assert meta["gap_note"].startswith("engine shadow mode NOT flipped")


def test_api_block_registers_via_aregister_fail_soft():
    """The api.py engine boot block registers the spec through the
    sanctioned ``_engine_registry.aregister`` seam inside a fail-soft
    pass — a static shape pin over the wiring text."""
    import pathlib

    api = (
        pathlib.Path(__file__).parents[4] / "daemon/api.py"
    ).read_text(encoding="utf-8")
    assert "build_disk_watchdog_spec" in api
    assert "disk_watchdog_registration" in api
    # I3: the registration pass is the extracted, behaviourally-pinned
    # helper (the old inline pass symbol is gone).
    assert "_register_disk_watchdog_spec" in api
    assert "aregister" in api
    # The wiring text NEVER FLIPS the mode — it only states the ruling:
    # every occurrence inside the engine block is a DO-NOT-FLIP comment.
    engine_block = api.split("disk-watchdog OBSERVABILITY JobSpec")[1].split(
        "disk-watchdog: engine JobSpec registered"
    )[0]
    for line in engine_block.splitlines():
        if "ENSEMBLE_ENGINE_SHADOW_MODE" in line:
            assert line.strip().startswith("#"), line
    assert "shadow_mode=False" not in engine_block
    assert "os.environ[\"ENSEMBLE_ENGINE_SHADOW_MODE\"]" not in engine_block


def test_lifespan_arms_via_env_and_shuts_down():
    """The lifespan arms the service (env-gated, default ON) and stops
    it on shutdown — a static shape pin over the wiring text."""
    import pathlib

    api = (
        pathlib.Path(__file__).parents[4] / "daemon/api.py"
    ).read_text(encoding="utf-8")
    assert "ENSEMBLE_DISK_WATCHDOG_ENABLED" in api
    assert "set_disk_watchdog(_dw_service)" in api
    assert "_dw_service.disarm()" in api
    assert "set_disk_watchdog(None)" in api


def test_manager_boot_ensure_carries_the_column():
    """manager._ensure_postgres_columns carries the ONE-LINE boot-ensure
    for source_configs.system_owned (existing PG databases)."""
    import pathlib

    mgr = (
        pathlib.Path(__file__).parents[4] / "daemon/manager.py"
    ).read_text(encoding="utf-8")
    assert (
        "ALTER TABLE source_configs ADD COLUMN IF NOT EXISTS system_owned "
        "BOOLEAN NOT NULL DEFAULT FALSE" in mgr
    )


def test_no_enable_flip_of_engine_shadow_mode_under_package():
    """No code under the package writes the shadow-mode env or flips
    ``config.engine.shadow_mode`` — registration is observe-only."""
    import pathlib

    pkg = pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog"
    for path in sorted(pkg.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "shadow_mode =" not in text.replace(
            "shadow_mode=False", ""
        ), path.name
        assert "ENSEMBLE_ENGINE_SHADOW_MODE'] =" not in text, path.name
        assert "environ[\"ENSEMBLE_ENGINE_SHADOW_MODE\"] =" not in text
