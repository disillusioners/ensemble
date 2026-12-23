"""Standalone measurement harness — ephemeral post-call reconciler cost.

NOT a pytest module (no ``test_`` prefix).  Run directly with the venv
python, from the worktree root, on ONE env line (per-variable POSTGRES
scrub + the two boot-sweep pins that keep a daemon-child shell alive):

    env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
        -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
        ENSEMBLE_EPHEMERAL_REDIRECT=1 PYTHONDONTWRITEBYTECODE=1 \
        PYTHONPATH=$PWD timeout 170 /home/nea/ensemble-src/.venv/bin/python \
        tests/unit/tools/measure_ephemeral_reconcile_cost.py [LABEL]

What it builds: a FENCED ``mktemp`` adopting repo (``/.ephemeral/`` in the
root .gitignore + the ``.agents`` anchor — BL-1's ONE predicate) that
reproduces the wedge shape: N_FILES = 8721 UNTRACKED files under
``.agents/shared/planning/bulk/`` — a subtree the DEFAULT manifest
classifies DURABLE (``shared_planning_all``), so the reconcile pays the
full enumerate + classify cost and relocates NOTHING (the classify cost is
isolated; no file ever moves).  File names avoid the catch-all ephemeral
patterns (``**/*.log``, ``**/coverage*``, ``**/*.junit.xml``).

What it reports (verbatim, after ONE warm run to populate the manifest
cache and the OS dentry cache, then N_RUNS = 5 measured runs):

  * ``os.path.realpath`` call count (wrapped; ``_anchored_rest``'s cost),
  * ``classify_path_detailed`` call count (wrapped in the reconciler's
    namespace) and MEMO HITS — a hit is a call that did NOT grow the memo
    dict the reconciler passed (exact for this fixture: every rest is a
    matcher-reachable non-empty, non-self string),
  * ``_porcelain_delta`` (the ONE ``git status``) duration per run,
  * reconcile wall time per run + median,
  * the delta size (must equal N_FILES) and "note is None on every run"
    (the DURABLE invariant — nothing relocated).

The repo lives in a fresh ``tempfile.mkdtemp`` — NEVER a live-shaped path —
and is removed on exit.  The optional argv[1] is a label (BASE / FIX) that
is echoed verbatim for the report.
"""
from __future__ import annotations

import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Fences BEFORE any daemon import: the reconciler must be ON (boot state
# reads the env once) and no bytecode may dirty the tree under measurement.
os.environ["ENSEMBLE_EPHEMERAL_REDIRECT"] = "1"
os.environ["ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES"] = "0"
os.environ["ENSEMBLE_RAM_GUARD"] = "0"

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_bash as EB  # noqa: E402
from daemon.services import ephemeral_leak_gate as LG  # noqa: E402
from daemon.services import ephemeral_manifest as M  # noqa: E402
from daemon.services import ephemeral_router as R  # noqa: E402

N_FILES = 8721
N_RUNS = 5

_stats = {
    "realpath": 0,
    "classify_calls": 0,
    "memo_hits": 0,
    "delta_s": [],
}


def _flush_caches() -> None:
    R.reset_repo_root_cache()
    M._MANIFEST_CACHE.clear()
    LG._IGNORE_LINE_CACHE.clear()


def _build_repo(base: Path) -> Path:
    """The fenced adopting repo + the 8721-file untracked DURABLE bulk."""
    repo = base / "repo"
    (repo / ".agents" / "shared" / "planning").mkdir(parents=True)
    (repo / ".agents" / "tester" / "RESULTS" / "raw").mkdir(parents=True)
    (repo / ".gitignore").write_text("/.ephemeral/\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "m@m.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "m"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", ".gitignore", ".agents/shared", ".agents/tester"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
    bulk = repo / ".agents" / "shared" / "planning" / "bulk"
    bulk.mkdir(parents=True)
    for i in range(N_FILES):
        (bulk / f"f{i:05d}.txt").write_text("x\n")
    return repo


# ── the wrappers (installed for BOTH warm and measured runs) ────────────────

_realpath_orig = os.path.realpath


def _counting_realpath(path, *a, **kw):
    _stats["realpath"] += 1
    return _realpath_orig(path, *a, **kw)


_classify_orig = M.classify_path_detailed


def _counting_classify(path, manifest=None, **kw):
    """Count classify calls + memo hits, forwarding ``memo`` when present.

    Memo-hit rule: the call did NOT grow the memo dict.  Exact on this
    fixture (every rest reaches the matcher); a self-excluded/empty rest
    would under-count — documented, and unreachable here.
    """
    _stats["classify_calls"] += 1
    memo = kw.get("memo")
    before = len(memo) if memo is not None else None
    result = _classify_orig(path, manifest, **kw)
    if memo is not None and len(memo) == before:
        _stats["memo_hits"] += 1
    return result


_delta_orig = EB._porcelain_delta


def _timed_delta(root):
    t0 = time.perf_counter()
    pairs = _delta_orig(root)
    _stats["delta_s"].append(time.perf_counter() - t0)
    return pairs


def _install_wrappers() -> None:
    os.path.realpath = _counting_realpath
    EB.classify_path_detailed = _counting_classify
    EB._porcelain_delta = _timed_delta


def _restore_wrappers() -> None:
    os.path.realpath = _realpath_orig
    EB.classify_path_detailed = _classify_orig
    EB._porcelain_delta = _delta_orig


def _reset_stats() -> None:
    _stats["realpath"] = 0
    _stats["classify_calls"] = 0
    _stats["memo_hits"] = 0
    _stats["delta_s"] = []


def main() -> int:
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    base = Path(tempfile.mkdtemp(prefix="ephem-reconcile-measure-"))
    installed = False
    try:
        repo = _build_repo(base)
        _flush_caches()
        _install_wrappers()
        installed = True
        # WARM: one unpaid run (manifest cache + OS dentry/index caches).
        warm_note = EB.reconcile(workdir=str(repo))
        _reset_stats()
        delta = _delta_orig(str(repo))
        delta_n = len(delta)
        walls: list[float] = []
        notes_ok = True
        for _ in range(N_RUNS):
            t0 = time.perf_counter()
            note = EB.reconcile(workdir=str(repo))
            walls.append(time.perf_counter() - t0)
            if note is not None:
                notes_ok = False
        per_run_realpath = _stats["realpath"] / N_RUNS
        per_run_classify = _stats["classify_calls"] / N_RUNS
        bulk_dir = repo / ".agents" / "shared" / "planning" / "bulk"
        still_there = sum(1 for p in bulk_dir.iterdir())
        print(f"LABEL: {label}")
        print(f"repo: {repo} (fenced mktemp; removed on exit)")
        print(f"delta paths per run: {delta_n} (expected {N_FILES})")
        print(f"warm note is None: {warm_note is None}")
        print(f"note is None on every measured run: {notes_ok}")
        print(f"bulk files still in place after 5 runs: {still_there}/{N_FILES}")
        print(
            f"os.path.realpath calls: total {_stats['realpath']} over {N_RUNS} runs; "
            f"per-run: {per_run_realpath:.1f}"
        )
        print(
            f"classify_path_detailed calls: total {_stats['classify_calls']} over "
            f"{N_RUNS} runs; per-run: {per_run_classify:.1f}"
        )
        print(f"memo hits: total {_stats['memo_hits']} over {N_RUNS} runs")
        ds = _stats["delta_s"]
        print(
            "_porcelain_delta (git status) per run (s): "
            f"{['%.4f' % d for d in ds]} median {statistics.median(ds):.4f}"
        )
        print(
            f"reconcile wall per run (s): {['%.4f' % w for w in walls]} "
            f"median {statistics.median(walls):.4f}"
        )
        ok = (
            delta_n == N_FILES
            and notes_ok
            and still_there == N_FILES
            and warm_note is None
        )
        print(f"HARNESS SANITY: {'OK' if ok else 'FAILED'}")
        return 0 if ok else 1
    finally:
        if installed:
            _restore_wrappers()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
