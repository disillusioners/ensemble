"""The TYPED refusal envelope of the ephemeral commit-intent guard.

THE CONTRACT (frozen — the sibling brief ``m1-envelope.md``):

* ``refusal_text()`` returns TWO lines: the legacy human text (LINE 1) and
  a JSON envelope (LINE 2) whose keys are, in this exact order,
  ``ok / code / surface / reason / detail / hint / message``.
* Every refusal carries a machine-matchable ``code`` and a per-cause
  ``hint``; the hint names the ACTUAL remedy.
* The destructive tail ("relocate with mv, do NOT rm/discard.") rides ONLY
  on the genuinely relocated-path class (``git_ephemeral_path``) — a
  benign cause (a cwd that is not a repository) must NOT carry it.

The legs below pin the POSITIVE (the refusal IS this shape, the command
IS allowed) — never the absence of an error.

  L1  the root-unverified refusal carries the typed envelope and the
      ``workdir`` hint (and carries neither ``rm`` nor ``mv``);
  L2  the same command with a workdir pointing at a REAL repository is NOT
      refused;
  L3  the relocated-path class keeps its own relocation advice (the fix
      line and the "relocate with mv, do NOT rm/discard." clause);
  L4  the RAM-GUARD refusal envelope is byte-for-byte unchanged;
  L5  non-git commands and the inert verbs are unaffected;
  L6  the unexpanded-variable case is typed and carries NO destructive tail;
  L7  the default-workdir resolution (the project's ``main_directory``) and
      the wrapper's "never override an explicit workdir" rule are pinned.

FENCES: every fixture is a tmp path (never a live install path, never a
HOME-derived path); the L3 leg reads the REAL tree READ-ONLY (the guard's
own git probes); the pinned hint literals are DATA, never executed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
GATE_PATH = REPO_ROOT / "daemon" / "services" / "ephemeral_leak_gate.py"

#: The envelope key order the contract freezes.
ENVELOPE_KEY_ORDER = (
    "ok",
    "code",
    "surface",
    "reason",
    "detail",
    "hint",
    "message",
)

#: The pinned hint for the root-unverified cause, NO workdir supplied.
#: ``{cwd}`` is the EFFECTIVE cwd that failed the probe — substituted with
#: the fixture's directory, so the assertion is an EQUALITY against the
#: literal (never a substring of the old refusal text).
ROOT_UNVERIFIED_HINT = (
    "no `workdir` was supplied and the effective cwd (`{cwd}`) is not a "
    "git repository — pass `workdir=<repo path>`"
)

#: The pinned hint for the unexpanded-variable cause (no substitution).
UNEXPANDED_HINT = (
    "the git path holds an unexpanded shell variable — the guard reads "
    "the raw command string and does not expand it; use a literal path "
    "(or pass `workdir=<repo path>`)"
)

#: The destructive tail — it rides ONLY on the relocated-path class.
RELOCATE_TAIL = "relocate with mv, do NOT rm/discard."

#: The fixture directory name — it must not carry "rm" or "mv" (the pinned
#: hint embeds the effective cwd, and the benign hints carry neither).
CLEAN_DIR_NAME = "plaincwd"

#: The byte-for-byte pin of the RAM-GUARD refusal envelope (L4).  It is
#: the exact output of ``build_refusal_envelope`` for the FIXED input the
#: L4 leg passes — nothing under ``daemon/services/ram_guard/`` may move.
RAM_GUARD_ENVELOPE_PIN = '{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec", "reason": "pinned regression probe", "limit_bytes": 1234, "rearm_threshold_bytes": 0, "observed_peak_bytes": 0, "peak_is_lower_bound": true, "poll_interval_ms": 0, "metric": "", "trigger_metric": "", "confirmed_pss_bytes": null, "under_report_bound_bytes": 0, "pid": 0, "pgid": 0, "tree_complete": true, "members_total": 0, "members_killable": 0, "members_unreachable": 0, "grace_ms": 0, "killed_at": null, "ram_breach_observed": false, "coincident_timeout": false, "timeout_seconds": null, "containment": "cgroup", "unit": "unit-1", "ceiling_source": "unit-test", "budget": {"budget_kind": "hard", "fleet_reserved_bytes": 10, "fleet_measured_bytes": 20, "admission_floor_bytes": 5}, "ts": 1700000000.0, "ts_iso": "2023-11-14T22:13:20.000Z", "reservation_bytes": 10, "measured_bytes": 20, "admission_floor_bytes": 5, "budget_kind": "hard", "capability": "", "message": "The execution was REFUSED before it started (reason pinned regression probe). Nothing was armed (containment=cgroup)."}'


def _load():
    """Load the gate module BY PATH (the sibling gate files' house style)."""
    spec = importlib.util.spec_from_file_location(
        "ephemeral_leak_gate_under_test_envelope", GATE_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gate = _load()


def _envelope(refusal: str) -> tuple[str, dict]:
    """Split a refusal into (LINE 1, the parsed LINE 2 envelope)."""
    parts = refusal.split("\n")
    assert len(parts) == 2, (
        "the refusal is not the two-line typed envelope: " + repr(refusal)
    )
    return parts[0], json.loads(parts[1])


def _git(repo: Path, *args) -> None:
    """Run a git command inside a fixture repository."""
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(repo),
    }
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def _real_repo(tmp_path: Path) -> Path:
    """A REAL (git) repository in a tmp fixture — NOT an adopting checkout."""
    repo = tmp_path / "realrepo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "latest")
    return repo


def _outside_any_repository(path: Path) -> bool:
    """True when ``path`` is not inside ANY git repository."""
    for parent in [path, *path.parents]:
        if (parent / ".git").exists():
            return False
    return True


def _clean_non_repo_dir(tmp_path: Path) -> Path:
    """A NON-REPO directory whose full path carries neither rm nor mv.

    Two fences at once: the directory must not sit inside a repository
    (the pytest scratch root falls back to ``<repo>/.pytest-scratch`` when
    the pack does not set it — a cwd INSIDE the repo would probe
    successfully and the root-unverified refusal would never fire), and
    the path must be free of "rm"/"mv" (the pinned hint embeds it).
    """
    candidates = [
        tmp_path / CLEAN_DIR_NAME,
        Path(tempfile.gettempdir())
        / f"guardprobe-{os.getpid()}"
        / CLEAN_DIR_NAME,
    ]
    for candidate in candidates:
        text = str(candidate)
        if "rm" in text or "mv" in text:
            continue
        if not _outside_any_repository(candidate):
            continue
        candidate.mkdir(parents=True, exist_ok=True)
        resolved = Path(os.path.realpath(candidate))
        # the RESOLVED path is the one the guard sees — it must be clean too
        if "rm" in str(resolved) or "mv" in str(resolved):
            continue
        return resolved
    raise AssertionError(
        "no rm/mv-free non-repository scratch directory could be built"
    )


@pytest.fixture
def non_repo_dir(tmp_path):
    """A non-repository cwd (the root-unverified fixture)."""
    path = _clean_non_repo_dir(tmp_path)
    yield path
    fallback = Path(tempfile.gettempdir()) / f"guardprobe-{os.getpid()}"
    if str(path).startswith(str(fallback)):
        shutil.rmtree(fallback, ignore_errors=True)


# ── L1 — the typed envelope + the per-cause hint ───────────────────────────


def test_l1_root_unverified_refusal_carries_the_typed_envelope_and_hint(
    non_repo_dir,
):
    """A cwd that is not a repository: the refusal carries the envelope.

    The second line is JSON with ``ok`` false, the code
    ``git_root_unverified``, the surface ``bash.exec`` and a non-empty
    reason / detail / hint.  The hint EQUALS the pinned literal (built
    from the cwd the fixture used), it names ``workdir``, and it carries
    neither "mv" nor "rm" — the destructive advice belongs to the
    relocated-path class alone.
    """
    refusal = gate.check("git add -A", cwd=str(non_repo_dir))
    assert refusal is not None, (
        "the guard ALLOWED a commit-intent command in a non-repository cwd"
    )
    line1, payload = _envelope(refusal)

    assert list(payload.keys()) == list(ENVELOPE_KEY_ORDER), (
        "the envelope key set/order drifted: " + repr(list(payload.keys()))
    )
    assert payload["ok"] is False
    assert payload["code"] == "git_root_unverified"
    assert payload["surface"] == "bash.exec"
    assert payload["reason"], "the envelope carries no reason"
    assert payload["detail"], "the envelope carries no detail"
    assert payload["hint"], "the envelope carries no hint"
    assert line1.startswith("REFUSED"), "the legacy REFUSED prefix is gone"
    assert payload["message"] == line1, (
        "the envelope's message is not LINE 1 verbatim"
    )

    expected_hint = ROOT_UNVERIFIED_HINT.format(cwd=str(non_repo_dir))
    assert payload["hint"] == expected_hint, (
        "the hint is not the pinned literal: " + repr(payload["hint"])
    )
    assert "workdir" in payload["hint"], "the hint does not name the remedy"
    assert "rm" not in payload["hint"], (
        "the benign hint carries 'rm': " + repr(payload["hint"])
    )
    assert "mv" not in payload["hint"], (
        "the benign hint carries 'mv': " + repr(payload["hint"])
    )
    assert RELOCATE_TAIL not in line1, (
        "the destructive tail rides on a benign cause: " + repr(line1)
    )


# ── L2 — the same command in a real repository ─────────────────────────────


def test_l2_the_same_command_in_a_real_repository_is_not_refused(tmp_path):
    """The SAME command with a workdir pointing at a REAL repository.

    The root probe succeeds there, so the root-unverified refusal does
    NOT fire: ``check()`` returns None (the command is allowed).
    """
    repo = _real_repo(tmp_path)
    refusal = gate.check("git add -A", cwd=str(repo), workdir=str(repo))
    assert refusal is None, (
        "a commit-intent command in a real repository was refused: "
        + repr(refusal)
    )


# ── L3 — the relocated-path class keeps its own advice ─────────────────────


def test_l3_the_relocated_path_class_keeps_its_relocation_advice():
    """A commit carrying a ``.ephemeral`` pathspec in an ADOPTING checkout.

    The refusal's code is ``git_ephemeral_path`` and the advice still
    rides: the fix line AND the "relocate with mv, do NOT rm/discard."
    clause — this is the ONE class where the destructive advice belongs.
    """
    assert gate._checkout_is_adopting(str(REPO_ROOT)), (
        "the checkout under test is NOT adopting — the relocated-path "
        "class is unreachable here (the root .gitignore must carry the "
        "/.ephemeral/ line and the root must carry the .agents/ anchor)"
    )
    refusal = gate.check(
        "git commit -m x -- .ephemeral/scratch.md", cwd=str(REPO_ROOT)
    )
    assert refusal is not None, (
        "the .ephemeral pathspec was ALLOWED — the leak-prevention layer "
        "is inert"
    )
    line1, payload = _envelope(refusal)
    assert payload["ok"] is False
    assert payload["code"] == "git_ephemeral_path"
    assert payload["surface"] == "bash.exec"
    assert "fix: " in line1, "the fix line is gone: " + repr(line1)
    assert RELOCATE_TAIL in line1, (
        "the relocated-path class lost its relocation advice: " + repr(line1)
    )


# ── L4 — the RAM-GUARD envelope is byte-for-byte unchanged ─────────────────


def test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged():
    """The RAM-GUARD refusal envelope is untouched by the git-refusal work.

    A byte-for-byte regression pin: a FIXED input must produce the
    pinned bytes.  Nothing under ``daemon/services/ram_guard/`` may move.
    """
    from daemon.services.ram_guard.errors import build_refusal_envelope

    raw = build_refusal_envelope(
        "pinned regression probe",
        surface="bash.exec",
        ceiling_bytes=1234,
        ceiling_source="unit-test",
        budget={
            "budget_kind": "hard",
            "fleet_reserved_bytes": 10,
            "fleet_measured_bytes": 20,
            "admission_floor_bytes": 5,
        },
        containment="cgroup",
        unit="unit-1",
        capability_reason="",
        capability="",
        ts=1700000000.0,
    )
    assert raw == RAM_GUARD_ENVELOPE_PIN, (
        "the RAM-GUARD refusal envelope drifted (byte-for-byte pin)"
    )


# ── L5 — the unaffected shapes ─────────────────────────────────────────────


def test_l5_non_git_commands_and_inert_verbs_are_unaffected():
    """A non-git command and an inert read-only verb are ALLOWED.

    ``ls -la`` carries no git call at all; ``git status --porcelain`` is
    on the inert allowlist (``daemon/tools/_git_commit_guard.py``
    ``INERT_SUBCOMMANDS``).  Neither is refused.
    """
    assert gate.check("ls -la", cwd=str(REPO_ROOT)) is None
    assert gate.check("git status --porcelain", cwd=str(REPO_ROOT)) is None


# ── L6 — the unexpanded-variable case ──────────────────────────────────────


def test_l6_the_unexpanded_variable_case_is_typed_and_carries_no_tail(
    non_repo_dir,
):
    """A git path holding an unexpanded shell variable is its own cause.

    The guard reads the RAW command string (no shell expansion), so an
    operand like ``$REPO`` makes the root probe fail.  That is NOT the
    root-unverified cause: the code is ``git_path_unexpanded``, the hint
    names the expansion remedy, and the refusal carries NO destructive
    tail.
    """
    refusal = gate.check(
        "git -C $REPO commit -m x", cwd=str(non_repo_dir)
    )
    assert refusal is not None, (
        "the guard ALLOWED a commit-intent command whose git path holds an "
        "unexpanded variable"
    )
    line1, payload = _envelope(refusal)
    assert payload["ok"] is False
    assert payload["code"] == "git_path_unexpanded"
    assert payload["surface"] == "bash.exec"
    assert payload["detail"], "the envelope carries no detail"
    assert payload["hint"] == UNEXPANDED_HINT, (
        "the hint is not the pinned literal: " + repr(payload["hint"])
    )
    assert "expand" in payload["hint"], (
        "the hint does not name the expansion remedy: " + repr(payload["hint"])
    )
    assert RELOCATE_TAIL not in line1, (
        "the destructive tail rides on a benign cause: " + repr(line1)
    )


# ── L7 — the default-workdir resolution (a REGRESSION pin) ────────────────


class _FakeInstanceRepository:
    """The instance repository shape ``_get_project_workdir`` reads."""

    def __init__(self, project_id: str | None):
        self.project_id = project_id
        self.asked: list[str] = []

    def get(self, instance_id: str):
        from types import SimpleNamespace

        self.asked.append(instance_id)
        return SimpleNamespace(project_id=self.project_id)


class _FakeProjectRepository:
    """The project repository shape ``_get_project_workdir`` reads."""

    def __init__(self, main_directory: str | None):
        self.main_directory = main_directory
        self.asked: list[str] = []

    def get(self, project_id: str):
        from types import SimpleNamespace

        self.asked.append(project_id)
        return SimpleNamespace(main_directory=self.main_directory)


class _FakeManager:
    """The manager shape ``_get_project_workdir`` reads."""

    def __init__(self, project_id: str | None, main_directory: str | None):
        self._instance_repository = _FakeInstanceRepository(project_id)
        self._project_repository = _FakeProjectRepository(main_directory)


def test_l7_a_project_scoped_instance_resolves_to_the_project_directory():
    """The default workdir is the project's ``main_directory``.

    ``daemon/tools/instance.py`` — ``get_current_workdir()`` ->
    ``_get_project_workdir()`` -> the instance's ``project_id`` -> the
    project's ``main_directory``.  With NO workdir supplied, the
    workdir-aware wrapper fills exactly that.
    """
    from daemon.tools.instance import _get_project_workdir, _make_workdir_aware

    manager = _FakeManager("proj-1", "/some/project/dir")
    received: dict = {}

    def _tool(workdir=None):
        received["workdir"] = workdir
        return "ok"

    assert _get_project_workdir(manager, "inst-1") == "/some/project/dir"
    assert manager._instance_repository.asked == ["inst-1"]
    assert manager._project_repository.asked == ["proj-1"]

    wrapped = _make_workdir_aware(
        _tool, lambda: _get_project_workdir(manager, "inst-1")
    )
    assert wrapped(workdir=None) == "ok"
    assert received["workdir"] == "/some/project/dir", (
        "the wrapper did not fill the project's main_directory"
    )

    # an EMPTY workdir is the same null case.
    received.clear()
    assert wrapped(workdir="") == "ok"
    assert received["workdir"] == "/some/project/dir", (
        "the wrapper did not fill an empty workdir"
    )


def test_l7_an_explicit_workdir_is_not_overridden_by_the_wrapper():
    """An EXPLICIT workdir survives the wrapper untouched."""
    from daemon.tools.instance import _make_workdir_aware

    received: dict = {}

    def _tool(workdir=None):
        received["workdir"] = workdir
        return "ok"

    wrapped = _make_workdir_aware(_tool, lambda: "/default/project/dir")
    assert wrapped(workdir="/explicit/dir") == "ok"
    assert received["workdir"] == "/explicit/dir", (
        "the wrapper OVERRODE an explicit workdir"
    )
