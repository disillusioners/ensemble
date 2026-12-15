"""REGRESSION PIN (fix-round 1, 2026-12-13): the api.py arm-block imports.

THE BREAK THIS PINS: ``daemon/api.py``'s arm block performed
``from daemon.services.disk_watchdog import DiskWatchdogService ...``,
but the package root binds ``DiskWatchdogService`` ONLY under
``TYPE_CHECKING`` — so the import raised ``ImportError`` at runtime,
the fail-soft ``except`` swallowed it, and the watchdog NEVER armed on
any boot. 107 tests stayed green because they import the ``.service``
submodule directly — the exact class of silent break this file forbids.

The contract here is two-sided:

1. The EXACT statements the arm block performs must resolve at runtime
   (this is the test the old break would have red-flagged).
2. The package root must NOT runtime-export ``DiskWatchdogService`` —
   its documented import-safety contract forbids re-exports
   (``.service`` → ``liveness`` → ``checkpoint_metrics`` registers
   metrics at import). If someone "fixes" the break by re-exporting at
   the package root instead of correcting api.py, this pins the refus.
"""

from __future__ import annotations

import importlib


def test_arm_block_imports_resolve_at_runtime():
    """The EXACT import statements the api.py arm block performs must
    all resolve AT RUNTIME (not just under TYPE_CHECKING)."""
    # Verbatim mirrors of the arm block's import block (daemon/api.py,
    # the ``if getattr(app.state, "disk_watchdog_service", None)`` arm
    # arm). Keep byte-equivalent with the block; drift here means the
    # block changed shape and this pin must follow it.
    from daemon.services.disk_watchdog.config import (  # noqa: F401
        resolve_watchdog_config,
    )
    from daemon.services.disk_watchdog.service import (  # noqa: F401
        DiskWatchdogService,
        arm_enabled,
        set_disk_watchdog,
    )

    assert isinstance(DiskWatchdogService, type)
    assert callable(resolve_watchdog_config)
    assert callable(arm_enabled)
    assert callable(set_disk_watchdog)


def test_package_root_does_not_runtime_export_service():
    """The package root must NOT export ``DiskWatchdogService`` at
    runtime — a re-export there would drag ``.service`` → ``liveness``
    → ``checkpoint_metrics`` metric REGISTRATION into every package
    import (the documented no-import-side-effect contract)."""
    pkg = importlib.import_module("daemon.services.disk_watchdog")
    assert not hasattr(pkg, "DiskWatchdogService"), (
        "daemon.services.disk_watchdog.__init__ re-exports "
        "DiskWatchdogService at runtime — this violates the package's "
        "import-safety contract and masks api.py importing the wrong "
        "surface (the fix-round-1 break class)"
    )


def test_api_arm_block_imports_the_service_submodule():
    """Source-level pin: api.py's arm block imports DiskWatchdogService
    from ``daemon.services.disk_watchdog.service`` — never the package
    root. Catches a future merge re-introducing the broken import."""
    from pathlib import Path

    # <repo>/tests/unit/services/disk_watchdog/this file → repo root is
    # parents[4]; the pin must never silently no-op on a wrong cwd.
    repo_root = Path(__file__).resolve().parents[4]
    api_src = repo_root / "daemon" / "api.py"
    assert api_src.exists(), f"api.py not found at {api_src}"
    text = api_src.read_text(encoding="utf-8")
    needle = (
        "from daemon.services.disk_watchdog.service import (\n"
        "                DiskWatchdogService,"
    )
    assert needle in text, (
        "daemon/api.py no longer imports DiskWatchdogService from the "
        ".service submodule — the arm block would ImportError at "
        "runtime (swallowed fail-soft) and the watchdog would never arm"
    )
    # The broken shape must stay gone.
    broken = (
        "from daemon.services.disk_watchdog import (\n"
        "                DiskWatchdogService,"
    )
    assert broken not in text
