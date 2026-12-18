"""Build a STAGED-LAYOUT fixture the way the real packaging does.

The shipped set has exactly ONE definition: ``executor_family_paths()`` in
``scripts/upgrade/executor_family.sh`` (stage.sh sources that same function
for the payload copy, the manifest map and the stamp-coverage gate).  These
helpers REUSE the list through the installer's own ``--paths`` CLI — there is
no second, hand-maintained list here that could drift from the shipped set.

Every fixture is a handful of small script files (KBs) under pytest's
``tmp_path``; nothing is executed beyond an import, ``--help``, the default
dry-run, or an ``--apply`` that the janitor itself refuses before any removal.

HOST INDEPENDENCE: the janitors' installed-layout fallback root is overridable
through ``ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR`` (one var naming the installed
``scripts/`` dir; the maintenance fallback derives from it).  Every subprocess
these helpers launch gets that var pointed at a path that DOES NOT EXIST (or,
for the one sentinel test, at an explicit scratch dir) — so a probe can NEVER
resolve a sibling from the live install (``LIVE_INSTALL_ROOT``), on any host,
in any promote state.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Optional

REPO_ROOT = Path(__file__).resolve().parents[4]
FAMILY_SH = REPO_ROOT / "scripts" / "upgrade" / "executor_family.sh"

#: The live install root the janitors name as their DEFAULT fallback search
#: root (``INSTALLED_SCRIPTS_DIR``, maintenance derived from it).  A staged
#: layout import must NEVER be satisfied from there — enforced by
#: :func:`live_install_hits` on every probe.
LIVE_INSTALL_ROOT = "/home/nea/agents-ensemble"

#: The janitors' installed-layout fallback override (one var, the installed
#: ``scripts/`` root; unset = the live install path, today's bytes).
FALLBACK_ENV_VAR = "ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR"

JANITORS = (
    "disk_class_budget",
    "disk_class_ephemeral",
    "disk_class_tmp_unattended",
)

#: tmp_unattended's delete path is armed ONLY by ``--confirm-tmp-sweep``.
#: No test in this lane may pass it — the lane runs no delete path.
ARMED_DELETE_FLAG = "--confirm-tmp-sweep"


def family_paths(root: Path = REPO_ROOT) -> list[str]:
    """The shipped set, straight from the packaging's own CLI."""
    proc = subprocess.run(
        ["bash", str(root / "scripts" / "upgrade" / "executor_family.sh"), "--paths"],
        capture_output=True, text=True, timeout=60, check=True,
    )
    paths = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    assert paths, "executor_family.sh --paths printed nothing"
    return paths


def stage_payload(dest: Path, *, drop: Iterable[str] = (), add: Optional[dict[str, Path]] = None) -> Path:
    """Materialise the SHIPPED layout under ``dest`` (declared members only).

    ``drop`` removes declared members by payload-relative path (simulates an
    incomplete payload); ``add`` places an extra file by payload-relative
    path.  Both are explicit, per-file deltas on top of the real list — never
    a second list.
    """
    dest.mkdir(parents=True, exist_ok=True)
    dropped = set(drop)
    for rel in family_paths():
        if rel in dropped:
            continue
        src = REPO_ROOT / rel
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    for rel, src in (add or {}).items():
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return dest


def _absent_fallback(maint_dir: Path) -> Path:
    """A path inside the staged fixture that DOES NOT EXIST — the neutralized
    fallback root a staged-layout subprocess sees."""
    absent = Path(maint_dir).resolve().parent.parent / "__no_installed_fallback__"
    assert not absent.exists(), f"the neutralized fallback root must not exist: {absent}"
    assert not _under_live_install(str(absent)), absent
    return absent


def _under_live_install(path: str) -> bool:
    real = os.path.realpath(path)
    root = os.path.realpath(LIVE_INSTALL_ROOT)
    return real == root or real.startswith(root + os.sep)


def _child_env(maint_dir: Path, *, fallback_dir: Optional[Path] = None,
               unset_fallback: bool = False) -> dict[str, str]:
    """The subprocess environment for a staged-layout run.

    Default: the janitors' installed-layout fallback root is pointed at a
    nonexistent path, so NO sibling can resolve from the live install.
    ``fallback_dir``: point it at an explicit scratch root (sentinel / sim
    tests).  ``unset_fallback``: drop the var (test the default constants).
    """
    env = dict(os.environ)
    if unset_fallback:
        env.pop(FALLBACK_ENV_VAR, None)
        return env
    target = Path(fallback_dir) if fallback_dir is not None else _absent_fallback(maint_dir)
    assert not _under_live_install(str(target)), (
        f"a staged-layout probe must never be pointed at the live install: {target}"
    )
    env[FALLBACK_ENV_VAR] = str(target)
    return env


def _probe_source(maint_dir: Path, module: str, extra: str) -> str:
    """The subprocess program: ``sys.path`` = the staged maintenance dir + stdlib."""
    return (
        "import importlib, json, sys\n"
        f"sys.path.insert(0, {str(maint_dir)!r})\n"
        f"mod = importlib.import_module({module!r})\n"
        f"{extra}\n"
        "loaded = sorted(\n"
        "    m.__file__ for m in list(sys.modules.values())\n"
        "    if getattr(m, '__file__', None) and str(m.__file__).endswith('.py')\n"
        ")\n"
        "print('PROBE_JSON=' + json.dumps({'file': mod.__file__, 'loaded': loaded}))\n"
    )


def run_probe(maint_dir: Path, module: str, *, extra: str = "", timeout: int = 120,
              fallback_dir: Optional[Path] = None,
              unset_fallback: bool = False) -> subprocess.CompletedProcess:
    """``python -I -S -c <probe>`` — isolated: NO site-packages, cwd NOT on sys.path.

    The only non-stdlib entry on ``sys.path`` is the staged maintenance dir,
    so a janitor that imports has resolved every sibling from the STAGED tree
    (or none); the installed-layout fallback is neutralized via the env
    override unless a test passes an explicit ``fallback_dir``.
    """
    maint_dir = Path(maint_dir).resolve()
    code = _probe_source(maint_dir, module, extra)
    return subprocess.run(
        [sys.executable, "-I", "-S", "-c", code],
        capture_output=True, text=True, timeout=timeout, cwd=str(maint_dir),
        env=_child_env(maint_dir, fallback_dir=fallback_dir, unset_fallback=unset_fallback),
    )


def run_script(script: Path, *args: str, timeout: int = 120, cwd: Optional[Path] = None,
               fallback_dir: Optional[Path] = None,
               unset_fallback: bool = False) -> subprocess.CompletedProcess:
    """``python -I -S <script> <args>`` — the script's dir is NOT added to sys.path."""
    assert ARMED_DELETE_FLAG not in args, (
        f"this lane never arms a delete path ({ARMED_DELETE_FLAG} is tmp_unattended's delete arm)"
    )
    script = Path(script).resolve()
    return subprocess.run(
        [sys.executable, "-I", "-S", str(script), *args],
        capture_output=True, text=True, timeout=timeout, cwd=str(cwd or script.parent),
        env=_child_env(script.parent, fallback_dir=fallback_dir, unset_fallback=unset_fallback),
    )


def probe_json(proc: subprocess.CompletedProcess) -> dict:
    """The ``PROBE_JSON=`` line emitted by :func:`run_probe`'s program."""
    for line in proc.stdout.splitlines():
        if line.startswith("PROBE_JSON="):
            return json.loads(line[len("PROBE_JSON="):])
    raise AssertionError(f"no PROBE_JSON line in stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")


def foreign_modules(loaded: list[str], staged: Path) -> list[str]:
    """Loaded ``.py`` modules that are neither under the staged layout nor the stdlib.

    Catches a sibling silently resolved from the repo checkout or from the LIVE
    install's fallback search dirs — the exact leak the acceptance criterion
    forbids ("NO repo sibling on sys.path").
    """
    stdlib = os.path.dirname(os.__file__)
    staged_real = os.path.realpath(str(staged))
    out = []
    for path in loaded:
        real = os.path.realpath(path)
        if real.startswith(staged_real + os.sep):
            continue
        if real.startswith(stdlib + os.sep) or real.startswith(os.path.dirname(stdlib) + os.sep):
            continue
        out.append(path)
    return out


def live_install_hits(loaded: list[str]) -> list[str]:
    """Loaded ``.py`` modules resolved from under ``LIVE_INSTALL_ROOT`` (must be empty)."""
    return [path for path in loaded if _under_live_install(path)]


def assert_clean_start(proc: subprocess.CompletedProcess, what: str) -> None:
    """rc 0 and no traceback (an import refusal surfaces as a traceback)."""
    assert proc.returncode == 0, (
        f"{what}: rc={proc.returncode}\nstdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-3000:]}"
    )
    assert "Traceback" not in proc.stderr, f"{what}: traceback on stderr:\n{proc.stderr[-3000:]}"


def assert_probe_isolated(proc: subprocess.CompletedProcess, staged: Path, what: str) -> dict:
    """Clean start + PROBE_JSON + NO foreign module + NO live-install hit.

    EVERY isolation probe in these tests goes through this: a sibling that
    resolved from anywhere other than the staged layout (or the stdlib) fails
    the test — including the live install's fallback dirs.
    """
    assert_clean_start(proc, what)
    payload = probe_json(proc)
    foreign = foreign_modules(payload["loaded"], staged)
    assert not foreign, f"{what}: resolved module(s) from OUTSIDE the staged layout: {foreign}"
    hits = live_install_hits(payload["loaded"])
    assert not hits, (
        f"{what}: resolved module(s) from the LIVE install root ({LIVE_INSTALL_ROOT}): {hits}"
    )
    return payload
