"""Whole-daemon negative sweep + D3b precondition leg (z) structural pins.

Group G (plan §10 Phase-3 (g)) — the same-origin asset lane must never
grow a StaticFiles / ``app.mount`` surface:

* NO ``StaticFiles`` anywhere under ``daemon/``;
* NO ``app.mount(...)`` outside the ENUMERATED pre-existing main-app
  sites (``/vscode`` + the two KB MCP mounts in ``daemon/api.py``) —
  any new mount anywhere under ``daemon/`` fails this test.

Group Z — the operator-session bypass (R1, ``resolve_views_session``)
is STRUCTURALLY unreachable on the public-surface SIDECAR origin:

* the sidecar's two modules never wire ``app.state.auth_service`` (the
  bypass's only probe), so ``resolve_views_session`` returns ``None``
  on every sidecar request and the anonymous flow stands;
* the operator session cookie is HOST-ONLY (``set_cookie`` carries no
  ``domain=``), so ``www.ensem.dev``'s cookie is not sent to
  ``view.ensem.dev`` in the first place.

GATING (stated explicitly, per the plan): the FULL leg (z) closure —
including any deploy-time verification of ``FORWARDED_ALLOW_IPS``
(O9/O22) — is operator/host-owned and gates PROMOTE, not this phase;
what is implemented here is the daemon-side half: the structural
proof that the sidecar cannot reach the bypass, plus the behavioral
probes in ``test_live_views_public_lane.py`` (Group O).
"""

from __future__ import annotations

import ast
import pathlib

import pytest

_DAEMON_ROOT = pathlib.Path(__file__).resolve().parents[2] / "daemon"

#: The pre-existing ``app.mount`` sites in the MAIN app factory
#: (``daemon/api.py``): the /vscode proxy mount and the two KB MCP
#: ASGI mounts. They are OUTSIDE the live-views surface and predate
#: this lane — enumerated so a NEW mount can never slip in silently.
_ENUMERATED_MOUNT_PATHS = {"/vscode", "/api/mcp/kb/sse", "/api/mcp/kb"}


def _python_files(root: pathlib.Path):
    return sorted(p for p in root.rglob("*.py"))


class TestNoStaticFiles:
    def test_no_staticfiles_under_daemon(self):
        offenders = []
        for py in _python_files(_DAEMON_ROOT):
            text = py.read_text(encoding="utf-8", errors="replace")
            if "StaticFiles" in text:
                offenders.append(py.relative_to(_DAEMON_ROOT.parent).as_posix())
        assert offenders == [], (
            "StaticFiles appeared under daemon/ — the live-view asset "
            f"lane is FD-read + guard-chained by design: {offenders}"
        )


class TestNoNewMounts:
    def test_no_app_mount_outside_the_enumerated_sites(self):
        """AST scan for ``<anything>.mount(path, ...)`` calls."""
        found: dict[str, set[str]] = {}
        for py in _python_files(_DAEMON_ROOT):
            text = py.read_text(encoding="utf-8", errors="replace")
            try:
                tree = ast.parse(text)
            except SyntaxError:  # pragma: no cover
                continue
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "mount"
                ):
                    path = (
                        ast.get_source_segment(text, node.args[0])
                        if node.args
                        else None
                    )
                    rel = py.relative_to(_DAEMON_ROOT.parent).as_posix()
                    found.setdefault(rel, set()).add(str(path))
        # Only the main app factory may mount, and only the enumerated
        # paths — plus the ProxyMount CALL SITES inside api.py that are
        # not literal string args must be visible in the set.
        assert set(found) <= {"daemon/api.py"}, (
            f"a new app.mount appeared outside the main app factory: {found}"
        )
        literal_mounts = {
            value.strip("'\"") for value in found.get("daemon/api.py", set())
        }
        assert literal_mounts == _ENUMERATED_MOUNT_PATHS, (
            "the main app's mount set changed — adjudicate against "
            f"R-EQUALITY / the live-view lane: {sorted(literal_mounts)}"
        )


class TestSidecarNeverWiresTheSessionVerifier:
    """Leg (z) daemon half — the sidecar cannot reach the R1 bypass."""

    _SIDECAR_MODULES = ("daemon/standalone_public_app.py",
                        "daemon/standalone_public_lifespan.py")

    def test_sidecar_modules_never_reference_auth_service(self):
        for rel in self._SIDECAR_MODULES:
            path = _DAEMON_ROOT.parent / rel
            text = path.read_text(encoding="utf-8", errors="replace")
            assert "auth_service" not in text, (
                f"{rel} references auth_service — the operator-session "
                "bypass would become reachable on the sidecar origin; "
                "leg (z) requires it stays structurally unreachable"
            )

    def test_resolve_views_session_probes_only_auth_service(self):
        """The bypass's ONLY identity source is ``app.state.auth_service``."""
        text = (
            _DAEMON_ROOT / "routers" / "live_views.py"
        ).read_text(encoding="utf-8")
        start = text.index("async def resolve_views_session")
        end = text.index("def _serve_resolved_target")
        body = text[start:end]
        assert 'getattr(request.app.state, "auth_service", None)' in body
        # No second identity source smuggled into the seam.
        assert "live_views_service" not in body

    def test_session_cookie_is_host_only(self):
        """No ``domain=`` on the session cookie ⇒ never sent cross-host."""
        text = (
            _DAEMON_ROOT / "auth" / "cookie.py"
        ).read_text(encoding="utf-8")
        start = text.index("def set_session_cookie")
        end = text.index("def set_csrf_cookie")
        body = text[start:end]
        assert "domain=" not in body, (
            "the session cookie gained a Domain attribute — a "
            "www-set cookie would then travel to view.ensem.dev and "
            "reach the sidecar origin (leg (z))"
        )
        assert 'key=SESSION_COOKIE_NAME' in body
        assert 'path="/"' in body


class TestAssetPin:
    """R-ASSET-PIN — stable entry names, named, no fallback."""

    def test_stable_entry_names_are_entry_js_and_entry_css(self):
        from daemon.services.live_views import QA_APP_STABLE_ENTRY_NAMES

        assert QA_APP_STABLE_ENTRY_NAMES == frozenset(
            {"entry.js", "entry.css"}
        )

    def test_no_release_root_ships_html_into_the_asset_lane(self):
        """The exempt asset root never accepts an html capaable allow-list."""
        from daemon.services.live_views import QA_APP_ASSET_EXTENSIONS

        assert "html" not in QA_APP_ASSET_EXTENSIONS
        assert "htm" not in QA_APP_ASSET_EXTENSIONS
        assert "map" not in QA_APP_ASSET_EXTENSIONS  # O7


class _Cfg:
    """Minimal whole-config shim — both helpers read ``config.live_views``."""

    def __init__(self) -> None:
        from daemon.config import LiveViewsConfig

        self.live_views = LiveViewsConfig()


class TestReportsRootInjectionParity:
    """T5 — the sidecar's reports-injection replica cannot drift.

    ``inject_reports_live_view_root`` exists TWICE (``daemon/api.py`` for
    the main lifespan and ``daemon.services.live_views`` for the
    sidecar). The two must produce a byte-identical ROOT ENTRY from the
    same inputs — a drift here means the same published page resolves
    differently depending on which process serves it.
    """

    def test_both_helpers_produce_the_same_root_entry(self, tmp_path):
        from daemon.api import (
            inject_reports_live_view_root as main_inject,
        )
        from daemon.services.live_views import (
            inject_reports_live_view_root as sidecar_inject,
        )

        main_cfg = _Cfg()
        sidecar_cfg = _Cfg()
        assert main_inject(main_cfg, tmp_path) is True
        assert sidecar_inject(sidecar_cfg, tmp_path) is True
        assert (
            main_cfg.live_views.roots["reports"].model_dump()
            == sidecar_cfg.live_views.roots["reports"].model_dump()
        )

    def test_both_helpers_agree_on_every_degraded_arm(self, tmp_path):
        from daemon.api import (
            inject_reports_live_view_root as main_inject,
        )
        from daemon.config import LiveViewsRootConfig
        from daemon.services.live_views import (
            inject_reports_live_view_root as sidecar_inject,
        )

        assert main_inject(_Cfg(), None) is False
        assert sidecar_inject(_Cfg(), None) is False
        # An operator-declared entry is honoured by BOTH (never
        # overridden).
        for helper in (main_inject, sidecar_inject):
            cfg = _Cfg()
            cfg.live_views.roots["reports"] = LiveViewsRootConfig(
                type="filesystem", path="/operator/reports",
                allowed_extensions=["html"],
            )
            assert helper(cfg, tmp_path) is False
            assert (
                cfg.live_views.roots["reports"].path == "/operator/reports"
            )

    def test_parity_holds_for_a_relative_data_dir(self, tmp_path, monkeypatch):
        from daemon.api import (
            inject_reports_live_view_root as main_inject,
        )
        from daemon.config import LiveViewsConfig
        from daemon.services.live_views import (
            inject_reports_live_view_root as sidecar_inject,
        )

        monkeypatch.chdir(tmp_path)
        main_cfg = _Cfg()
        sidecar_cfg = _Cfg()
        main_inject(main_cfg, "relative-data")
        sidecar_inject(sidecar_cfg, "relative-data")
        assert (
            main_cfg.live_views.roots["reports"].path
            == sidecar_cfg.live_views.roots["reports"].path
        )
        # The LOAD-BEARING .resolve(): a relative data_dir must still
        # produce an ABSOLUTE reports path (the resolver refuses a
        # relative root).
        assert pathlib.Path(
            sidecar_cfg.live_views.roots["reports"].path
        ).is_absolute()


class TestOp2DataDirParity:
    """OP2 — the sidecar refuses to boot on a data-dir disagreement."""

    def test_agreeing_sources_pass(self, tmp_path, monkeypatch):
        from daemon.standalone_public_lifespan import (
            _assert_data_dir_parity,
        )

        monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(tmp_path))
        _assert_data_dir_parity(tmp_path)  # no raise

    def test_relative_spelling_of_the_same_dir_passes(
        self, tmp_path, monkeypatch
    ):
        from daemon.standalone_public_lifespan import (
            _assert_data_dir_parity,
        )

        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("DATA_DIR", ".")
        _assert_data_dir_parity(tmp_path)  # resolves equal — no raise

    def test_disagreement_fails_loud(self, tmp_path, monkeypatch):
        from daemon.standalone_public_lifespan import (
            _assert_data_dir_parity,
        )

        monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(tmp_path / "main-side"))
        with pytest.raises(RuntimeError, match="parity check FAILED"):
            _assert_data_dir_parity(tmp_path / "sidecar-side")

    def test_absent_env_is_vacuous(self, tmp_path, monkeypatch):
        from daemon.standalone_public_lifespan import (
            _assert_data_dir_parity,
        )

        monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
        monkeypatch.delenv("DATA_DIR", raising=False)
        _assert_data_dir_parity(tmp_path)  # no raise
