"""Root conftest: pin the pytest basetemp under a per-worktree scratch root.

Every pytest session in this repo used to mint ``/tmp/pytest-of-<user>/pytest-N``
numbered roots (one per run, pruned only by pytest's own 3-keep retention).
This conftest pins each session's basetemp to a fresh, unique directory under
a scratch root that lives NEXT TO THIS FILE, so numbered roots are never minted
here at all.

Mechanics (verified on pytest 9.0.2 / pytest-xdist 3.8.0):

* ``_pytest/tmpdir.py`` ``TempPathFactory.getbasetemp()``: when a basetemp was
  GIVEN (``config.option.basetemp``), it is ``rm_rf``-ed and re-created
  directly — ``make_numbered_dir_with_cleanup`` is NOT called. The numbered
  ``pytest-of-<user>/pytest-N`` minting happens ONLY on the unset path
  (``PYTEST_DEBUG_TEMPROOT`` or ``tempfile.gettempdir()``). Pinning
  ``config.option.basetemp`` therefore suppresses numbered roots entirely.
* Conftest hooks are registered after builtin plugins, and pluggy calls
  ``pytest_configure`` hooks LIFO — so this hook runs BEFORE the tmpdir
  plugin's ``pytest_configure`` (which is where ``config._tmp_path_factory``
  is created from ``config.option.basetemp``). At the time this hook runs the
  factory does not exist yet; setting the option here is what the factory
  then reads (tmpdir.py ``TempPathFactory.from_config``).
* xdist: the controller-side ``workermanage.py`` (~line 340) passes
  ``str(getbasetemp() / "popen-gwN")`` to each worker, and the worker-side
  ``remote.py`` ``setup_config`` (~line 400) sets ``config.option.basetemp``
  to it before ``pytest_cmdline_main`` runs — with ``config.workerinput`` set
  at the same point. So workers inherit a basetemp and the hooks below gate
  themselves off via ``workerinput`` (controllers only).
* An explicit ``--basetemp`` (on the command line or via ``PYTEST_ADDOPTS``)
  is parsed into ``config.option.basetemp`` before any ``pytest_configure``
  hook runs; this conftest treats a set option as "explicit wins" and does not
  mint a session dir.

Stdlib only; no repo imports.
"""

from __future__ import annotations

import errno
import fcntl
import importlib.util
import os
import secrets
import sys
import time
from pathlib import Path

#: Scratch-root override. When set, the scratch root is ``$ENSEMBLE_PYTEST_SCRATCH_ROOT``
#: instead of ``<this conftest's dir>/.pytest-scratch``. Also honored by the sweep CLI.
SCRATCH_ROOT_ENV = "ENSEMBLE_PYTEST_SCRATCH_ROOT"

#: Marker file written INSIDE each materialized session dir, containing
#: ``str(os.getpid())`` with NO newline. The sweep reads it to judge liveness
#: (the whole trimmed content must match ``^[1-9][0-9]*$`` — anything else is
#: foreign/corrupt and is never deleted).
SESSION_PID_FILENAME = ".session-pid"

#: Exclusive non-blocking flock guarding the sessionstart sweep, so concurrent
#: sessions in the same worktree do not sweep concurrently.
SWEEP_LOCK_FILENAME = ".sweep.lock"

#: How many dead session dirs the best-effort sweep retains (newest first by
#: st_mtime), mirroring pytest's own default retention count.
SWEEP_KEEP = 3

_SWEEP_MODULE_NAME = "_ensemble_pytest_scratch"


def _warn(msg: str) -> None:
    """One short stderr warning line; the session must never fail on our account."""
    print(f"[ensemble-pytest-scratch] WARNING: {msg}", file=sys.stderr)


def _conftest_dir() -> Path:
    """Directory holding this conftest (absolute, cwd-independent)."""
    return Path(__file__).resolve().parent


def _scratch_root() -> Path:
    """The scratch root: ``$ENSEMBLE_PYTEST_SCRATCH_ROOT`` or ``<conftest dir>/.pytest-scratch``."""
    env = os.environ.get(SCRATCH_ROOT_ENV)
    if env:
        return Path(env)
    return _conftest_dir() / ".pytest-scratch"


def _load_sweep_module():
    """Import ``scripts/pytest_scratch.py`` next to this conftest, robustly.

    Loaded by PATH (importlib), not by ``sys.path`` manipulation: a bare
    ``import scripts.pytest_scratch`` would resolve through namespace-package
    merging against whatever ``scripts`` directory sits first on sys.path
    (this repo is routinely run with the sibling checkout on sys.path), which
    could silently import the WRONG worktree's module. Path-based loading is
    cwd-independent and unambiguous. Returns ``None`` when unavailable.
    """
    mod = sys.modules.get(_SWEEP_MODULE_NAME)
    if mod is not None:
        return mod
    path = _conftest_dir() / "scripts" / "pytest_scratch.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(_SWEEP_MODULE_NAME, path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_SWEEP_MODULE_NAME] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:  # pragma: no cover - defensive
        sys.modules.pop(_SWEEP_MODULE_NAME, None)
        _warn(f"cannot load {path}: {exc}")
        return None
    return mod


def _mint_session_dir_name() -> str:
    """``session-<YYYYmmddTHHMMSS>-<pid>-<6hex>`` — unique per session by construction."""
    stamp = time.strftime("%Y%m%dT%H%M%S")
    return f"session-{stamp}-{os.getpid()}-{secrets.token_hex(3)}"


def pytest_configure(config) -> None:  # noqa: ANN001 - pytest.Config unavailable pre-plugin-load here
    """Pin ``config.option.basetemp`` to a fresh session dir (controllers only).

    Runs BEFORE the tmpdir plugin's ``pytest_configure`` (LIFO — see module
    docstring), so the factory is built from the value set here.
    """
    # xdist worker: remote.py setup_config already set our (inherited) basetemp.
    if getattr(config, "workerinput", None) is not None:
        return
    # An explicit --basetemp (CLI or PYTEST_ADDOPTS) always wins: no session dir.
    if getattr(config.option, "basetemp", None):
        return
    try:
        root = _scratch_root()
        try:
            # 0o700 like pytest's own temp dirs (tmpdir.py uses mode=0o700).
            root.mkdir(mode=0o700, exist_ok=True)
        except OSError as exc:
            # Best-effort: warn once and leave basetemp unset so pytest falls
            # back to its default (numbered-root) behavior.
            _warn(f"cannot create scratch root {root} ({exc}); leaving basetemp unpinned")
            return
        # NOT pre-created: getbasetemp() rm_rf+mkdirs the given basetemp itself.
        session = root / _mint_session_dir_name()
        config.option.basetemp = str(session)
        # Defensive: if some earlier-loaded plugin already built the factory,
        # make it see the pinned dir too (normally this attribute does not
        # exist yet at conftest-configure time).
        factory = getattr(config, "_tmp_path_factory", None)
        if factory is not None:
            factory._given_basetemp = Path(os.path.abspath(str(session)))  # noqa: SLF001
    except Exception as exc:  # pragma: no cover - defensive: never fail the session
        _warn(f"basetemp pin failed ({exc}); leaving basetemp unpinned")


def pytest_sessionstart(session) -> None:  # noqa: ANN001
    """Materialize the session dir, drop the pid marker, sweep (controllers only)."""
    # xdist workers inherit basetemp/gwN and must not re-sweep or re-mark.
    if getattr(session.config, "workerinput", None) is not None:
        return

    # 1. Materialize the basetemp NOW (rather than at first tmp_path use) and
    #    write the liveness marker the sweep relies on. getbasetemp() does the
    #    rm_rf+mkdir itself; we only drop the marker file afterwards.
    try:
        factory = getattr(session.config, "_tmp_path_factory", None)
        basetemp = factory.getbasetemp() if factory is not None else None
        if basetemp is not None and basetemp.is_dir():
            # NO trailing newline: the sweep requires the whole trimmed
            # content to be a strict decimal PID.
            (Path(basetemp) / SESSION_PID_FILENAME).write_text(
                str(os.getpid()), encoding="utf-8"
            )
    except Exception as exc:
        _warn(f"session marker not written ({exc}); sweep will skip this dir")

    # 2. Best-effort bounded-retention sweep of OLD session dirs. Exclusive
    #    non-blocking flock: concurrent sessions skip instead of racing.
    try:
        _best_effort_sweep(_scratch_root())
    except Exception as exc:  # pragma: no cover - defensive
        _warn(f"sweep failed ({exc}); continuing")


def _best_effort_sweep(root: Path) -> None:
    """Sweep ``root`` under an exclusive non-blocking flock. Never raises."""
    if not root.is_dir():
        return  # nothing to sweep; do not create roots as a side effect
    mod = _load_sweep_module()
    if mod is None:
        _warn("scripts/pytest_scratch.py unavailable; skipping retention sweep")
        return
    lock_path = root / SWEEP_LOCK_FILENAME
    fh = open(lock_path, "a")
    try:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                return  # another session is sweeping; skip this round
            raise
        try:
            mod.sweep(root, keep=SWEEP_KEEP)
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()
