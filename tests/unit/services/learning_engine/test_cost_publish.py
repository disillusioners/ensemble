"""T3.5 — the publish path (G3.6 zero-flip live read · G3.7 the +1 · G3.8
no fabricated cut-set · the D3.9 completeness pin · the ``adapt_f23`` shape).

HERMETIC SUBSTRATE (disclosed): the DB-backed tests build ONE TEMPFILE
SQLite database per test under ``tmp_path`` (``sqlite3.connect(<tmp_path
file>)`` — seeded once, then ONE FRESH connection per tick through the
adapter's injected ``db_connect``, which is exactly the house ONE-SHOT
shape; ``db.one_shot`` closes each inside the tick). The settings-store
tests build one in-memory ``sqlite://`` engine holding ``app_settings``.
The census and the exposition body are NEVER started — a SPIED census
connection factory proves no census DB work happened. No PG, no daemon,
no network, no live DB.

WHY A TEMPFILE AND NOT ``:memory:``: the adapter closes its connection
inside the tick (AM-11). A ``:memory:`` database dies with its
connection; a tempfile survives across the per-tick one-shots, which is
what the production PG ledger does.
"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from daemon import checkpoint_metrics as cm
from daemon.services import metrics_gate, metrics_census
from daemon.services.learning_engine import lane_rollup as lr
from daemon.services.metrics_query.provider import RegistryMetricsQueryProvider
from daemon.services.metrics_query.ring import TrendRingStore, series_key
from daemon.services.metrics_query.roster import roster_family_names
from daemon.services.metrics_query.sampler import MetricsSampler
from daemon.services.metrics_query.wiring import adjudication
from daemon.services.metrics_query.wiring import learning_engine_cost as lec
from daemon.services.metrics_query.wiring import registry
from daemon.services.metrics_query.wiring import sources as wiring_sources
from daemon.models.app_settings import AppSetting
from daemon.services.settings_service import SettingsService

FAMILY = "learning_engine_cost"
METRIC = "ensemble_learning_engine_cost_tokens_total"
SITES = lec.SITES

LEDGER_DDL = (
    "CREATE TABLE IF NOT EXISTS llm_token_ledger ("
    " id INTEGER PRIMARY KEY, instance_id TEXT, site TEXT NOT NULL,"
    " call_ordinal INTEGER NOT NULL, model TEXT, input_tokens INTEGER,"
    " output_tokens INTEGER, total_tokens INTEGER, attempt INTEGER NOT NULL DEFAULT 1,"
    " usage_missing BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMP NOT NULL)"
)
INSTANCES_DDL = "CREATE TABLE instances (id TEXT PRIMARY KEY, parent_id TEXT)"
TASK_DDL = "CREATE TABLE task (id INTEGER PRIMARY KEY, instance_id TEXT, started_at TIMESTAMP, completed_at TIMESTAMP)"

#: (instance, site, total_tokens, usage_missing) — one row per site so the
#: cross-product is fully served, plus a NULL-instance row (global only) and
#: a usage_missing row (counted, summed as nothing).
ROWS: list[tuple[str | None, str, int | None, bool]] = [
    ("i-1", "dispatch", 100, False),
    ("i-1", "dispatch_heal_retry", 10, False),
    ("i-1", "post_compaction", 20, False),
    ("i-1", "post_compaction_heal_retry", 30, False),
    ("i-1", "pre_terminal_repair", 40, False),
    ("i-1", "summarizer_loop_repair", 50, False),
    ("i-1", "watchover_check", 60, False),
    ("i-1", "watchover_snapshot", 70, False),
    ("i-1", "summarizer_compaction", 80, False),
    ("i-1", "summarizer_symptom", 90, False),
    ("i-1", "skill_selector", 7, False),
    (None, "dispatch", 1000, False),
    ("i-2", "dispatch", None, True),
]
EXPECTED_TOKENS = {site: value for _i, site, value, _m in ROWS if value is not None}
EXPECTED_TOKENS["dispatch"] = 100 + 1000  # the NULL-instance row is GLOBAL


def _seed(path: Path, rows: list[tuple[str | None, str, int | None, bool]] = ROWS) -> None:
    """sqlite3 connect: ONE connection to the test's own tempfile, closed
    at the end of the seed."""
    raw = sqlite3.connect(str(path))
    try:
        for statement in (INSTANCES_DDL, TASK_DDL, LEDGER_DDL):
            raw.execute(statement)
        raw.executemany(
            "INSERT INTO llm_token_ledger (instance_id, site, call_ordinal, model,"
            " input_tokens, output_tokens, total_tokens, attempt, usage_missing,"
            " created_at) VALUES (?, ?, 1, 'm', NULL, NULL, ?, 1, ?, ?)",
            [(i, s, t, m, "2026-12-01T00:00:00+00:00") for i, s, t, m in rows],
        )
        raw.commit()
    finally:
        raw.close()


class _OneShot:
    """A proxy over ONE raw sqlite3 connection — the house one-shot's
    ``cursor()`` + ``close()`` surface, with the close COUNTED. (A
    ``sqlite3.Connection`` is a C type: its ``close`` cannot be rebound
    on the instance, so the count lives on a proxy.)"""

    def __init__(self, raw: Any, spy: "_ConnectSpy") -> None:
        self._raw = raw
        self._spy = spy

    def cursor(self) -> Any:
        return self._raw.cursor()

    def close(self) -> None:
        self._spy.closed += 1
        self._raw.close()


class _ConnectSpy:
    """The injected ``db_connect`` — ONE fresh sqlite3 connection per tick
    (the house one-shot shape), counting opens/closes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.opened = 0
        self.closed = 0

    def __call__(self, dsn: str, **kwargs: Any) -> Any:
        self.opened += 1
        # sqlite3 connect: ONE per tick, closed inside the tick by
        # ``db.one_shot`` (AM-11).
        return _OneShot(sqlite3.connect(str(self.path)), self)


@pytest.fixture(autouse=True)
def _isolated_registry(monkeypatch):
    """A clean registry per test. The publisher cadence is pinned to 0 so
    EVERY ``.set()`` re-swaps the published pointer: with the house
    default (15 s) only the FIRST set of a tick publishes and the other
    ten sites wait for the next cadence window — a pre-existing publisher
    property, not this family's. The metrics knob sits at its LIVE
    default (OFF, no env, no override)."""
    cm.reset_for_tests()
    monkeypatch.setattr(cm, "_publisher_cadence_provider", lambda: 0.0)
    monkeypatch.delenv(metrics_gate.ENV_VAR, raising=False)
    metrics_gate.set_managed_metrics_enabled(False)
    yield
    wiring_sources.unbind_sources()
    cm.reset_for_tests()
    metrics_gate.set_managed_metrics_enabled(False)


def _bind(path: Path) -> _ConnectSpy:
    spy = _ConnectSpy(path)
    wiring_sources.bind_sources(wiring_sources.WiringSources(dsn="sqlite:///%s" % path.name, db_connect=spy))
    return spy


def _run(tmp_path: Path, rows=ROWS) -> tuple[_ConnectSpy, Any]:
    path = tmp_path / "m1.db"
    _seed(path, rows)
    spy = _bind(path)
    lec.adapt_learning_engine_cost(None)
    return spy, lec.cost_tokens_total


def _data_lines() -> list[str]:
    """The family's DATA lines in the exposition — every line that begins
    with the metric name followed by a label brace (the HELP/TYPE
    headers carry the bare name and are emitted for every registered
    metric, series or not)."""
    return [
        line
        for line in cm.render_metrics().splitlines()
        if line.startswith(METRIC + "{") or line == METRIC + " 0"
    ]


# ── G3.6 — the publish path reads live with ZERO settings changes ─────────


class TestZeroFlipLiveRead:
    def test_the_knob_is_off_and_the_family_still_reads_live(
        self, tmp_path, monkeypatch
    ) -> None:
        """G3.6 — ``limits.metrics_enabled`` is the LIVE default (OFF, no
        env, no override) and a read of the family is a VALUE, not
        ``series_absent``. RED when the adapter is unwired (R3.2 ⇒
        ``series_absent``), when the adapter grows a gate read, or when
        the fixture loses a site (the count reads 10)."""
        assert metrics_gate.metrics_enabled() is False  # the live default
        spy, metric = _run(tmp_path)
        assert spy.opened == 1 and spy.closed == 1
        assert metrics_gate.metrics_enabled() is False  # no flip happened

        provider = RegistryMetricsQueryProvider()
        families = {family["id"]: family for family in provider.families()}
        family = families[FAMILY]
        assert family["availability"] == {"state": "live"}, family["availability"]
        assert family["live_series_count"] == 11
        assert family["role"] == cm.FAMILY_ROLE_CHART
        assert [entry["name"] for entry in family["names"]] == [METRIC]
        # …and the VALUES are the ledger's per-site sums.
        snapshot = provider.snapshot(family=FAMILY)
        served = {entry["labels"]["site"]: entry["value"] for entry in snapshot}
        assert served == EXPECTED_TOKENS
        # The usage_missing-only site contributes its (known) rows only.
        assert served["dispatch"] == 1100
        # The exposition carries the eleven DATA lines (the detector the
        # absent-tests rely on is proven to see lines when they exist).
        assert len(_data_lines()) == 11

    def test_the_sampler_collects_the_family_into_the_trend_ring(self, tmp_path) -> None:
        """The registry's sample path end to end — stage A (the adapter)
        then stage B (the ring). RED when stage B cannot see the series
        (an unpublished metric ⇒ ``tick()`` appends 0)."""
        path = tmp_path / "m1.db"
        _seed(path)
        _bind(path)
        ring = TrendRingStore(effective_interval_s=15.0)
        sampler = MetricsSampler(
            ring=ring,
            adapters=[lec.adapt_learning_engine_cost],
            metrics_provider=lambda: [lec.cost_tokens_total],
        )
        appended = sampler.tick()
        assert appended == 11
        key = series_key(METRIC, (("site", "dispatch"),))
        assert ring.points(key)[-1][1] == 1100.0
        assert len(ring.keys()) == 11

    def test_no_census_tick_fired_and_no_override_row_was_written(
        self, tmp_path, monkeypatch
    ) -> None:
        """G3.6 — "the census/exposition gates remain OFF — asserted by
        no census tick fired during the window", and no override row was
        written. The spies are PROVEN to count in the same test: a
        ``CensusSampler.collect()`` AFTER the window fires both, so a
        zero count during the window is a measurement, not a dead spy."""
        census_connects: list[str] = []
        collects: list[str] = []
        real_connect = metrics_census.connect_census
        real_collect = metrics_census.CensusSampler.collect

        def _spy_connect(dsn: str) -> Any:
            census_connects.append(dsn)
            raise RuntimeError("the census must not connect during the window")

        def _spy_collect(self: Any) -> Any:
            collects.append("collect")
            return real_collect(self)

        monkeypatch.setattr(metrics_census, "connect_census", _spy_connect)
        monkeypatch.setattr(metrics_census.CensusSampler, "collect", _spy_collect)

        settings = create_engine("sqlite://")  # in-memory: the override store
        SQLModel.metadata.create_all(settings, tables=[AppSetting.__table__])
        try:
            _run(tmp_path)
            # The window: the family published 11 series…
            assert len(lec.cost_tokens_total.published_snapshot() or {}) == 11
            # …while NO census DB work happened and NO override was written.
            assert census_connects == []
            assert collects == []
            assert SettingsService(engine=settings).get_overrides() == {}
            assert metrics_gate.metrics_enabled() is False
            # THE PAIRED NEGATIVE — the spies DO count when the census runs.
            census = metrics_census.CensusSampler(dsn="postgresql://spy")
            assert census.collect() is None  # never raises; the spy raised inside
            assert census_connects == ["postgresql://spy"]
            assert collects == ["collect"]
            # …and the override detector DOES see a row when one exists.
            SettingsService(engine=settings).set_override("limits.metrics_enabled", True)
            assert SettingsService(engine=settings).get_overrides() == {
                "limits.metrics_enabled": True
            }
        finally:
            settings.dispose()

    def test_a_second_tick_reads_a_fresh_connection_and_new_rows(
        self, tmp_path
    ) -> None:
        """AM-11 — a NEW one-shot per tick, and a row that landed between
        ticks is seen at the next tick (no stale cache). RED when the
        adapter caches its connection or its values."""
        path = tmp_path / "m1.db"
        _seed(path)
        spy = _bind(path)
        lec.adapt_learning_engine_cost(None)
        assert (spy.opened, spy.closed) == (1, 1)
        raw = sqlite3.connect(str(path))  # sqlite3 connect: the "new row" writer
        try:
            raw.execute(
                "INSERT INTO llm_token_ledger (instance_id, site, call_ordinal,"
                " total_tokens, usage_missing, created_at)"
                " VALUES ('i-3', 'dispatch', 2, 5, FALSE, '2026-12-01T00:00:01+00:00')"
            )
            raw.commit()
        finally:
            raw.close()
        lec.adapt_learning_engine_cost(None)
        assert (spy.opened, spy.closed) == (2, 2)
        # The registry value is the NEW sum; the published pointer is
        # re-swapped explicitly (the pinned cadence would otherwise hold
        # the first snapshot — the publisher's own contract).
        assert lec.cost_tokens_total.get(site="dispatch") == 1105
        lec.cost_tokens_total.publish(force=True)
        snapshot = RegistryMetricsQueryProvider().snapshot(family=FAMILY)
        assert {e["labels"]["site"]: e["value"] for e in snapshot}["dispatch"] == 1105


# ── G3.7 — the census moves exactly +1 ───────────────────────────────────


class TestTheCensusPlusOne:
    def test_the_census_moved_exactly_plus_one(self) -> None:
        """G3.7 — 29→30, 19→20 (14 IN + 6 PARTIAL), roster +1 (14), the
        family registered and wired. RED on a second +1 or on a lost
        row."""
        verdicts = adjudication.CATALOG_FAMILY_VERDICTS
        assert len(verdicts) == 30
        assert len(adjudication.REGISTERED_FAMILIES) == 20
        assert sum(1 for v, _s in verdicts.values() if v == "IN") == 14
        assert sum(1 for v, _s in verdicts.values() if v == "PARTIAL") == 6
        assert verdicts[FAMILY][0] == "IN"
        assert FAMILY in adjudication.REGISTERED_FAMILIES
        assert FAMILY in registry.registered_families()
        assert "learning_engine_cost" in roster_family_names()
        assert len(roster_family_names()) == 14
        # No family is counted twice (a duplicate id would be the R3.6 collision).
        names = sorted(roster_family_names())
        assert len(set(names)) == len(names) == 14

    def test_the_roster_row_is_the_only_roster_delta(self) -> None:
        from daemon.services.metrics_query.roster import (
            CHART_PRIMARY_ROSTER,
            CHART_ROLE_STEP,
        )

        rows = [entry for entry in CHART_PRIMARY_ROSTER if entry.family == FAMILY]
        assert len(rows) == 1
        assert [series.name for series in rows[0].series] == [METRIC]
        assert rows[0].series[0].chart_role == CHART_ROLE_STEP
        assert rows[0].series[0].labels == "{site}"


# ── G3.8 — no fabricated cut-set ─────────────────────────────────────────

#: Every key the published payload is ALLOWED to carry — asserted as a
#: set, so a new key (a fabricated ``rows_cut_by_budget``) is RED by
#: construction, not by a substring guess.
SNAPSHOT_ENTRY_KEYS = {"name", "labels", "kind", "monotonic", "last_publish_age_s", "value"}
FAMILY_KEYS = {
    "id",
    "names",
    "live_series_count",
    "availability",
    "role",
    "source_idiom",
    "durability",
    "cardinality_contribution",
}
NAME_KEYS = {"name", "kind", "labels", "help", "buckets", "cardinality_class", "monotonic", "chart_role"}
SITE_TOTAL_KEYS = {"ledger_rows", "known_rows", "tokens", "usage_missing_rows"}


class TestNoFabricatedCutSet:
    def test_the_published_payload_carries_no_cut_set_field(self, tmp_path) -> None:
        """G3.8 / D3.12 — the payload's KEY SETS are pinned exactly; no
        key names a budget cut, an omitted row or a dropped set. RED when
        any key is added to the provider's entry, the family catalog
        row, the name row or the rollup's per-site totals."""
        _run(tmp_path)
        provider = RegistryMetricsQueryProvider()
        # W3: the snapshot is materialised and pinned NON-EMPTY before
        # the key-set loop — the previous form sat INSIDE the ``for``,
        # so an empty snapshot skipped the pins silently (a gate that
        # could not fail). NAMED REVERT PROOF: make the snapshot empty
        # (e.g. seed no rows) ⇒ this leg REDs at the non-vacuity guard.
        snapshot = list(provider.snapshot(family=FAMILY))
        assert snapshot, "the snapshot is empty — the key-set pins are vacuous"
        for entry in snapshot:
            assert set(entry) == SNAPSHOT_ENTRY_KEYS
            assert set(entry["labels"]) == {"site"}
        family = {f["id"]: f for f in provider.families()}[FAMILY]
        assert set(family) == FAMILY_KEYS
        assert set(family["names"][0]) == NAME_KEYS
        raw = sqlite3.connect(str(tmp_path / "m1.db"))  # sqlite3 connect: read the totals
        try:
            totals = lr.global_tokens_by_site(raw)
        finally:
            raw.close()
        for site, site_totals in totals.items():
            assert set(site_totals) == SITE_TOTAL_KEYS, site

    def test_an_empty_ledger_renders_unmeasurable_and_publishes_nothing(
        self, tmp_path
    ) -> None:
        """G3.8 — "the report renders UNMEASURABLE (never 0) when M1 has
        no rows": the rollup says UNMEASURABLE and the adapter sets NO
        series (the family is ``series_absent`` — absent ≠ zero). RED
        when the adapter invents a ``0`` line per site (11 zero series
        would be served and the family would read ``live``)."""
        path = tmp_path / "m1.db"
        _seed(path, rows=[])
        _bind(path)
        lec.adapt_learning_engine_cost(None)
        assert lec.cost_tokens_total.published_snapshot() is None or (
            lec.cost_tokens_total.published_snapshot() == {}
        )
        family = {f["id"]: f for f in RegistryMetricsQueryProvider().families()}[FAMILY]
        assert family["availability"] == {"state": "dark", "reason": "series_absent"}
        raw = sqlite3.connect(str(path))  # sqlite3 connect: the rollup read
        try:
            lane = lr.compute_lane_rollup(raw, "i-1", timestamp="T")
        finally:
            raw.close()
        assert lane["tokens"]["value"].startswith("UNMEASURABLE(")
        # The exposition carries the family's HELP/TYPE header (every
        # registered metric does) but NO DATA LINE — the set of data
        # lines for the family is EMPTY, never eleven zeros.
        assert _data_lines() == []

    def test_a_usage_missing_only_site_is_absent_never_zero(self, tmp_path) -> None:
        """RED when the adapter coalesces an all-``usage_missing`` site to
        ``0`` (a structural zero presented as a measurement)."""
        path = tmp_path / "m1.db"
        _seed(path, rows=[("i-2", "dispatch", None, True)])
        _bind(path)
        lec.adapt_learning_engine_cost(None)
        assert lec.cost_tokens_total.published_snapshot() in (None, {})
        assert _data_lines() == []


# ── D3.9 — the completeness pin ──────────────────────────────────────────


class TestTheCompletenessPin:
    def test_every_served_site_is_declared_and_the_cross_product_is_fully_served(
        self, tmp_path
    ) -> None:
        """D3.9 — the declared cross-product (11 sites) is fully served
        and nothing undeclared is served. RED when the fixture drops a
        site's row (the gap is named) or the vocabulary drifts."""
        _run(tmp_path)
        missing, undeclared = lec.completeness_gaps(lec.served_sites())
        assert missing == ()
        assert undeclared == frozenset()

    def test_a_dropped_site_row_is_red(self, tmp_path) -> None:
        """THE mutation — one site's row missing from the ledger ⇒ the
        pin names exactly that site. RED-proof that the pin can fail."""
        rows = [row for row in ROWS if row[1] != "summarizer_symptom"]
        _run(tmp_path, rows=rows)
        missing, undeclared = lec.completeness_gaps(lec.served_sites())
        assert missing == ((("site", "summarizer_symptom"),),)
        assert undeclared == frozenset()

    def test_an_adapter_that_skips_one_site_is_red(self, tmp_path, monkeypatch) -> None:
        """In-memory mutation of the EMITTER — a ``.set`` that refuses one
        site ⇒ the same gap. No tree write."""
        path = tmp_path / "m1.db"
        _seed(path)
        _bind(path)
        real = lec.cost_tokens_total
        skipped: list[str] = []

        class _Skipping:
            def set(self, value: float, labels=None, **kwargs: str) -> None:
                site = (labels or {}).get("site") or kwargs.get("site")
                if site == "dispatch":
                    skipped.append(site)
                    return
                real.set(value, **(labels or kwargs))

        monkeypatch.setattr(lec, "cost_tokens_total", _Skipping())
        lec.adapt_learning_engine_cost(None)
        assert skipped == ["dispatch"]
        monkeypatch.setattr(lec, "cost_tokens_total", real)
        missing, _undeclared = lec.completeness_gaps(lec.served_sites())
        assert missing == ((("site", "dispatch"),),)

    def test_an_undeclared_site_is_folded_by_the_registry_and_reported(
        self, tmp_path
    ) -> None:
        """AM-2d — the adapter passes the RAW token; the REGISTRY folds it
        to ``other`` and counts ``ensemble_metrics_invalid_label_total``;
        the pin reports the folded series as UNDECLARED. RED when the
        adapter pre-folds (the counter never fires) or when ``other`` is
        declared (drift would be invisible)."""
        path = tmp_path / "m1.db"
        _seed(path, rows=ROWS + [("i-9", "mystery_site", 1, False)])
        _bind(path)
        invalid = next(
            m for m in cm.registered_metrics() if m.name == "ensemble_metrics_invalid_label_total"
        )
        prior = invalid.get(metric=METRIC, label="site")
        lec.adapt_learning_engine_cost(None)
        assert "other" not in SITES
        missing, undeclared = lec.completeness_gaps(lec.served_sites())
        assert missing == ()  # the eleven declared sites are all still served
        assert undeclared == frozenset({(("site", "other"),)})
        # The registry's own drift signal fired exactly once.
        assert invalid.get(metric=METRIC, label="site") == prior + 1

    def test_the_gap_helper_is_pure_and_ordered(self) -> None:
        """The helper itself: declaration order preserved, undeclared
        keys and values both reported, an empty declaration ⇒ nothing
        expected. RED when ``missing`` loses its order or stops being a
        set difference."""
        missing, undeclared = lec.completeness_gaps(
            [{"site": "skill_selector"}, {"site": "nope"}, {"site": "dispatch"}]
        )
        assert tuple(combo[0][1] for combo in missing) == tuple(
            s for s in SITES if s not in {"skill_selector", "dispatch"}
        )
        assert undeclared == frozenset({(("site", "nope"),)})
        # An EMPTY declaration has the empty combination as its whole
        # cross-product ({} → {()}): unserved, it is the one gap; a
        # served unlabelled line closes it.
        assert lec.completeness_gaps([], allowed_values={}) == (((),), frozenset())
        assert lec.completeness_gaps([{}], allowed_values={}) == ((), frozenset())


# ── the adapter's shape (adapt_f23) + the same-change rule ───────────────


class TestTheAdapterShape:
    def test_no_dsn_early_returns_and_never_connects(self) -> None:
        wiring_sources.bind_sources(wiring_sources.WiringSources())
        lec.adapt_learning_engine_cost(None)
        assert lec.cost_tokens_total.published_snapshot() in (None, {})

    def test_a_connect_failure_degrades_to_no_series_and_never_raises(self) -> None:
        def _boom(dsn: str, **kwargs: Any) -> Any:
            raise RuntimeError("the ledger database is gone")

        wiring_sources.bind_sources(
            wiring_sources.WiringSources(dsn="postgresql://fake", db_connect=_boom)
        )
        lec.adapt_learning_engine_cost(None)  # must not raise
        assert lec.cost_tokens_total.published_snapshot() in (None, {})

    def test_non_integer_values_are_skipped_not_fatal(self) -> None:
        """``int()`` guards — a malformed sum never reaches ``.set()``."""

        class _Cursor:
            description = (("site",), ("tokens",))

            def execute(self, sql: str, params: Any = None) -> None:
                pass

            def fetchall(self) -> list[tuple[Any, ...]]:
                return [("dispatch", "not-a-number"), ("skill_selector", 3)]

            def close(self) -> None:
                pass

        class _Conn:
            def cursor(self) -> _Cursor:
                return _Cursor()

            def close(self) -> None:
                pass

        wiring_sources.bind_sources(
            wiring_sources.WiringSources(dsn="postgresql://fake", db_connect=lambda *a, **k: _Conn())
        )
        lec.adapt_learning_engine_cost(None)
        assert lec.cost_tokens_total.get(site="skill_selector") == 3
        assert lec.cost_tokens_total.get(site="dispatch") == 0  # never set
        assert (("site", "dispatch"),) not in (lec.cost_tokens_total.published_snapshot() or {})

    def test_the_rollup_is_imported_lazily_and_sqlalchemy_never(self) -> None:
        """AM-11 / the lazy-import rule — the wiring module carries NO
        module-level import of the learning-engine package and NO
        sqlalchemy import string. RED when the lazy import is hoisted."""
        source = Path(lec.__file__).read_text(encoding="utf-8")
        for forbidden in ("from sqlalchemy", "import sqlalchemy"):
            assert forbidden not in source, forbidden
        tree = ast.parse(source)
        top_level_imports = [
            node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        for node in top_level_imports:
            rendered = ast.unparse(node)
            assert "learning_engine" not in rendered, rendered
        # …and the tick body DOES import it (inside the function).
        tick = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "adapt_learning_engine_cost"
        )
        assert any(
            isinstance(node, ast.ImportFrom) and node.module == "daemon.services.learning_engine"
            for node in ast.walk(tick)
        )

    def test_the_site_vocabulary_is_the_sink_vocabulary(self) -> None:
        """The same-change rule (AMD-14) made mechanical: the family's
        declared ``site`` set IS the sink's closed vocabulary, in the
        plan's order. RED when either lane edits its copy alone."""
        from daemon.services.learning_engine import m1_schema

        assert tuple(lec.SITES) == tuple(m1_schema.SITE_LABELS)
        assert len(lec.SITES) == 11 == len(set(lec.SITES))


# ── the stale engine-module comment (T3.9 / G3.10) ───────────────────────


class TestTheEngineModuleComment:
    def test_the_stale_clause_is_gone_and_the_correction_is_present(self) -> None:
        """G3.10 — BOTH halves: ``P6 owns`` is gone AND P3 is named as
        the owner of the single ``+1`` (D2.14). RED when either half is
        reverted."""
        from daemon.services.engine import metrics as engine_metrics

        source = Path(engine_metrics.__file__).read_text(encoding="utf-8")
        assert "P6 owns" not in source
        assert "P6" not in source.split('"""', 2)[1]  # the module docstring names no P6
        docstring = engine_metrics.__doc__ or ""
        assert "P3" in docstring
        assert "+1" in docstring
        assert "D2.14" in docstring
        assert "learning_engine_cost" in docstring
        assert "learning_engine_cost.py" in docstring
        # The F-1 fact itself survives (the engine registers no family).
        assert "no ``ensemble_engine_*`` family is registered here (F-1)" in docstring
        assert "This module registers no family" in docstring
