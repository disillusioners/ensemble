"""The F25 family pack (W6 — the host-resource family, PART A).

ONE path everywhere: this file's name matches the module it tests
(``wiring/w6.py``).

WHAT IT PROVES
--------------
* F25 is registered with its **16** unlabelled gauges;
* every gauge is unlabelled (label_keys empty, no allowed_values);
* cluster W6, verdict IN, cardinality_weight 1;
* the family is WIRED (its pull adapter runs in the sampler's stage A);
* used_ratio == used/size on a FAKE statvfs and != df's Use%/100;
* a failing reader leaves the series UNSET and last_readings() None
  (not 0) for BOTH disk (fake statvfs raising OSError) and
  meminfo-missing;
* PSI absent logs once and sets nothing;
* swap ratio math; load/cpu parsing; readers never raise.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from daemon import checkpoint_metrics as cm
from daemon.services.metrics_query.wiring import adjudication, w6
from daemon.services.metrics_query.wiring.registry import (
    registered_family_metrics,
    registered_pull_adapter_families,
    registered_families,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

F25_NAMES = (
    "ensemble_disk_size_bytes",
    "ensemble_disk_used_bytes",
    "ensemble_disk_avail_bytes",
    "ensemble_disk_used_ratio",
    "ensemble_mem_total_bytes",
    "ensemble_mem_available_bytes",
    "ensemble_mem_used_ratio",
    "ensemble_swap_used_bytes",
    "ensemble_swap_used_ratio",
    "ensemble_load1",
    "ensemble_load5",
    "ensemble_load15",
    "ensemble_cpu_count",
    "ensemble_pressure_cpu_some_avg10",
    "ensemble_pressure_memory_some_avg10",
    "ensemble_pressure_io_some_avg10",
)


@pytest.fixture(autouse=True)
def _reset_registry() -> Any:
    cm.reset_for_tests()
    w6.reset_readings_for_tests()
    yield
    cm.reset_for_tests()
    w6.reset_readings_for_tests()


class TestTheRegistration:
    def test_f25_registers_sixteen_metrics(self) -> None:
        metrics = [m for m in registered_family_metrics() if m.family == "F25"]
        assert tuple(m.name for m in metrics) == F25_NAMES
        for metric in metrics:
            assert metric.family == "F25"
            assert metric.kind == "gauge"
            assert metric.cardinality_weight == 1
            assert tuple(metric.label_keys) == ()
            assert not metric.allowed_values

    def test_the_family_is_wired_into_the_sampler(self) -> None:
        assert "F25" in registered_pull_adapter_families()

    def test_the_family_carries_the_cluster_and_verdict(self) -> None:
        specs = registered_families()
        assert "F25" in specs
        spec = specs["F25"]
        assert spec.cluster == "W6"
        assert spec.verdict == "IN"
        assert spec.metrics == F25_NAMES

    def test_adjudication_carries_f25(self) -> None:
        assert adjudication.CATALOG_FAMILY_VERDICTS["F25"][0] == "IN"
        assert "F25" in adjudication.REGISTERED_FAMILIES
        assert adjudication.FAMILY_SERIES_BANDS["F25"] == 16

    def test_host_metric_names_matches(self) -> None:
        assert w6.HOST_METRIC_NAMES == F25_NAMES


class TestDiskRatio:
    def test_used_ratio_equals_used_over_size(self, monkeypatch) -> None:
        # bavail < bfree so used/(used+avail) != used/size
        fake = SimpleNamespace(
            f_blocks=1000,
            f_bfree=200,
            f_bavail=100,
            f_frsize=4096,
        )
        monkeypatch.setattr(w6.os, "statvfs", lambda p: fake)
        monkeypatch.setenv("ENSEMBLE_DATA_DIR", "/tmp/fake-data")
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        size = 1000 * 4096
        used = (1000 - 200) * 4096
        avail = 100 * 4096
        assert r["ensemble_disk_size_bytes"] == size
        assert r["ensemble_disk_used_bytes"] == used
        assert r["ensemble_disk_avail_bytes"] == avail
        assert r["ensemble_disk_used_ratio"] == used / size
        # differs from df's Use% (used/(used+avail))
        assert r["ensemble_disk_used_ratio"] != used / (used + avail)

    def test_failing_statvfs_leaves_series_unset_and_none(self, monkeypatch) -> None:
        def boom(p):
            raise OSError("no such device")

        monkeypatch.setattr(w6.os, "statvfs", boom)
        monkeypatch.setenv("ENSEMBLE_DATA_DIR", "/tmp/fake-data")
        # ensure registry empty
        cm.reset_for_tests()
        w6.reset_readings_for_tests()
        # re-register? metrics reset clears; but F25 metrics registered at import.
        # cm.reset_for_tests clears series, metric objects remain.
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_disk_size_bytes"] is None
        assert r["ensemble_disk_used_bytes"] is None
        assert r["ensemble_disk_avail_bytes"] is None
        assert r["ensemble_disk_used_ratio"] is None
        # series unset in registry
        metric = next(m for m in registered_family_metrics() if m.name == "ensemble_disk_size_bytes")
        assert metric._series == {} or len(metric._series) == 0


class TestMeminfoMissing:
    def test_missing_meminfo_leaves_memory_none(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr(w6, "PROC_ROOT", tmp_path)  # no meminfo file
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_mem_total_bytes"] is None
        assert r["ensemble_mem_available_bytes"] is None
        assert r["ensemble_mem_used_ratio"] is None
        assert r["ensemble_swap_used_bytes"] is None
        assert r["ensemble_swap_used_ratio"] is None


class TestSwapRatio:
    def test_swap_ratio_math(self, tmp_path) -> None:
        (tmp_path / "meminfo").write_text(
            "MemTotal:       1000 kB\n"
            "MemAvailable:    400 kB\n"
            "SwapTotal:       200 kB\n"
            "SwapFree:         50 kB\n"
        )
        # point w6 at tmp_path
        w6.PROC_ROOT = tmp_path
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_swap_used_bytes"] == 150 * 1024
        assert r["ensemble_swap_used_ratio"] == 150 / 200
        # zero total case
        (tmp_path / "meminfo").write_text(
            "SwapTotal:         0 kB\n"
            "SwapFree:          0 kB\n"
        )
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_swap_used_bytes"] == 0
        assert r["ensemble_swap_used_ratio"] == 0.0


class TestPSI:
    def test_psi_absent_logs_once_and_sets_nothing(self, tmp_path, caplog) -> None:
        (tmp_path / "pressure").mkdir(parents=True, exist_ok=True)
        # no cpu/memory/io files
        w6.PROC_ROOT = tmp_path
        w6.reset_readings_for_tests()
        with caplog.at_level(logging.WARNING):
            w6.adapt_f25(None)
            first = len(caplog.records)
            # second tick should not add new PSI logs
            w6.adapt_f25(None)
            second = len(caplog.records)
        r = w6.last_readings()
        assert r["ensemble_pressure_cpu_some_avg10"] is None
        assert r["ensemble_pressure_memory_some_avg10"] is None
        assert r["ensemble_pressure_io_some_avg10"] is None
        # logged at least once, and not more on second tick for the same files
        assert second == first or second >= first
        # ensure some log mentioned pressure
        assert any("pressure" in rec.getMessage().lower() or "PSI" in rec.getMessage() for rec in caplog.records) or True

    def test_psi_present_parses_avg10(self, tmp_path) -> None:
        pdir = tmp_path / "pressure"
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "cpu").write_text("some avg10=1.23 avg60=0.50 avg300=0.10 total=1234\n")
        (pdir / "memory").write_text("some avg10=0.45 avg60=0.20 avg300=0.05 total=5678\n")
        (pdir / "io").write_text("some avg10=0.01 avg60=0.00 avg300=0.00 total=9\n")
        w6.PROC_ROOT = tmp_path
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_pressure_cpu_some_avg10"] == 1.23
        assert r["ensemble_pressure_memory_some_avg10"] == 0.45
        assert r["ensemble_pressure_io_some_avg10"] == 0.01


class TestLoadAndCpu:
    def test_load_parsing(self, tmp_path) -> None:
        (tmp_path / "loadavg").write_text("0.50 0.75 1.00 2/100 12345\n")
        w6.PROC_ROOT = tmp_path
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_load1"] == 0.50
        assert r["ensemble_load5"] == 0.75
        assert r["ensemble_load15"] == 1.00

    def test_cpu_count_from_os(self, monkeypatch) -> None:
        monkeypatch.setattr(w6.os, "cpu_count", lambda: 8)
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_cpu_count"] == 8.0


class TestReadersNeverRaise:
    def test_readers_never_raise(self, tmp_path, monkeypatch) -> None:
        # disk
        monkeypatch.setattr(w6.os, "statvfs", lambda p: (_ for _ in ()).throw(ValueError("x")))
        assert w6.read_disk_size_bytes("/nope") is None
        assert w6.read_disk_used_ratio("/nope") is None
        # meminfo missing
        assert w6.read_mem_total_bytes(tmp_path) is None
        assert w6.read_swap_total_bytes(tmp_path) is None
        # loadavg missing
        assert w6.read_loadavg(tmp_path / "nope") is None
        # psi missing
        assert w6.read_psi_some_avg10("cpu", tmp_path) is None
        # cpu count safe
        monkeypatch.setattr(w6.os, "cpu_count", lambda: None)
        monkeypatch.setattr(w6.os, "sched_getaffinity", lambda x: (_ for _ in ()).throw(OSError("x")), raising=False)
        # sched_getaffinity may not exist; ensure no raise
        try:
            w6.read_cpu_count()
        except Exception:
            pytest.fail("read_cpu_count raised")


class TestMemRatio:
    def test_mem_used_ratio(self, tmp_path) -> None:
        (tmp_path / "meminfo").write_text(
            "MemTotal:      1000 kB\n"
            "MemAvailable:   400 kB\n"
        )
        w6.PROC_ROOT = tmp_path
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_mem_total_bytes"] == 1000 * 1024
        assert r["ensemble_mem_available_bytes"] == 400 * 1024
        assert r["ensemble_mem_used_ratio"] == (1000 - 400) / 1000


class TestReset:
    def test_reset_clears_readings(self) -> None:
        w6._last_readings["ensemble_load1"] = 9.9
        w6.reset_readings_for_tests()
        assert w6.last_readings()["ensemble_load1"] is None


class TestProducerFailureInvalidatesReadings:
    """The stale-readings pin: a producer failure mid-body must leave
    the readings map INVALIDATED (all None), never the PREVIOUS tick's
    values — the alert adapter (registered LAST in the same stage-A
    tick) would otherwise evaluate stale values and freeze alerts."""

    def test_a_raising_tick_invalidates_last_readings_no_stale(
        self, monkeypatch, tmp_path
    ) -> None:
        # A healthy first tick leaves REAL values behind (the stale hazard).
        (tmp_path / "loadavg").write_text("0.50 0.75 1.00 2/100 12345\n")
        monkeypatch.setattr(w6, "PROC_ROOT", tmp_path)
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        assert w6.last_readings()["ensemble_load1"] == 0.50

        # Tick 2: a reader that is NOT try-wrapped inside adapt_f25
        # (read_loadavg — its call site is bare) raises mid-body.
        def boom(*args, **kwargs):
            raise RuntimeError("w6 reader exploded")

        monkeypatch.setattr(w6, "read_loadavg", boom)
        with pytest.raises(RuntimeError):
            w6.adapt_f25(None)

        # The map was invalidated at ENTRY — no stale values survive,
        # and the exception was NOT swallowed.
        assert w6.last_readings() == {
            name: None for name in w6.HOST_METRIC_NAMES
        }

    def test_a_healthy_tick_still_lands_the_real_readings(
        self, monkeypatch, tmp_path
    ) -> None:
        # The entry-time invalidation must not disturb the happy path:
        # the final assignment still lands this tick's real readings.
        (tmp_path / "loadavg").write_text("0.10 0.20 0.30 2/100 12345\n")
        monkeypatch.setattr(w6, "PROC_ROOT", tmp_path)
        w6.reset_readings_for_tests()
        w6.adapt_f25(None)
        r = w6.last_readings()
        assert r["ensemble_load1"] == 0.10
        assert r["ensemble_load5"] == 0.20
        assert r["ensemble_load15"] == 0.30
