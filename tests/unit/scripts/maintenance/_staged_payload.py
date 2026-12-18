"""Build a STAGED-LAYOUT fixture the way the real packaging does.

The shipped set has exactly ONE definition: ``executor_family_paths()`` in
``scripts/upgrade/executor_family.sh`` (stage.sh sources that same function
for the payload copy, the manifest map and the stamp-coverage gate).  These
helpers REUSE the list through the installer's own ``--paths`` CLI — there is
no second, hand-maintained list here that could drift from the shipped set.

Every fixture is a handful of small script files (KBs) under pytest's
``tmp_path``; nothing is executed beyond an import, ``--help``, the default
dry-run, or an ``--apply`` that the janitor itself refuses before any removal.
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

#: The live install root the janitors name as their fallback search dirs
#: (``INSTALLED_MAINTENANCE_DIR`` / ``INSTALLED_SCRIPTS_DIR``).  A staged-layout
#: import must NEVER be satisfied from there.
LIVE_INSTALL_ROOT = "/home/nea/agents-ensemble"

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


def run_probe(maint_dir: Path, module: str, *, extra: str = "", timeout: int = 120) -> subprocess.CompletedProcess:
    """``python -I -S -c <probe>`` — isolated: NO site-packages, cwd NOT on sys.path.

    The only non-stdlib entry on ``sys.path`` is the staged maintenance dir,
    so a janitor that imports has resolved every sibling from the STAGED tree
    (or has none).
    """
    code = _probe_source(maint_dir, module, extra)
    return subprocess.run(
        [sys.executable, "-I", "-S", "-c", code],
        capture_output=True, text=True, timeout=timeout, cwd=str(maint_dir),
    )


def run_script(script: Path, *args: str, timeout: int = 120, cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    """``python -I -S <script> <args>`` — the script's dir is NOT added to sys.path."""
    assert ARMED_DELETE_FLAG not in args, (
        f"this lane never arms a delete path ({ARMED_DELETE_FLAG} is tmp_unattended's delete arm)"
    )
    return subprocess.run(
        [sys.executable, "-I", "-S", str(script), *args],
        capture_output=True, text=True, timeout=timeout, cwd=str(cwd or script.parent),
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


def assert_clean_start(proc: subprocess.CompletedProcess, what: str) -> None:
    """rc 0 and no traceback (an import refusal surfaces as a traceback)."""
    assert proc.returncode == 0, (
        f"{what}: rc={proc.returncode}\nstdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-3000:]}"
    )
    assert "Traceback" not in proc.stderr, f"{what}: traceback on stderr:\n{proc.stderr[-3000:]}"
