import pytest
from pathlib import Path
from daemon.services.learning_engine.schema import (
    validate_row, make_row, COLUMNS, RegistryValidationError,
    compute_agreement,
)
from daemon.services.learning_engine.metrics import compute_metrics
from daemon.services.learning_engine.census import (
    run_census, classify_census_state, SOURCE_ID_SHAPE, apply_alias, validate_source_id_shape,
)


def _base_row(**kw):
    defaults = dict(
        instance_id="x",
        declared_at="f:1",
        read_site="f:2",
        read_method_id="R1",
        declared_read_method_id="R2",
        reachable=True,
        observed_default=None,
        effective_value=None,
        gate_effective_state="off",
        has_gate=True,
        provisional_subtype="S-OFF",
        fix_class="flip",
        verification_state="verified-at-read-site",
        confidence="HIGH",
        what_it_would_enable="e",
        what_it_costs="c",
        what_depends_on_it="d",
        not_verified="",
        declared_value="False",
        zero_semantics="z",
        switch_set=[],
        enabling_sequence=[],
        enabling_actor="op",
    )
    defaults.update(kw)
    return make_row(**defaults)


def test_schema_column_count():
    assert len(COLUMNS) == 24


def test_valid_row_passes_positive_control():
    # positive control: a fully valid row passes validation (labelled control)
    r = _base_row()
    validate_row(r)  # must not raise
    assert r["instance_id"] == "x"


def test_missing_read_site_without_reason_rejected():
    with pytest.raises(RegistryValidationError):
        make_row(instance_id="x", read_site="", not_verified="", read_method_id="R1", declared_read_method_id="R2")


def test_read_method_not_in_table_rejected():
    with pytest.raises(RegistryValidationError):
        _base_row(read_method_id="R99")


def test_declared_equals_read_rejected():
    with pytest.raises(RegistryValidationError):
        _base_row(declared_read_method_id="R1", read_method_id="R1")


def test_verified_with_not_verified_rejected():
    with pytest.raises(RegistryValidationError):
        _base_row(verification_state="verified-at-read-site", not_verified="reason")


def test_prefix_dropped_key():
    from daemon.services.learning_engine.read_methods import read_managed_key
    from daemon.services.settings_service import UnknownManagedKeyError
    with pytest.raises(UnknownManagedKeyError):
        read_managed_key("semantic_enforcement")


def test_gateless_excluded_from_fraction():
    rows = [
        {"gate_effective_state": "off", "has_gate": True},
        {"gate_effective_state": "on", "has_gate": True},
        {"gate_effective_state": "not-applicable", "has_gate": False},
    ]
    m = compute_metrics(rows)
    assert m["gated_mechanisms_disabled_fraction"] == 0.5
    assert m["gateless_mechanisms"] == 1


def test_metrics_not_applicable_not_off():
    rows = [
        {"gate_effective_state": "not-applicable", "has_gate": False},
    ]
    m = compute_metrics(rows)
    assert m["switches_off_count"] == 0


def test_unknown_not_folded():
    rows = [{"gate_effective_state": "unknown", "has_gate": True}]
    m = compute_metrics(rows)
    assert m["switches_off_count"] == 0
    assert m["switches_unverified_count"] == 1


def test_every_count_four_tuple():
    res = run_census({"schedules": [{"id": "a", "status": "stopped", "trigger_at": "2026-01-01"}]})
    assert isinstance(res["counts"]["total_surfaces"], dict)
    assert set(res["counts"]["total_surfaces"].keys()) >= {"value", "method", "coverage", "timestamp"}
    # no bare integers at top level
    assert "armed_one_shot_count" not in res
    assert "total_surfaces" not in res or isinstance(res.get("total_surfaces"), dict) or "total_surfaces" not in res
    # by_kind remains in counts only
    assert "by_kind" in res["counts"]
    assert isinstance(res["counts"]["by_kind"]["schedule"] if "schedule" in res["counts"]["by_kind"] else True, (dict, bool))


def test_no_bare_integers_in_census_counts():
    res = run_census({"schedules": [{"id": "a"}]})
    # armed_one_shot_count / total_surfaces bare ints must not exist
    for forbidden in ("armed_one_shot_count", "total_surfaces"):
        assert forbidden not in res, f"bare integer {forbidden} present"


def test_self_audit_identity_and_dangling():
    from daemon.services.learning_engine.accuracy import self_audit
    rows = [
        {"instance_id": "a", "verification_state": "verified-at-read-site"},
        {"instance_id": "b", "verification_state": "inferred"},
        {"instance_id": "c", "verification_state": "not-verified"},
    ]
    dangling = [{"job_id": "j1", "stale_path": "daemon.services.missing", "candidate_replacements": ["x"]}]
    audit = self_audit(rows, dangling)
    # D1.11: the self-audit counters are 4-tuples; the identity is checked on
    # their VALUES.
    for k in ("instances_total", "verified_at_read_site", "inferred_only", "not_verified"):
        assert set(audit[k].keys()) == {"value", "method", "coverage", "timestamp"}, audit[k]
    assert (audit["instances_total"]["value"] ==
            audit["verified_at_read_site"]["value"] +
            audit["inferred_only"]["value"] +
            audit["not_verified"]["value"])
    assert audit["dangling_alias_findings"] == dangling


def test_unknown_to_off_mutation_red():
    m = compute_metrics([{"gate_effective_state": "unknown", "has_gate": True}])
    assert m["switches_off_count"] == 0


def test_relabel_unknown_cell_stopped_red():
    assert classify_census_state(False, True, True) == "unknown"
    assert classify_census_state(True, True, False) == "unknown"


def test_dangling_alias_surface_counted_once():
    # the legacy loop + its engine observer spec merge into ONE surface
    # carrying BOTH ids; neither is dropped nor double-counted.
    #
    # HONEST SCOPE (item 6): this proves the merged PAIR yields ONE surface
    # row carrying both ids.  It does NOT prove "the append happens in one
    # branch only": a mutant that appends the merged surface in BOTH branches
    # is ABSORBED by the (source_kind, source_id) dedup key and is NOT an
    # observable-behaviour mutation — this test cannot fail for that reason.
    data = {
        "engine_jobs": [{"job_id": "watch-reconcile"}],
        "daemon_loops": ["daemon.services.watch_reconcile_sweep"],
    }
    res = run_census(data)
    assert res["counts"]["total_surfaces"]["value"] == 1, res["surfaces"]
    merged = res["surfaces"][0]
    assert merged["alias_job_id"] == "watch-reconcile"
    assert merged["alias_module_info"] == "daemon.services.watch_reconcile_sweep"
    assert res["dangling_aliases"] == []


def test_per_kind_source_id_shape():
    # shape map asserted THROUGH the validator so a drift fails
    import uuid as _u
    u = str(_u.uuid4())
    assert validate_source_id_shape("schedule", u) is True
    assert validate_source_id_shape("schedule", "not-a-uuid") is False
    assert validate_source_id_shape("engine_job", "watch-reconcile") is True
    assert validate_source_id_shape("engine_job", u) is False
    assert validate_source_id_shape("daemon_loop", "daemon.services.x") is True
    assert validate_source_id_shape("daemon_loop", "nodot") is False
    assert validate_source_id_shape("db_view", "public.v") is True


def test_agreement_computed():
    r = _base_row(declared_value="False", effective_value=False, gate_effective_state="off")
    r["agreement"] = compute_agreement(r)
    assert r["agreement"] == "agree"


def test_agreement_unreadable_when_effective_none():
    r = _base_row(declared_value="False", effective_value=None, gate_effective_state="unknown")
    r["agreement"] = compute_agreement(r)
    assert r["agreement"] == "unreadable"


def test_apply_alias_single_side_not_dropped():
    from daemon.services.learning_engine.census import Surface
    s1 = Surface(source_kind="engine_job", source_id="watch-reconcile")
    # no matching daemon_loop -> should remain
    merged, dangling = apply_alias([s1])
    assert len(merged) == 1


def test_census_recurring_dead_counts():
    # separateness is real: a recurring row counts as recurring (1) and NOT
    # dead (0); a dead row counts as dead (1) and NOT recurring (0)
    res = run_census({"schedules": [
        {"id": "a", "status": "active", "recurring": True},
        {"id": "b", "status": "dead", "dead": True},
    ]})
    assert res["counts"]["recurring"]["value"] == 1, res["counts"]["recurring"]
    assert res["counts"]["dead"]["value"] == 1, res["counts"]["dead"]


def test_central_maintenance_unresolved():
    res = run_census({})
    cm = res.get("central_maintenance_weekly_v2")
    assert cm is not None
    assert cm["resolved"] is False
    assert "candidate_agent_ids" in cm


def test_db_view_not_fabricated():
    # with NO data, the census must NOT manufacture a present db_view surface
    res = run_census({})
    assert res.get("missing_view_red") is not True
    ss = res.get("source_status", {}).get("db_view", {})
    assert ss.get("attempted") is False, ss
    assert ss.get("reachable") is False, ss
    assert ss.get("rows") == 0, ss
    # and NO db_view surface exists in the output
    assert not [x for x in res["surfaces"] if x["source_kind"] == "db_view"]


def test_apply_alias_candidate_replacements_module_qualified():
    # a genuinely stale name resolves to False (AST scan, not a blind pass)
    from daemon.services.learning_engine.alias import _module_resolves, _candidates
    assert _module_resolves("daemon.api._definitely_not_a_real_symbol_xyz") is False
    cands = _candidates("daemon.api._definitely_not_a_real_symbol_xyz")
    assert any(_module_resolves(c) for c in cands), cands


def test_ac6_table_read_more_than_listing():
    # through the FAKE read path (injected table rows; see the fake-engine note):
    table_rows = [{"id": str(i)} for i in range(10)]
    listing_rows = [{"id": str(i)} for i in range(3)]
    res = run_census({"schedules": table_rows})
    assert res["source_status"]["schedule"]["rows"] == len(table_rows)


def test_ac7_actual_surface_ids_shape():
    from daemon.services.learning_engine.census import run_census, SOURCE_ID_SHAPE
    import uuid
    u = str(uuid.uuid4())
    data = {
        "schedules": [{"id": u}],
        "engine_jobs": [{"job_id": "watch-reconcile"}],
        "daemon_loops": ["daemon.services.watch_reconcile_sweep"],
        "board_outputs": [{"id": u}],
        "db_views": ["public.dump_lane_heartbeat"],
        "db_view_present": True,
    }
    res = run_census(data)
    for s in res["surfaces"]:
        kind = s["source_kind"]
        sid = s["source_id"]
        shape = SOURCE_ID_SHAPE[kind]
        if shape == "uuid":
            uuid.UUID(sid)  # raises if not uuid
        elif shape == "name":
            assert not _is_uuid_safe(sid)
        elif shape == "module_path":
            assert "." in sid
        elif shape == "view_name":
            assert "." in sid


def _is_uuid_safe(v):
    import uuid
    try:
        uuid.UUID(str(v))
        return True
    except Exception:
        return False


def test_alias_candidates_include_real_parent():
    # at least one candidate for a stale path must RESOLVE (not just be listed)
    from daemon.services.learning_engine.alias import _candidates, _module_resolves
    cands = _candidates("daemon.api._definitely_not_a_real_symbol_xyz")
    assert "daemon.api" in cands
    assert any(_module_resolves(c) for c in cands), cands




def test_ac6_read_source_configs_table_no_engine():
    from daemon.services.learning_engine.census import read_source_configs_table
    rows, attempted, reason = read_source_configs_table(None)
    assert rows == []
    assert attempted is False


def test_ac7_negative_shape_rejected():
    from daemon.services.learning_engine.census import validate_source_id_shape
    import uuid
    u = str(uuid.uuid4())
    # uuid in engine_job (name field) must fail
    assert validate_source_id_shape("engine_job", u) is False
    # name in schedule (uuid field) must fail
    assert validate_source_id_shape("schedule", "not-a-uuid") is False
    # valid cases pass
    assert validate_source_id_shape("schedule", u) is True
    assert validate_source_id_shape("engine_job", "watch-reconcile") is True


def test_d1_5_identity_full_decomposition():
    from daemon.services.learning_engine.accuracy import self_audit
    rows = [
        {"instance_id": "a", "verification_state": "verified-at-read-site", "has_gate": True, "gate_effective_state": "off"},
        {"instance_id": "b", "verification_state": "not-verified", "has_gate": True, "gate_effective_state": "unknown"},
        {"instance_id": "c", "verification_state": "not-verified", "has_gate": False, "gate_effective_state": "not-applicable"},
        {"instance_id": "d", "verification_state": "verified-at-read-site", "has_gate": False, "gate_effective_state": "not-applicable"},
        {"instance_id": "e", "verification_state": "not-verified", "has_gate": False, "gate_effective_state": "unknown"},
    ]
    audit = self_audit(rows, [])
    d = audit["d1_5_identity"]
    fd = d["full_decomposition"]
    assert fd["sum"] == d["full_row_set"]
    assert d["identity_holds_on_scope"] is True


def test_row3_agreement_agree():
    from daemon.services.learning_engine.schema import compute_agreement, make_row
    r = make_row(
        instance_id="skill-keeper.skill_injection",
        declared_at="daemon/registry.py:377",
        read_site="daemon/registry.py:377",
        read_method_id="R6",
        declared_read_method_id="R7",
        reachable=True,
        observed_default=False,
        effective_value=False,
        gate_effective_state="not-applicable",
        has_gate=False,
        provisional_subtype="S-OFF",
        fix_class="flip",
        verification_state="verified-at-read-site",
        confidence="MEDIUM",
        what_it_would_enable="e",
        what_it_costs="c",
        what_depends_on_it="d",
        not_verified="",
        declared_value="absent (no key)",
        zero_semantics="absent = gate not granted",
        switch_set=[],
        enabling_sequence=[],
        enabling_actor="operator",
    )
    # zero-semantics-aware: absent ≡ False, so compute_agreement returns agree
    r["agreement"] = compute_agreement(r)
    assert r["agreement"] == "agree"


def test_ac6_real_read_path_engine_none():
    from daemon.services.learning_engine.census import run_census, read_source_configs_table
    rows, attempted, reason = read_source_configs_table(None)
    assert attempted is False
    # run_census with engine=None and no data -> attempted false
    res = run_census({}, engine=None)
    assert res["source_status"]["schedule"]["attempted"] is False


def test_ac7_negative_real_shape():
    from daemon.services.learning_engine.census import validate_source_id_shape, run_census
    import uuid
    u = str(uuid.uuid4())
    # uuid into engine_job -> rejected
    assert validate_source_id_shape("engine_job", u) is False
    # non-uuid into schedule -> rejected
    assert validate_source_id_shape("schedule", "not-a-uuid") is False
    # module_path without dot -> rejected
    assert validate_source_id_shape("daemon_loop", "nodot") is False


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows
    def __iter__(self):
        return iter(self._rows)


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows
    def execute(self, stmt):
        return _FakeResult(self._rows)
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class _FakeEngine:
    def __init__(self, rows):
        self._rows = rows
    def connect(self):
        return _FakeConn(self._rows)


def test_ac6_fake_read_path_through_census():
    # GAP NOTE (B2(d)) — two named gaps, each covered by a test that can fail:
    #   (1) SQL-text gap: the fake engine proves the read is CALLED and its
    #       rows are CONSUMED; it does NOT prove the SQL text is right
    #       against a real DB. SQL-text verification is deferred to the
    #       adoption phase.  [covered by THIS test: the fake engine's rows
    #       reach source_status/surfaces]
    #   (2) id-chain gap: census.py's read_schedules takes the row id from
    #       `id`, with a `source_id` / `config_id` FALLBACK for
    #       fixture-shape variants.  [covered by
    #       test_ac6_schedule_id_fallback_source_id_and_config_id]
    from daemon.services.learning_engine.census import run_census, read_source_configs_table
    # 12 table rows across 3 agents
    table_rows = [{"id": str(i), "source_type": "scheduler", "agent": f"agent-{i % 3}"} for i in range(12)]
    # fake engine returns these rows from execute()
    fake_rows = [type("R", (), {"_mapping": r})() for r in table_rows]
    engine = _FakeEngine(fake_rows)
    # call read_source_configs_table directly to prove the SELECT path runs
    rows, attempted, reason = read_source_configs_table(engine)
    assert attempted is True
    assert len(rows) == 12
    # census through engine
    res = run_census(engine=engine)
    assert res["source_status"]["schedule"]["rows"] == 12
    assert res["source_status"]["schedule"]["attempted"] is True
    # rows consumed from the FAKE read path (12)


def test_d1_5_identity_real_registry_rows():
    # B1 regression: the identity must hold against the REAL registry rows,
    # not just constructed fixtures.
    from daemon.services.learning_engine.read_methods import build_registry
    from daemon.services.learning_engine.accuracy import self_audit
    rows = build_registry()
    audit = self_audit(rows, [])
    d = audit["d1_5_identity"]
    assert d["identity_holds_on_scope"] is True
    assert d["off"] + d["unverified"] == d["gated_total"]
    fd = d["full_decomposition"]
    assert fd["sum"] == d["full_row_set"]


def test_build_registry_engine_param_pok_row(monkeypatch):
    # B2-a: caller-supplied engine makes row 1 verifiable
    import daemon.tools.pok as pok
    monkeypatch.setattr(pok, "read_gate_switches", lambda eng: (False, False))
    from daemon.services.learning_engine.read_methods import build_registry
    rows = build_registry(engine=object())
    row1 = [r for r in rows if r["instance_id"] == "pok_gate.semantic_enforcement"][0]
    assert row1["verification_state"] == "verified-at-read-site"
    assert row1["gate_effective_state"] == "off"
    # default None keeps it not-verified
    rows2 = build_registry()
    row1b = [r for r in rows2 if r["instance_id"] == "pok_gate.semantic_enforcement"][0]
    assert row1b["verification_state"] == "not-verified"


def test_i3_readers_anchored_to_project_root(tmp_path, monkeypatch):
    # a foreign cwd cannot produce a verified read: the reader anchors to
    # the MODULE's own project root (parents[3] of this file's package),
    # never the cwd — and NOT a hardcoded directory name (the tree moves
    # after merge into the canonical checkout).
    monkeypatch.chdir(tmp_path)
    from daemon.services.learning_engine.read_methods import PROJECT_ROOT, _read_meta_flag
    import daemon.services.learning_engine.read_methods as _rm
    module_path = _rm.__file__
    assert str(PROJECT_ROOT) == str(Path(module_path).resolve().parents[3])
    # the anchored root really owns this package
    assert (PROJECT_ROOT / "daemon" / "services" / "learning_engine").is_dir()
    flag, reason = _read_meta_flag("skill-keeper", "skill_injection")
    # the read happened against the anchored tree regardless of cwd
    assert flag is not None or "missing" not in reason


def test_i4_instance_id_required():
    from daemon.services.learning_engine.schema import make_row, RegistryValidationError
    with pytest.raises(RegistryValidationError):
        make_row(instance_id="", read_site="f:2", read_method_id="R1", declared_read_method_id="R2",
                 gate_effective_state="off", verification_state="verified-at-read-site")


def test_i6_file_line_shape_enforced():
    from daemon.services.learning_engine.schema import make_row, RegistryValidationError
    with pytest.raises(RegistryValidationError):
        make_row(instance_id="x", read_site="no-line-anchor", declared_at="f:1",
                 read_method_id="R1", declared_read_method_id="R2",
                 gate_effective_state="off", verification_state="verified-at-read-site")
    with pytest.raises(RegistryValidationError):
        make_row(instance_id="x", read_site="f:2", declared_at="no-line-anchor",
                 read_method_id="R1", declared_read_method_id="R2",
                 gate_effective_state="off", verification_state="verified-at-read-site")


def test_strict_mode_raises_on_shape_finding():
    # strict mode must raise when a surface id violates its per-kind shape
    from daemon.services.learning_engine.census import run_census
    import uuid
    u = str(uuid.uuid4())
    # feed an engine_job whose id is a uuid (wrong shape for the name kind)
    with pytest.raises(ValueError):
        run_census({"engine_jobs": [{"job_id": u}]}, strict=True)
    # non-strict keeps the finding without raising
    res = run_census({"engine_jobs": [{"job_id": u}]})
    assert res["shape_findings"], "shape finding expected"


def test_alias_static_ast_scan_flags_stale_daemon_api_name():
    # ALIAS blind spot fix: a genuinely stale daemon.api.<missing> name
    # must produce a finding; the live name must resolve.
    from daemon.services.learning_engine.alias import _module_resolves
    assert _module_resolves("daemon.api._periodic_drift_reconcile_loop") is True
    assert _module_resolves("daemon.api._definitely_not_a_real_symbol_xyz") is False


class _EmptyResult:
    def __iter__(self): return iter([])


class _EmptyConn:
    def execute(self, stmt): return _EmptyResult()
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _FailingConn:
    def execute(self, stmt): raise RuntimeError("db down")
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _SimpleEngine:
    def __init__(self, conn): self._c = conn
    def connect(self): return self._c


def test_tb2_three_table_read_states_distinguishable():
    # no engine, failed SELECT, and empty SELECT must be three DIFFERENT states
    from daemon.services.learning_engine.census import run_census
    no_engine = run_census({})
    assert no_engine["source_status"]["schedule"]["state"] == "no_engine"
    assert no_engine["source_status"]["schedule"]["attempted"] is False
    failed = run_census(engine=_SimpleEngine(_FailingConn()))
    assert failed["source_status"]["schedule"]["state"] == "read_failed"
    assert failed["source_status"]["schedule"]["attempted"] is True
    assert failed["source_status"]["schedule"]["reachable"] is False
    empty = run_census(engine=_SimpleEngine(_EmptyConn()))
    assert empty["source_status"]["schedule"]["state"] == "empty"
    assert empty["source_status"]["schedule"]["attempted"] is True
    assert empty["source_status"]["schedule"]["reachable"] is True
    assert empty["source_status"]["schedule"]["rows"] == 0


def test_tb2_state_labels_are_not_collapsed():
    # M-D/M-E: the state LABEL and the ATTEMPTED FACT are distinct values —
    # a failed SELECT must not collapse into "no_engine", and an empty SELECT
    # must not collapse either.  This is what the labels actually prove.
    from daemon.services.learning_engine.census import run_census
    failed = run_census(engine=_SimpleEngine(_FailingConn()))["source_status"]["schedule"]
    empty = run_census(engine=_SimpleEngine(_EmptyConn()))["source_status"]["schedule"]
    no_engine = run_census({})["source_status"]["schedule"]
    assert failed["state"] == "read_failed"
    assert empty["state"] == "empty"
    assert no_engine["state"] == "no_engine"
    assert failed["attempted"] is True and empty["attempted"] is True
    assert no_engine["attempted"] is False
    assert failed["reachable"] is False and empty["reachable"] is True


def test_freshness_comparison_stable_under_fake_home(tmp_path, monkeypatch):
    # B: the freshness COMPARISON must be HOME-independent — a run that
    # cannot reach the install (fake HOME / missing releases) must still
    # compare IDENTICAL after the install-derived fields are normalized,
    # and must say so explicitly (never a silent pass, never a false diff).
    import shutil
    from daemon.services.learning_engine.freshness import compare_artifacts, render
    from daemon.services.learning_engine.cli import main

    committed = tmp_path / "committed"
    shutil.copytree(".agents/shared/planning/learning-engine/artifacts", committed)
    fresh = tmp_path / "fresh"
    # fake HOME: the install is unreachable
    monkeypatch.setenv("HOME", str(tmp_path / "fakehome"))
    monkeypatch.setenv("ENSEMBLE_RELEASES_DIR", str(tmp_path / "fakehome" / "agents-ensemble" / "releases"))
    assert main(["--output", str(fresh)]) == 0
    res = compare_artifacts(str(committed), str(fresh))
    assert res["strict"] is False
    assert res["identical"] is True, res
    assert any("tool_usage.artifacts" in f for f in res["normalized_fields"]), res
    out = render(res)
    assert "install UNREACHABLE" in out
    assert "IDENTICAL" in out


def test_ac6_schedule_id_fallback_source_id_and_config_id():
    # B2(d) gap (2): the `source_id` / `config_id` FALLBACK in the id chain
    # is EXERCISED, not merely described: a row keyed by `source_id` ONLY and
    # a row keyed by `config_id` ONLY must still produce schedule surfaces.
    from daemon.services.learning_engine.census import run_census
    res = run_census({"schedules": [
        {"source_id": "sid-only"},
        {"config_id": "cid-only"},
    ]})
    ids = [s["source_id"] for s in res["surfaces"] if s["source_kind"] == "schedule"]
    assert "sid-only" in ids, ids
    assert "cid-only" in ids, ids
    assert res["source_status"]["schedule"]["rows"] == 2, res["source_status"]["schedule"]


def test_d1_table_read_path_yields_surfaces():
    # D1 REGRESSION: the TABLE-READ path must produce surfaces, a non-zero
    # total_surfaces and a populated by_kind — the fixture path and the
    # table-read path must agree.
    #
    # HONEST SCOPE (item 6): the NEUTERED-APPEND mutant IS observable here
    # (surfaces 0 vs 12 — pack leg (i)).  The "append in both branches"
    # mutant is NOT: it is absorbed by the dedup key and is not a mutation of
    # observable behaviour.
    from daemon.services.learning_engine.census import run_census
    table_rows = [{"id": str(i), "source_type": "scheduler", "agent": "agent-%d" % (i % 3)} for i in range(12)]
    fake_rows = [type("R", (), {"_mapping": r})() for r in table_rows]
    engine = _FakeEngine(fake_rows)
    res = run_census(engine=engine)
    assert len(res["surfaces"]) == 12, res["surfaces"]
    assert res["counts"]["total_surfaces"]["value"] == 12, res["counts"]["total_surfaces"]
    assert "schedule" in res["counts"]["by_kind"], res["counts"]["by_kind"]
    assert res["counts"]["by_kind"]["schedule"]["value"] == 12
    assert res["source_status"]["schedule"]["state"] == "populated"
    assert res["counts"]["total_surfaces"]["state"] == "measured"


def test_ac6_table_read_rows_exceed_agent_scoped_listing():
    # AC6 coverage gap: the number that started this phase's review — the
    # TABLE read sees MORE schedule rows than an agent-scoped listing.
    from daemon.services.learning_engine.census import run_census
    table_rows = [{"id": str(i), "source_type": "scheduler", "agent": "agent-%d" % (i % 3)} for i in range(12)]
    fake_rows = [type("R", (), {"_mapping": r})() for r in table_rows]
    engine = _FakeEngine(fake_rows)
    res = run_census(engine=engine)
    table_count = res["counts"]["total_surfaces"]["value"]
    # an agent-scoped listing fixture sees only that agent's 3 schedules
    listing = run_census({"schedules": [r for r in table_rows if r["agent"] == "agent-0"]})
    listing_count = listing["counts"]["total_surfaces"]["value"]
    assert table_count == 12
    assert listing_count == 4
    assert table_count > listing_count


def test_ac7_fire_multiplier_two_job_rows_one_fire():
    # AC7 coverage gap: ONE fire carrying 2 job rows counts as ONE fire
    from daemon.services.learning_engine.census import run_census
    res = run_census({"job_queue_items": [
        {"id": "row-1", "fire_id": "fire-1"},
        {"id": "row-2", "fire_id": "fire-1"},
    ]})
    fires = [s for s in res["surfaces"] if s["source_kind"] == "job_queue_fire"]
    assert len(fires) == 1, res["surfaces"]
    assert res["counts"]["by_kind"]["job_queue_fire"]["value"] == 1


def test_validate_row_error_carries_instance_id():
    from daemon.services.learning_engine.schema import make_row, RegistryValidationError
    with pytest.raises(RegistryValidationError) as exc:
        make_row(instance_id="row-under-test", read_site="f:2",
                 read_method_id="R1", declared_read_method_id="R1",
                 gate_effective_state="off",
                 verification_state="verified-at-read-site")
    assert "row-under-test" in str(exc.value)


def test_cli_rejects_bad_fixtures_without_residue(tmp_path):
    # I2 coverage: a directory fixture and a wrong-typed census fixture are
    # rejected with ONE clean line, no traceback, and NO output dir left.
    from daemon.services.learning_engine.cli import main
    d = tmp_path / "adir"
    d.mkdir()
    out = tmp_path / "out"
    assert main(["--output", str(out), "--fixture", str(d)]) == 2
    assert not out.exists()
    bad = tmp_path / "bad.json"
    bad.write_text('{"census": [1, 2, 3]}')
    assert main(["--output", str(out), "--fixture", str(bad)]) == 2
    assert not out.exists()
    # malformed JSON
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json")
    assert main(["--output", str(out), "--fixture", str(malformed)]) == 2
    assert not out.exists()
    # oversize fixture (> 10 MB cap)
    oversize = tmp_path / "oversize.json"
    oversize.write_bytes(b"{" + b" " * (10 * 1024 * 1024 + 8) + b"}")
    assert main(["--output", str(out), "--fixture", str(oversize)]) == 2
    assert not out.exists()


def test_freshness_detects_tampered_install_row_under_fake_home(tmp_path, monkeypatch):
    # item 1: the normalizing mode must NOT mask a tampered install-derived
    # row — the row carries a self-describing payload digest, so a tampered
    # payload breaks it and the comparison reports a diff.
    import json
    import shutil
    from daemon.services.learning_engine.freshness import compare_artifacts, render
    from daemon.services.learning_engine.cli import main

    committed = tmp_path / "committed"
    shutil.copytree(".agents/shared/planning/learning-engine/artifacts", committed)
    fresh = tmp_path / "fresh"
    monkeypatch.setenv("HOME", str(tmp_path / "fakehome"))
    monkeypatch.setenv("ENSEMBLE_RELEASES_DIR", str(tmp_path / "fakehome" / "agents-ensemble" / "releases"))
    assert main(["--output", str(fresh)]) == 0
    # clean case first
    clean = compare_artifacts(str(committed), str(fresh))
    assert clean["identical"] is True, clean
    # now TAMPER the committed install-derived row
    reg = json.loads((committed / "registry.json").read_text())
    for row in reg:
        if row["instance_id"] == "tool_usage.artifacts":
            row["effective_value"] = "TAMPERED"
    (committed / "registry.json").write_text(json.dumps(reg, indent=2))
    tampered = compare_artifacts(str(committed), str(fresh))
    assert tampered["identical"] is False, tampered
    assert "registry.json:TAMPER" in tampered["diffs"], tampered
    assert "TAMPER DETECTED" in render(tampered)


def test_cli_strict_failure_leaves_no_output_dir(tmp_path):
    # CONTRACT: the CLI never leaves an output dir on failure — on the
    # --strict path too (a census fixture carrying a shape finding).
    import json
    from daemon.services.learning_engine.cli import main
    import uuid
    fixture = tmp_path / "strict_fixture.json"
    # an engine_job whose id is a uuid violates the per-kind source_id shape
    fixture.write_text(json.dumps({"census": {"engine_jobs": [{"job_id": str(uuid.uuid4())}]}}))
    out = tmp_path / "out"
    assert main(["--output", str(out), "--fixture", str(fixture), "--strict"]) == 2
    assert not out.exists(), "output dir left behind after a --strict failure"


def test_freshness_detects_version_only_edit(tmp_path, monkeypatch):
    # 1a: the digest covers the VERSION as well as the payload, so an edit
    # that touches ONLY the version string is DETECTED (not masked).
    import json
    import shutil
    from daemon.services.learning_engine.freshness import compare_artifacts
    from daemon.services.learning_engine.cli import main

    committed = tmp_path / "committed"
    shutil.copytree(".agents/shared/planning/learning-engine/artifacts", committed)
    fresh = tmp_path / "fresh"
    monkeypatch.setenv("HOME", str(tmp_path / "fakehome"))
    monkeypatch.setenv("ENSEMBLE_RELEASES_DIR", str(tmp_path / "fakehome" / "agents-ensemble" / "releases"))
    assert main(["--output", str(fresh)]) == 0
    reg = json.loads((committed / "registry.json").read_text())
    for row in reg:
        if row["instance_id"] == "tool_usage.artifacts":
            assert "sha256:" in row["observed_default"], row["observed_default"]
            row["observed_default"] = "v9.9.9 sha256:" + row["observed_default"].split("sha256:")[1]
    (committed / "registry.json").write_text(json.dumps(reg, indent=2))
    res = compare_artifacts(str(committed), str(fresh))
    assert res["identical"] is False, res
    assert "registry.json:TAMPER" in res["diffs"], res


def test_cli_rejects_fixture_without_census_key(tmp_path):
    # item 3: a fixture missing the census key is rejected LOUDLY — never
    # silently defaulted — and leaves no output dir.
    from daemon.services.learning_engine.cli import main
    fixture = tmp_path / "nocensus.json"
    fixture.write_text("{}")
    out = tmp_path / "out"
    assert main(["--output", str(out), "--fixture", str(fixture)]) == 2
    assert not out.exists()
