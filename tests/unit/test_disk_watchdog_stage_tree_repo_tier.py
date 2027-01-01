"""THE STAGE-TREE CENSUS' REPO-TIER RESOLUTION ORDER — behavioural pins.

WHAT THIS FILE PINS (re-derived by SYMBOL NAME, never by line number)
=====================================================================
``daemon/services/disk_watchdog/service.py::DiskWatchdogService._stage_tree_census``
resolves the census' ROOT through exactly THREE tiers, in this order:

1. THE MANAGED KEY ``limits.disk_watchdog_stage_tree_repo`` — resolved at
   ARM time into ``WatchdogConfig.stage_tree_repo``
   (``daemon/services/disk_watchdog/config.py::resolve_watchdog_config``,
   the resolved key list ``config.py::KEYS``).  When it is set the census
   runs on THAT root and the env tier is NEVER consulted — THE MANAGED
   KEY WINS.
2. THE EXPLICIT env tier ``ENSEMBLE_STAGE_TREE_REPO`` — consulted ONLY
   when the managed key is unset.  It is an EXPLICIT operator setting,
   not an implicit repo: the census module's own ``.git`` cwd walk-up
   (``stage_tree_census.py::_resolve_root``) stays UNREACHABLE through
   the service path, because the service always passes ``repo_root=``
   explicitly.
3. DISABLED — nothing is counted, ``enabled`` is False, and the error
   names ``stage-tree-repo-unset``.

THE PINS ASSERT ON THE CENSUS RESULT — the class MEMBERS the census
actually enumerated (the worktree paths it read) plus the ``enabled``
flag — NEVER on the source text.  Each pin can therefore FAIL: the two
mutants that break the order (delete the env fallback; invert the order
so the env wins) turn one of them RED.

A FOURTH pin (d) guards the IMPLICIT-REPO LEG: the census module's own
``.git`` cwd walk-up (``stage_tree_census.py::_resolve_root``) must stay
UNREACHABLE through the service path, because the service always passes
``repo_root=`` explicitly — an unset key is not a licence to census
whatever the cwd holds.

THE DB TIER STAYS LOCKED
========================
``limits.disk_watchdog_stage_tree_repo`` remains SYSTEM-LOCKED
(``daemon/services/system_locked_settings.py::SYSTEM_LOCKED_KEYS`` /
``::is_locked``): the env tier is the ONLY operator lever.  Unlocking the
DB tier would be the SAME defect in a different hat — a second source of
truth — so the lock is pinned here too.

HERMETICITY
===========
No DB write, no network, and NO live-shaped path: every root handed to
the census is a SYNTHETIC git repo under pytest's ``tmp_path``, each with
its own registered DETACHED worktree carrying BOTH build-provenance
sidecars (``stage_tree_census.py::SIDECARS``).  The operator's real root
(``/home/nea/ensemble-src``) is NEVER written here and never passed to the
census.  The synthetic roots A and B carry DIFFERENT members, so the
member paths prove WHICH root the census read.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

from daemon.services.disk_watchdog.config import WatchdogConfig
from daemon.services.disk_watchdog.service import DiskWatchdogService

#: THE REPO ROOT of the tree under test (the worktree pytest runs in).
REPO_ROOT = Path(__file__).resolve().parents[2]

#: THE CLASS PREDICATE — a stage tree is a DETACHED worktree carrying
#: BOTH build-provenance sidecars
#: (``daemon/services/disk_watchdog/stage_tree_census.py::SIDECARS``).
BE_SIDECAR = "dist/ensemble-prod.build-provenance.json"
FE_SIDECAR = "frontend/dist/frontend/browser/index.html.build-provenance.json"

#: THE MANAGED KEY (tier 1) and the EXPLICIT env tier (tier 2).
MANAGED_KEY = "limits.disk_watchdog_stage_tree_repo"
ENV_TIER = "ENSEMBLE_STAGE_TREE_REPO"


# ── the engine (the house pattern: a fresh in-memory SQLite) ─────────────


@pytest.fixture()
def engine():
    """One fresh in-memory SQLite engine per test with the needed tables."""
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.message_queue.models import (  # noqa: F401
        MessageQueue,
    )
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(eng)
    return eng


# ── the service under test ───────────────────────────────────────────────


def _cfg(**overrides) -> WatchdogConfig:
    """The arm-time config snapshot (the managed key's resolved value)."""
    base = dict(
        mount="/",
        cap_ratio=0.91,
        caution_bytes=100,
        relay_ratio=0.95,
        sample_interval_s=60,
        sustain_s=300,
        valid=True,
        invalid_reason="",
    )
    base.update(overrides)
    return WatchdogConfig(**base)


def _service(engine, *, stage_tree_repo: str) -> DiskWatchdogService:
    """The REAL service, carrying the managed key's resolved value.

    ``stage_tree_repo`` IS the managed key's value as it arrives at the
    service (``WatchdogConfig.stage_tree_repo``, filled by
    ``config.py::resolve_watchdog_config``).  The census path this file
    pins touches no database row, no job queue and no alerter (no error
    path is reachable in the pinned states), so the service is built with
    its real collaborators over an in-memory engine.
    """
    return DiskWatchdogService(
        manager=None,
        engine=engine,
        config=_cfg(stage_tree_repo=stage_tree_repo),
        ensure_backstop=False,
        skill_head_guard_required=False,
    )


# ── the synthetic fixtures (NEVER a live-shaped path) ────────────────────


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _make_repo(base: Path, name: str) -> Path:
    """A SYNTHETIC git repo under ``tmp_path`` (never a live install)."""
    repo = base / name
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "README").write_text(f"fixture {name}\n")
    _git(repo, "add", "README")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _add_stage_tree(repo: Path, name: str) -> Path:
    """A DETACHED worktree of ``repo`` carrying BOTH build-provenance
    sidecars — a MEMBER of the census' class (content-defined: the NAME
    is a hint, the sidecars are the definition)."""
    path = repo.parent / name
    _git(repo, "worktree", "add", "-q", "--detach", str(path), "HEAD")
    for rel in (BE_SIDECAR, FE_SIDECAR):
        target = path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}\n")
    return path


def _member_paths(res) -> set[str]:
    """The class members the census ACTUALLY enumerated (the paths it read)."""
    return {os.path.realpath(m.path) for m in res.members}


def _assert_only_synthetic(paths: set[str], base: Path) -> None:
    """The census read NOTHING outside the synthetic fixture roots."""
    root = os.path.realpath(str(base))
    for p in sorted(paths):
        assert p.startswith(root), (
            f"a NON-synthetic root was read: {p} (the fixture roots live "
            f"under {root})"
        )


# ── (a) THE MANAGED KEY WINS ─────────────────────────────────────────────


def test_managed_key_wins_over_the_env_tier(tmp_path, engine, monkeypatch):
    """(a) managed key = repo A AND ``ENSEMBLE_STAGE_TREE_REPO`` = repo B
    => the census reads REPO A (the managed key wins; the env tier is
    never consulted).

    A carries ONE stage-tree member, B carries TWO — so the member paths
    prove which root was read.  The env tier pointing at B is the ONLY
    way to tell the tiers apart.
    """
    repo_a = _make_repo(tmp_path, "repo-a")
    repo_b = _make_repo(tmp_path, "repo-b")
    a_member = _add_stage_tree(repo_a, "wt-repo-a-1")
    b_member_1 = _add_stage_tree(repo_b, "wt-repo-b-1")
    b_member_2 = _add_stage_tree(repo_b, "wt-repo-b-2")

    monkeypatch.setenv(ENV_TIER, str(repo_b))
    svc = _service(engine, stage_tree_repo=str(repo_a))
    res = svc._stage_tree_census()

    assert res.enabled is True, "the census did not run at all"
    assert res.error is None, f"the census failed: {res.error}"
    paths = _member_paths(res)
    _assert_only_synthetic(paths, tmp_path)
    assert paths == {os.path.realpath(a_member)}, (
        "the census did NOT read the managed-key root: it read "
        f"{sorted(paths)} — the managed key must WIN over the env tier"
    )
    assert os.path.realpath(b_member_1) not in paths
    assert os.path.realpath(b_member_2) not in paths


# ── (b) THE ENV TIER ─────────────────────────────────────────────────────


def test_env_tier_enables_the_census_when_the_managed_key_is_unset(
    tmp_path, engine, monkeypatch
):
    """(b) managed key UNSET AND ``ENSEMBLE_STAGE_TREE_REPO`` = repo B =>
    the census is ENABLED and reads REPO B (the explicit env tier is the
    operator's lever when the managed key is unset).

    The pin is on the RESULT — the members the census enumerated are
    repo B's TWO stage trees.  A census that stayed DISABLED (or that
    read some other root) enumerates nothing and fails this pin.
    """
    repo_b = _make_repo(tmp_path, "repo-b")
    b_member_1 = _add_stage_tree(repo_b, "wt-repo-b-1")
    b_member_2 = _add_stage_tree(repo_b, "wt-repo-b-2")

    monkeypatch.setenv(ENV_TIER, str(repo_b))
    svc = _service(engine, stage_tree_repo="")
    res = svc._stage_tree_census()

    assert res.enabled is True, (
        "the census stayed DISABLED with the explicit env tier set"
    )
    assert res.error is None, f"the census failed: {res.error}"
    paths = _member_paths(res)
    _assert_only_synthetic(paths, tmp_path)
    assert paths == {os.path.realpath(b_member_1), os.path.realpath(b_member_2)}, (
        "the census did NOT read the env-tier root: it read "
        f"{sorted(paths)}"
    )


# ── (c) BOTH UNSET => DISABLED ───────────────────────────────────────────


def test_both_tiers_unset_disables_the_census(engine, monkeypatch):
    """(c) managed key UNSET AND ``ENSEMBLE_STAGE_TREE_REPO`` UNSET =>
    the census is DISABLED: ``enabled`` is False, nothing is counted,
    nothing is enumerated, and the error names ``stage-tree-repo-unset``
    (the default is INERT and never silent).
    """
    monkeypatch.delenv(ENV_TIER, raising=False)
    svc = _service(engine, stage_tree_repo="")
    res = svc._stage_tree_census()

    assert res.enabled is False, "the census was NOT disabled"
    assert res.count == 0
    assert res.members == ()
    assert "stage-tree-repo-unset" in str(res.error or ""), (
        f"the error does not name the unset repo: {res.error!r}"
    )


# ── (d) the census is NEVER pointed at an implicit repo ───────────────────


def test_the_service_path_never_walks_up_to_the_cwd(
    tmp_path, engine, monkeypatch
):
    """(d) THE IMPLICIT REPO LEG IS DEAD THROUGH THE SERVICE PATH.

    The census module's own resolver (``stage_tree_census.py::_resolve_root``)
    can walk UP from the cwd to a ``.git`` — that leg must stay
    UNREACHABLE here, because the service always passes ``repo_root=``
    explicitly.  The cwd is a synthetic repo carrying its own stage-tree
    member; the managed key names a DIFFERENT synthetic repo; the census
    must read the MANAGED root and never the cwd's.
    """
    cwd_repo = _make_repo(tmp_path, "repo-cwd")
    cwd_member = _add_stage_tree(cwd_repo, "wt-repo-cwd-1")
    managed_repo = _make_repo(tmp_path, "repo-managed")
    managed_member = _add_stage_tree(managed_repo, "wt-repo-managed-1")

    monkeypatch.delenv(ENV_TIER, raising=False)
    monkeypatch.chdir(cwd_repo)
    svc = _service(engine, stage_tree_repo=str(managed_repo))
    res = svc._stage_tree_census()

    assert res.enabled is True
    assert res.error is None, f"the census failed: {res.error}"
    paths = _member_paths(res)
    _assert_only_synthetic(paths, tmp_path)
    assert paths == {os.path.realpath(managed_member)}, (
        "the census did NOT read the managed-key root: it read "
        f"{sorted(paths)} — the cwd walk-up must stay DEAD on this path"
    )
    assert os.path.realpath(cwd_member) not in paths


# ── the tier NAMES (the two tiers are the ones that exist) ───────────────


def test_the_managed_key_is_the_arm_time_resolved_tier():
    """Tier 1 IS the managed key — it is in the arm-time resolution list
    and it lands on ``WatchdogConfig.stage_tree_repo`` (the field the
    census reads)."""
    from daemon.services.disk_watchdog import config as wd_config

    assert MANAGED_KEY in wd_config.KEYS
    cfg = _cfg(stage_tree_repo="/synthetic/root")
    assert cfg.stage_tree_repo == "/synthetic/root"
    assert cfg.as_dict()["stage_tree_repo"] == "/synthetic/root"


def test_the_db_tier_stays_system_locked():
    """The env tier is the ONLY operator lever: the managed key is still
    SYSTEM-LOCKED, so the DB tier cannot become a second source of
    truth."""
    from daemon.services import system_locked_settings as sls

    assert sls.is_locked(MANAGED_KEY) is True


def test_the_class_sidecars_are_the_documented_pair():
    """The census' class predicate is the documented sidecar pair."""
    from daemon.services.disk_watchdog import stage_tree_census as census_mod

    assert census_mod.SIDECARS == (BE_SIDECAR, FE_SIDECAR)


# ── the DOC surface (the doc IS the artifact here) ───────────────────────


def _stage_tree_block(text: str) -> str:
    """The ``.env.prod.example`` block that documents the env tier."""
    lines = text.splitlines()
    hits = [i for i, line in enumerate(lines) if ENV_TIER in line]
    assert hits, f"{ENV_TIER} is not documented in .env.prod.example"
    first = hits[0]
    start = first
    while start > 0 and lines[start - 1].startswith("#"):
        start -= 1
    end = first
    while end + 1 < len(lines) and lines[end + 1].startswith("#"):
        end += 1
    return "\n".join(lines[start : end + 1])


def test_env_prod_example_says_restart_and_names_both_load_sites():
    """The operator-facing doc says RESTART and names BOTH load sites
    (the service launcher ``launcher.sh`` and the frozen-binary entry
    point ``run_app.py``) — and NEVER says "loaded exactly once at
    boot"."""
    text = (REPO_ROOT / ".env.prod.example").read_text(encoding="utf-8")
    block = _stage_tree_block(text)

    assert ENV_TIER in block
    assert MANAGED_KEY in block, "the doc does not name the managed key"
    assert "restart the daemon" in block.lower(), (
        "the doc does not say the daemon must be RESTARTED"
    )
    assert "launcher.sh" in block, "the doc does not name the launcher load site"
    assert "run_app.py" in block, (
        "the doc does not name the frozen-binary load site"
    )
    assert "loaded exactly once at boot" not in text.lower()


def test_the_empress_advisory_says_restart_the_daemon():
    """The Empress' advisory text (the allow-listed env key she may
    change) says "restart the daemon" — the env tier is read at USE
    time, so a restart is what activates it."""
    from daemon.services import empress_lovely_care as elc

    assert ENV_TIER in elc.ENV_ALLOWLIST
    advisory = elc.render_on_text()
    assert "restart the daemon" in advisory.lower(), (
        "the Empress' advisory does not say to restart the daemon"
    )
