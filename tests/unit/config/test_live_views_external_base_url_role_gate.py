"""D1b unit tests — the PER-PROCESS PUBLIC ORIGIN resolution
(``live_views.external_base_url``, qna-angular-spa).

THE CONTRACT (plan.md §3.5 D1b = CO; decisions.md D1b; the
``trusted_front`` precedent at ``daemon/config.py``):

* **ENV WINS; the yaml stays the SHARED DEFAULT** — the
  ``trusted_front`` shape (RESOLVE, then INJECT), NOT the bind-key
  env-only shape (which applies to both processes and would strip the
  main's ``www``).
* **ROLE-GATED on the ENV-RESOLVED role** — the carve-out arms ONLY
  when the process's own role env (``ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE``,
  exact bytes = ``public-surface`` via the boot dispatch) says this IS
  the public surface. The gate NEVER consults
  ``config.live_views.standalone_role``: the yaml is copied wholesale
  into init kwargs and ``standalone_role`` is never popped (only
  ``standalone_role_yaml`` is), so a forged yaml role must not arm it.
* **Negatives pinned** (plan §3.5 probe set):
  - env present + role absent ⇒ the yaml value stands (main unchanged);
  - yaml ``standalone_role`` forged + a main env ⇒ main unchanged;
  - a padded / case-folded role env does NOT arm (the dispatch's
    exact-env rule).
* **Malformed tiers (F-2):** in the ARMED branch a malformed ENV value
  RAISES (fail-loud, mirroring the malformed YAML value — a silent
  fallback to the ``www`` default is indistinguishable from "the
  wrapper never landed at all"); the EMPTY env stays SILENT (the
  legitimate "not armed" case), and a malformed ENV value in a
  NOT-armed process is IGNORED (the carve-out adds no new main-side
  failure mode).

HTTP-layer probes (passcode POST 303/403, CSP, boot line) live in
``tests/unit/routers/test_live_views_origin_role_gate.py``.

Test env: ``uv`` not on PATH; the convention is
``/home/nea/ensemble-src/.venv/bin/python -m pytest`` from the
worktree. Every pytest invocation is outer-``timeout``-capped (the
anti-hang rule).
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from daemon.config import (
    ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL,
    _external_base_url_role_gate_armed,
    _resolve_live_views_external_base_url,
    load_config,
)

_STANDALONE_ROLE_ENV = "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"

#: The sidecar's public origin and the main's shared default — the two
#: values every disagreement probe names BOTH of.
_VIEW_BASE = "https://view.ensem.dev"
_WWW_BASE = "https://www.ensem.dev"


# ─────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────


def _write_yaml(tmp_path: Path, live_views_block: str) -> Path:
    """A minimal loadable yaml carrying a ``live_views`` block.

    A comment-only file parses to None and ``load_config`` rejects it
    as empty by design — the ``queue:`` key keeps the document
    non-empty (the service-tool fixture idiom).
    """
    path = tmp_path / "config.yaml"
    path.write_text(
        "queue:\n  discard_on_startup: false\n" + live_views_block,
        encoding="utf-8",
    )
    return path


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scrub BOTH D1b env vars (the exact per-variable discipline)."""
    monkeypatch.delenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, raising=False)
    monkeypatch.delenv(_STANDALONE_ROLE_ENV, raising=False)


@pytest.fixture(autouse=True)
def _scrub_d1b_env(monkeypatch: pytest.MonkeyPatch):
    """Every test in this file starts from a scrubbed D1b env tier."""
    _clear_env(monkeypatch)
    yield
    _clear_env(monkeypatch)


# ─────────────────────────────────────────────────────────────────
# The pure resolver — the trusted_front shape
# ─────────────────────────────────────────────────────────────────


class TestExternalBaseUrlResolverPure:
    """``_resolve_live_views_external_base_url`` — env wins, yaml default."""

    def test_env_wins_over_yaml(self):
        result = _resolve_live_views_external_base_url(_VIEW_BASE, _WWW_BASE)
        assert result.value == _VIEW_BASE
        assert result.source == "env"
        assert result.env_raw == _VIEW_BASE
        assert result.yaml_raw == _WWW_BASE
        assert not result.env_malformed
        assert not result.yaml_malformed

    def test_yaml_used_when_env_silent(self):
        result = _resolve_live_views_external_base_url(None, _WWW_BASE)
        assert result.value == _WWW_BASE
        assert result.source == "yaml"

    def test_both_silent_resolves_default_none(self):
        result = _resolve_live_views_external_base_url(None, None)
        assert result.value is None
        assert result.source == "default"

    def test_empty_env_normalizes_to_unset(self):
        # The ``_clean_env_value`` contract: a bare ``KEY=`` line in
        # .env reaches the resolver as the empty string.
        result = _resolve_live_views_external_base_url("", _WWW_BASE)
        assert result.value == _WWW_BASE
        assert result.source == "yaml"

    def test_both_normalized_before_comparison(self):
        # Trailing slash + scheme case are the SAME value — no
        # disagreement is invented for spelling.
        result = _resolve_live_views_external_base_url(
            "HTTPS://View.Ensem.Dev/", "https://view.ensem.dev"
        )
        assert result.value == "https://View.Ensem.Dev"
        assert result.source == "env"

    def test_malformed_env_is_ignored_and_flagged(self):
        result = _resolve_live_views_external_base_url(
            "ftp://nope.example", _WWW_BASE
        )
        assert result.value == _WWW_BASE
        assert result.source == "yaml"
        assert result.env_malformed is True
        assert result.env_raw == "ftp://nope.example"

    def test_malformed_env_with_no_yaml_is_default(self):
        result = _resolve_live_views_external_base_url("not a url", None)
        assert result.value is None
        assert result.source == "default"
        assert result.env_malformed is True

    def test_malformed_yaml_is_flagged(self):
        result = _resolve_live_views_external_base_url(
            None, "https://host.example/too/deep"
        )
        assert result.yaml_malformed is True
        assert result.value is None

    def test_env_with_path_or_userinfo_is_malformed(self):
        result = _resolve_live_views_external_base_url(
            "https://attacker@example.com", _WWW_BASE
        )
        assert result.env_malformed is True
        assert result.value == _WWW_BASE


# ─────────────────────────────────────────────────────────────────
# The role gate — PURE, injected raw role (no os.environ)
# ─────────────────────────────────────────────────────────────────


class TestExternalBaseUrlRoleGatePure:
    """``_external_base_url_role_gate_armed`` — the exact-env dispatch."""

    def test_exact_public_role_arms(self):
        assert _external_base_url_role_gate_armed("public-surface") is True

    def test_absent_role_does_not_arm(self):
        assert _external_base_url_role_gate_armed(None) is False

    def test_main_fenced_role_does_not_arm(self):
        assert _external_base_url_role_gate_armed("main-fenced") is False

    def test_padded_role_does_not_arm(self):
        # The dispatch's EXACT-env rule (F-9): the raw bytes must equal
        # the marker — the same rule the wrapper's role guard applies,
        # so the daemon and the wrapper can never disagree.
        assert _external_base_url_role_gate_armed(" public-surface ") is False

    def test_case_folded_role_does_not_arm(self):
        assert _external_base_url_role_gate_armed("PUBLIC-SURFACE") is False

    def test_unknown_role_does_not_arm(self):
        assert _external_base_url_role_gate_armed("role-of-the-day") is False

    def test_empty_role_does_not_arm(self):
        assert _external_base_url_role_gate_armed("") is False

    def test_the_gate_takes_no_yaml(self):
        """The gate's signature has no yaml parameter to consult.

        A forged ``standalone_role`` reaches the gate only through
        ``os.environ`` — which the yaml can never write. The pure
        function's PARAMETER LIST is the structural proof.
        """
        import inspect

        params = inspect.signature(
            _external_base_url_role_gate_armed
        ).parameters
        assert list(params) == ["env_role_raw"]


# ─────────────────────────────────────────────────────────────────
# load_config integration — the armed (sidecar) branch
# ─────────────────────────────────────────────────────────────────


class TestLoadConfigArmedBranch:
    """The sidecar resolution: role env + env var ⇒ env wins, injected."""

    def test_sidecar_env_wins_over_yaml_with_loud_disagreement(
        self, tmp_path, monkeypatch, caplog
    ):
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        with caplog.at_level(logging.INFO, logger="daemon.config"):
            cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _VIEW_BASE
        # The disagreement line names BOTH values (plan §3.5).
        disagreements = [
            r.getMessage()
            for r in caplog.records
            if "DISAGREEMENT" in r.getMessage()
            and "external_base_url" in r.getMessage()
        ]
        assert disagreements, (
            "the two-tier disagreement was not reported: "
            f"{[r.getMessage() for r in caplog.records]!r}"
        )
        assert _VIEW_BASE in disagreements[0]
        assert _WWW_BASE in disagreements[0]

    def test_sidecar_env_only_when_yaml_silent(
        self, tmp_path, monkeypatch
    ):
        path = _write_yaml(tmp_path, "live_views:\n  enabled: true\n")
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _VIEW_BASE

    def test_sidecar_yaml_default_when_env_silent(
        self, tmp_path, monkeypatch
    ):
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_sidecar_both_silent_resolves_none(self, tmp_path, monkeypatch):
        path = _write_yaml(tmp_path, "live_views:\n  enabled: true\n")
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url is None

    def test_sidecar_resolution_is_injected_over_the_yaml_tier(
        self, tmp_path, monkeypatch
    ):
        """RESOLVE, then INJECT: the resolved value is popped into the
        init kwargs, so the yaml key cannot re-bind after the fact.

        The yaml carries a value the env contradicts; if the yaml tier
        were NOT popped, pydantic's init-kwarg priority would keep
        ``www`` and this test fails.
        """
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _VIEW_BASE
        # The injected value is the NORMALIZED form (the service's own
        # normalization), not the raw env bytes.
        monkeypatch.setenv(
            ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL,
            _VIEW_BASE + "/",
        )
        cfg2 = load_config(str(path))
        assert cfg2.live_views.external_base_url == _VIEW_BASE

    def test_sidecar_boot_info_line_names_the_value_and_source(
        self, tmp_path, monkeypatch, caplog
    ):
        path = _write_yaml(tmp_path, "live_views:\n  enabled: true\n")
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        with caplog.at_level(logging.INFO, logger="daemon.config"):
            load_config(str(path))
        lines = [
            r.getMessage()
            for r in caplog.records
            if "external_base_url" in r.getMessage()
            and "role_gate=armed" in r.getMessage()
        ]
        assert lines, "the armed-branch INFO line did not fire"
        assert _VIEW_BASE in lines[0]
        assert "source=env" in lines[0]

    def test_sidecar_malformed_env_raises_naming_the_variable(
        self, tmp_path, monkeypatch
    ):
        """F-2: a malformed ARMED-sidecar env value is a CONFIG ERROR.

        The old behaviour (a WARNING + the ``www`` default) was SILENT
        in the one way that hurts: its end state is indistinguishable
        from "the wrapper never landed at all" (a 403 storm that reads
        as an attack). The armed branch now RAISES — mirroring the yaml
        tier, which has always raised there.
        """
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(
            ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, "ftp://nope.example"
        )
        with pytest.raises(ValueError) as excinfo:
            load_config(str(path))
        message = str(excinfo.value)
        # The VARIABLE is named ...
        assert ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL in message
        # ... and the RAW VALUE IS NOT echoed: an operator-set env value
        # can carry secret-shaped text.
        assert "ftp://nope.example" not in message

    def test_sidecar_empty_env_stays_silent(
        self, tmp_path, monkeypatch
    ):
        """F-2: the EMPTY env is the legitimate "not armed" case.

        An empty env value is NOT a malformed value (the
        ``_clean_env_value`` contract: a bare ``KEY=`` line normalizes
        to UNSET) — it must never raise.
        """
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, "")
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_sidecar_malformed_yaml_raises_naming_the_value(
        self, tmp_path, monkeypatch
    ):
        path = _write_yaml(
            tmp_path,
            "live_views:\n  external_base_url: 'https://host/deep/path'\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        with pytest.raises(ValueError) as excinfo:
            load_config(str(path))
        assert "external_base_url" in str(excinfo.value)
        assert "https://host/deep/path" in str(excinfo.value)


# ─────────────────────────────────────────────────────────────────
# load_config integration — the NOT-armed branch (the negatives)
# ─────────────────────────────────────────────────────────────────


class TestLoadConfigNotArmedBranch:
    """The main / neutral process: the yaml tier stands untouched."""

    def test_env_present_role_absent_yields_the_yaml_value(
        self, tmp_path, monkeypatch
    ):
        """NEGATIVE 1 (plan §3.5): env present + role absent ⇒ yaml."""
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_forged_yaml_role_never_arms_the_gate(
        self, tmp_path, monkeypatch
    ):
        """NEGATIVE 2 (plan §3.5): yaml ``standalone_role`` forged + a
        main env ⇒ main unchanged — the gate does not consult the yaml
        role."""
        path = _write_yaml(
            tmp_path,
            "live_views:\n"
            f"  external_base_url: {_WWW_BASE}\n"
            "  standalone_role: public-surface\n",
        )
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_forged_yaml_role_with_no_env_keeps_the_yaml_value(
        self, tmp_path
    ):
        path = _write_yaml(
            tmp_path,
            "live_views:\n"
            f"  external_base_url: {_WWW_BASE}\n"
            "  standalone_role: public-surface\n",
        )
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_padded_role_env_does_not_arm(self, tmp_path, monkeypatch):
        """The dispatch's exact-env rule holds at the load_config tier."""
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, " PUBLIC-SURFACE ")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_main_fenced_role_env_does_not_arm(self, tmp_path, monkeypatch):
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "main-fenced")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE

    def test_not_armed_branch_logs_the_gate_state(
        self, tmp_path, monkeypatch, caplog
    ):
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        with caplog.at_level(logging.INFO, logger="daemon.config"):
            load_config(str(path))
        lines = [
            r.getMessage()
            for r in caplog.records
            if "not armed" in r.getMessage()
        ]
        assert lines, "the not-armed INFO line did not fire"

    def test_malformed_yaml_in_a_main_process_is_not_a_new_failure(
        self, tmp_path
    ):
        """The fail-loud yaml raise belongs to the ARMED branch only.

        A main process (gate off) with a yaml value the service would
        refuse keeps today's behavior — the value rides the init
        kwargs to pydantic, whose own validation governs. This test
        pins that the carve-out adds NO new main-side failure mode.
        """
        path = _write_yaml(
            tmp_path,
            "live_views:\n  external_base_url: 'not-a-url'\n",
        )
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == "not-a-url"

    def test_malformed_env_in_a_main_process_is_ignored(
        self, tmp_path, monkeypatch
    ):
        """F-2: the malformed-env raise belongs to the ARMED branch only.

        A main process (gate off) with a malformed sidecar env value
        keeps today's behavior — the yaml tier stands untouched and the
        boot does not fail. The carve-out adds NO new main-side failure
        mode (the env tier is not even consulted when the gate is off).
        """
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(
            ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, "ftp://nope.example"
        )
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE


# ─────────────────────────────────────────────────────────────────
# The mint origin — view_link's host on BOTH processes (F5, round 3)
# ─────────────────────────────────────────────────────────────────


class TestMainViewLinkMintHost:
    """The plan §3.5 main-regression leg the probe set names explicitly:
    **main ``view_link`` host = www** — the D1b carve-out must not strip
    the main's MINT origin.

    These probes close the loop the pure-resolution tests cannot: the
    config resolution flows through a REAL ``load_config`` into a REAL
    ``LiveViewsService`` whose ``build_public_url`` (the URL builder
    ``view_link`` mints with, ``daemon/tools/live_views.py``) resolves
    its base from ``config.live_views.external_base_url`` (tier 1 of
    ``BaseURLResolver.resolve``). The sidecar mirror proves the
    carve-out's purpose: the mint origin follows the PER-PROCESS
    resolution — www on the main, view.ensem.dev on the sidecar.
    """

    _REPORTS_ROOT = "reports"
    _REL = "qa/interactive.html"

    def _service_from(self, cfg, tmp_path) -> "LiveViewsService":
        """A service over a load_config-resolved config, with the
        ``reports`` root injected the way the lifespan injects it
        (``inject_reports_live_view_root``) — the seed roots alone do
        not carry ``reports``. The path is the test's own tmp dir (the
        house fence: a fixture never resolves a live-shaped path; this
        probe never reads the root's bytes — the SUBJECT is the minted
        URL's base, not the root's content)."""
        from daemon.config import LiveViewsRootConfig
        from daemon.services.live_views import LiveViewsService

        reports_dir = tmp_path / "reports-injected"
        reports_dir.mkdir(parents=True, exist_ok=True)
        cfg.live_views.roots[self._REPORTS_ROOT] = LiveViewsRootConfig(
            type="filesystem",
            path=str(reports_dir),
            allowed_extensions=["html"],
        )
        return LiveViewsService(config=cfg.live_views)

    def test_main_mints_www_even_with_a_sidecar_env_present(
        self, tmp_path, monkeypatch
    ):
        """NEGATIVE 1 end-to-end (plan §3.5): env present + role absent
        ⇒ the yaml value stands ⇒ ``view_link``'s host is www."""
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        # The sidecar's value rides the MAIN's environment (the exact
        # accidental-overlap shape D1b exists to keep inert).
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _WWW_BASE
        service = self._service_from(cfg, tmp_path)
        url = service.build_public_url(self._REPORTS_ROOT, self._REL)
        assert url is not None
        assert url.startswith(f"{_WWW_BASE}/views/public/"), url
        assert _VIEW_BASE not in url, (
            "the MAIN minted a view.ensem.dev URL — the D1b carve-out "
            f"stripped the main's mint origin: {url!r}"
        )

    def test_sidecar_mints_the_declared_view_base(
        self, tmp_path, monkeypatch
    ):
        """The positive mirror: role env + sidecar env ⇒ the mint origin
        is the declared view.ensem.dev (the carve-out DRIVES the mint)."""
        path = _write_yaml(
            tmp_path,
            f"live_views:\n  external_base_url: {_WWW_BASE}\n",
        )
        monkeypatch.setenv(_STANDALONE_ROLE_ENV, "public-surface")
        monkeypatch.setenv(ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE)
        cfg = load_config(str(path))
        assert cfg.live_views.external_base_url == _VIEW_BASE
        service = self._service_from(cfg, tmp_path)
        url = service.build_public_url(self._REPORTS_ROOT, self._REL)
        assert url is not None
        assert url.startswith(f"{_VIEW_BASE}/views/public/"), url
        assert _WWW_BASE not in url


# ─────────────────────────────────────────────────────────────────
# The env var name is derived, not hand-written
# ─────────────────────────────────────────────────────────────────


class TestEnvVarNameContract:
    """The D1b env var name matches the pydantic env prefix + field."""

    def test_env_var_name_is_prefix_plus_field(self, monkeypatch):
        from daemon.config import LiveViewsConfig

        # ``model_config`` on pydantic-settings v2 is a dict; the env
        # binding is CASE-INSENSITIVE by default (``case_sensitive``
        # unset), so the UPPER-SNAKE constant binds the flat field —
        # the same derivation every sibling constant
        # (``ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST`` et al.) uses.
        prefix = LiveViewsConfig.model_config.get("env_prefix")
        assert prefix == "ENSEMBLE_LIVE_VIEWS_"
        assert ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL == (
            "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL"
        )
        # The binding is real, not nominal (F-6: the prior final assert
        # passed the value IN as an init kwarg and asserted the same
        # value back — vacuous, it could not fail). Here the value
        # reaches the field through the ENVIRONMENT ALONE: the
        # constructor is called with NO init kwarg, so the env binding
        # is the only way the field can carry the value.
        monkeypatch.setenv(
            ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL, _VIEW_BASE
        )
        cfg = LiveViewsConfig()
        assert cfg.external_base_url == _VIEW_BASE
