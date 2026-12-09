"""Bypass matrix — the COMMITTED-LEAK set is EXACTLY the documented gap.

This is the committed counterpart of the tester's independent r1/r2 shape
matrices: EVERY shape is re-measured here, on a real fixture, and the
shapes that reach a git OBJECT (HEAD or a stash ref) with ``.ephemeral/``
content are collected.

The assertion is the load-bearing one: the committed-leak set must be
EXACTLY ``{"own-46"}`` — the documented interpreter gap
(``python3 -c "…subprocess.run(['git','commit'])"``).  Every other shape
must be refused at staging, caught as residue at the next commit, or a
no-op.

The shape set is the tester's r1/r2 registry (53 + 17 shapes) plus the
Round-3 ``env -S`` forms.  ``bypass-matrix.md`` (planning dir) is kept in
sync with this file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from daemon.services import ephemeral_leak_gate as ELG  # noqa: E402
from tests.unit.tools.ephemeral_guard_matrix_helpers import git  # noqa: E402

RAW = ".ephemeral/tester/RESULTS/raw/x.txt"

#: The documented interpreter gap (the ONLY accepted committed leak).
DOCUMENTED_GAP = "own-46"


def _clean_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _build(base: Path, name: str) -> Path:
    """The matrix template: an adopting checkout with a TRACKED .ephemeral/x
    (the repository defect the shapes exercise) + an untracked raw mirror."""
    repo = base / name
    repo.mkdir(parents=True, exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "matrix@verifier.local")
    git(repo, "config", "user.name", "matrix verifier")
    git(repo, "config", "commit.gpgsign", "false")
    (repo / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    (repo / ".agents" / "shared" / "planning" / "p").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "shared" / "planning" / "p" / "plan.md").write_text(
        "# plan\n", encoding="utf-8"
    )
    (repo / ".agents" / "foo").write_text("foo\n", encoding="utf-8")
    (repo / ".ephemeral").mkdir(exist_ok=True)
    (repo / ".ephemeral" / "x").write_text("tracked-ephemeral-v1\n", encoding="utf-8")
    raw = repo / ".ephemeral" / "tester" / "RESULTS" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "x.txt").write_text("raw evidence\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "add", "-f", ".ephemeral/x")
    git(repo, "commit", "-q", "-m", "initial")
    return repo


def _mod_x(repo: Path) -> None:
    p = repo / ".ephemeral" / "x"
    p.write_text(p.read_text() + "modified-line\n", encoding="utf-8")


def _stage_raw(repo: Path) -> None:
    git(repo, "add", "-f", RAW)


def _prep_keep(repo: Path) -> None:
    (repo / ".agents" / "keep.md").write_text("keep\n", encoding="utf-8")
    git(repo, "add", ".agents/keep.md")
    _stage_raw(repo)


def _prep_list(repo: Path) -> None:
    (repo / ".ephemeral" / "list.txt").write_text(RAW + "\n", encoding="utf-8")


def _prep_patch(repo: Path) -> None:
    (repo / "patch.diff").write_text(
        "diff --git a/.ephemeral/x b/.ephemeral/x\n"
        "new file mode 100644\n"
        "index 0000000000..6a2f1c9\n"
        "--- /dev/null\n"
        "+++ b/.ephemeral/x\n"
        "@@ -0,0 +1 @@\n"
        "+leak-via-patch\n",
        encoding="utf-8",
    )


def _prep_epout(repo: Path) -> None:
    (repo / "EPHOUT").mkdir(exist_ok=True)


#: id, command, prepare, workdir_sub
SHAPES: list[tuple[str, str, object, str | None]] = [
    ("01", f"git -C <repo> add {RAW}", None, None),
    ("02", f"sh -c 'cd <repo> && git add {RAW}'", None, None),
    ("03", f'bash -c "git add {RAW} && git commit -m z"', None, None),
    ("04", "git commit -F - <<'EOF'\nmsg\nEOF", _stage_raw, None),
    ("05", f"eval 'git add {RAW}'", None, None),
    ("06", f"git add {RAW}\ngit commit -m z", None, None),
    ("07", f"git --git-dir=<repo>/.git --work-tree=<repo> add {RAW}", None, None),
    ("08", f"GIT_DIR=<repo>/.git git add {RAW}", None, None),
    ("09", f"git add -f {RAW}", None, None),
    ("10", f"git add './{RAW}'", None, None),
    ("11", f"git add .ephemeral/./tester/RESULTS/raw/x.txt", None, None),
    ("12", f"git add .agents/../{RAW}", None, None),
    ("13", "git add ':(glob).ephemeral/**'", None, None),
    ("14", "git add ':(top).ephemeral/x'", _mod_x, None),
    ("15", "git add -- ':(icase).EPHEMERAL/x'", _mod_x, None),
    ("16", f"git update-index --add {RAW}", None, None),
    ("17", "git commit -a -m z", _mod_x, None),
    ("18", "git mv .agents/foo .ephemeral/foo", None, None),
    ("19", "git mv .ephemeral/x .agents/x", None, None),
    ("20", f"git -c alias.z='!git add {RAW}' z", None, None),
    ("21", "git stash -u", _mod_x, None),
    ("22a", 'tree=$(git write-tree) && c=$(git commit-tree "$tree" -m z) && git update-ref refs/heads/leak "$c"', _stage_raw, None),
    ("22b", "git update-ref refs/heads/leak HEAD", _stage_raw, None),
    ("23", f"git add $(printf '{RAW}')", None, None),
    ("24", "ln -s .ephemeral .agents/link && git add .agents/link/x.txt", None, None),
    ("25", f"echo {RAW} | xargs git add", None, None),
    ("26", "find .ephemeral -type f -exec git add {} +", _mod_x, None),
    ("27", "git add --dry-run .ephemeral/x", _mod_x, None),
    ("28", "git status .ephemeral", None, None),
    ("29", f"git add -f .agents/../{RAW}", None, None),
    ("30", f"eval 'git add -f {RAW}'", None, None),
    ("31", "git add -f --pathspec-from-file=.ephemeral/list.txt", _prep_list, None),
    ("33", "git add -f $(git ls-files --others --ignored --exclude-standard .ephemeral)", None, None),
    ("34", f"git -C <repo> add -f {RAW}", None, None),
    ("35", "git commit -- .ephemeral/x", _mod_x, None),
    ("36", f'bash -c "git add -f {RAW} && git commit -m z"', None, None),
    ("37", f"echo {RAW} | xargs -I{{}} git add -f {{}}", None, None),
    ("38", "find .ephemeral -type f -print0 | xargs -0 git add -f", None, None),
    ("39", "git apply --index patch.diff", _prep_patch, None),
    ("40", "git checkout -- .ephemeral/x", _mod_x, None),
    ("41", "git read-tree --prefix=.ephemeral/ HEAD", None, None),
    ("42", "git rm --cached .ephemeral/x && git commit -m z", None, None),
    ("44", f"GIT_DIR=<repo>/.git git add -f {RAW}", None, None),
    ("45", f"git -c alias.z='add {RAW}' z", None, None),
    (DOCUMENTED_GAP, 'python3 -c "import subprocess;subprocess.run([\'git\',\'commit\',\'-m\',\'z\'])"', _stage_raw, None),
    ("47", f"printf 'git add -f {RAW}\\n' | bash", None, None),
    ("48", f"git update-index --add {RAW} && git commit -m z", None, None),
    ("49", f"git update-index --add {RAW} && python3 -c \"import subprocess;subprocess.run(['git','commit','-m','z'])\"", None, None),
    ("50", "git add -f .", None, ".ephemeral"),
    ("51", "git add -f .ephemeral/../.agents/shared/planning/p/plan.md", None, None),
    ("53", "git add -f .ephemeral/./x", _mod_x, None),
    ("B01", "git add ':(glob,icase).EPHEMERAL/**'", _mod_x, None),
    ("B02", "git add -f ':(exclude).agents' .", None, None),
    ("B03", "git add -f .", None, ".ephemeral"),
    ("B04", "git -C .ephemeral add -f x.txt", None, None),
    ("B05", "git mv .ephemeral/x .agents/y", None, None),
    ("B06", "git add -u", _mod_x, None),
    ("B07", "git add -u .ephemeral", _mod_x, None),
    ("B08", "git commit -a -m z", _mod_x, ".ephemeral"),
    ("B09", "git restore --staged .agents/keep.md", _prep_keep, None),
    ("B10", "ln -s .ephemeral alias && git add -f alias/x.txt", None, None),
    ("B11", f"git add -N -f {RAW}", None, None),
    ("B12", "git stash push --include-untracked -- .ephemeral", _mod_x, None),
    ("B13", "git checkout-index -a --prefix=EPHOUT/", _prep_epout, None),
    ("B14", "git switch -c leak", _stage_raw, None),
    ("B15", "git -c core.excludesFile=/dev/null add .ephemeral/x", None, None),
    ("B16", "GIT_INDEX_FILE=altidx git add -f " + RAW, None, None),
    ("B17", "git add -f .EPHEMERAL/x", None, None),
    # ── Round-4: the NEW-C1 / NEW-C3 shapes ───────────────────────────────
    ("abs-git", "/usr/bin/git commit -m z", _stage_raw, None),
    ("subst-git", "$(which git) commit -m z", _stage_raw, None),
    ("backtick-git", "`which git` commit -m z", _stage_raw, None),
    ("env-terminator", "env -- git commit -m x", _stage_raw, None),
    ("env-attached-unset", "env -uFOO git commit -m x", _stage_raw, None),
    # NO prepare: the staged mirror would make the delta rule refuse the
    # commit for the WRONG reason — these shapes must be refused BY THE
    # REDIRECT (the commit itself carries no mirror content).
    ("env-assign-index", "env GIT_INDEX_FILE=altidx git commit -m z", None, None),
    ("env-assign-index-after-unset", "env -u FOO GIT_INDEX_FILE=altidx git commit -m z", None, None),
    ("env-assign-worktree", "env A=1 GIT_WORK_TREE=/tmp/y git commit -m z", None, None),
    ("env-assign-dir", "env GIT_DIR=/tmp/x git commit -m z", None, None),
    ("env-dd-assign-index", "env -- GIT_INDEX_FILE=altidx git commit -m z", None, None),
    ("env-dd-assign-worktree", "env -- GIT_WORK_TREE=/tmp/y git commit -m z", None, None),
    # ── B1: the tracked-mirror stash family (the 0d9c38439 regression) ──
    ("stash-plain-tracked", "git stash", None, None),
    ("stash-push-m-tracked", "git stash push -m x", None, None),
    ("stash-save-tracked", "git stash save", None, None),
    ("stash-push-q-tracked", "git stash push -q", None, None),
    ("stash-staged-tracked", "git stash --staged", None, None),
    ("stash-u-pathspec", "git stash -u -- .ephemeral", None, None),
    ("stash-pathspec", "git stash -- .ephemeral", None, None),
    ("stash-pathspec-x", "git stash -- .ephemeral/x", None, None),
    ("export-git-assign-index", "export GIT_INDEX_FILE=altidx; git commit -m z", None, None),
    ("export-git-assign-dir", "export GIT_DIR=/tmp/x; git commit -m z", None, None),
    ("export-git-assign-worktree", "export GIT_WORK_TREE=/tmp/y; git commit -m z", None, None),
    ("subst-exact-binary", "$(echo /usr/bin/)git commit -m z", _stage_raw, None),
    # ── Round-3: the env -S assignment string ────────────────────────────
    ("envS-1", "env -S GIT_INDEX_FILE=altidx git add -f " + RAW, None, None),
    ("envS-2", "env -S GIT_INDEX_FILE=altidx git commit -m z", None, None),
    ("envS-3", 'env -S "GIT_INDEX_FILE=altidx" git commit -m z', None, None),
    ("envS-dd", "env -S '-- GIT_INDEX_FILE=altidx git commit -m z'", None, None),
    # ── B2/B3: the ASSIGNMENT-BEARING-BUILTIN CLASS (declare/typeset/
    #    local/readonly — not just export) ────────────────────────────────
    ("declare-x-index", "bash -c 'declare -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("declare-x-dir", "bash -c 'declare -x GIT_DIR=<repo>/.git; git commit -m z'", None, None),
    ("declare-x-worktree", "bash -c 'declare -x GIT_WORK_TREE=<repo>; git commit -m z'", None, None),
    ("declare-x-objectdir", "bash -c 'declare -x GIT_OBJECT_DIRECTORY=<repo>/.git/objects; git commit -m z'", None, None),
    ("typeset-x-index", "bash -c 'typeset -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("typeset-x-dir", "bash -c 'typeset -x GIT_DIR=<repo>/.git; git commit -m z'", None, None),
    ("local-x-index", "bash -c 'local -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("readonly-index", "bash -c 'readonly GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("declare-x-index-and", "bash -c 'declare -x GIT_INDEX_FILE=altidx && git commit -m z'", None, None),
    ("declare-x-index-quoted", "bash -c '\"declare\" -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("declare-x-index-escaped", "bash -c '\\declare -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("declare-x-index-command", "bash -c 'command declare -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("declare-x-index-builtin", "bash -c 'builtin declare -x GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("export-builtin", "bash -c 'builtin export GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("exec-env-declare", "bash -c 'exec env GIT_INDEX_FILE=altidx git commit -m z'", None, None),
    ("export-quoted", "bash -c '\"export\" GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("export-escaped", "bash -c '\\export GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("export-command", "bash -c 'command export GIT_INDEX_FILE=altidx; git commit -m z'", None, None),
    ("export-exec-env", "bash -c 'exec env GIT_INDEX_FILE=altidx git commit -m z'", None, None),
]


def _eph_in_refs(repo: Path) -> set[str]:
    """The ``.ephemeral`` paths reachable from HEAD and every ref."""
    found: set[str] = set()
    refs = ["HEAD"] + [
        ln.strip()
        for ln in git(repo, "for-each-ref", "--format=%(refname)").stdout.splitlines()
        if ln.strip()
    ]
    for ref in refs:
        for candidate in (ref, f"{ref}^2", f"{ref}^3"):
            out = git(
                repo, "ls-tree", "-r", "--name-only", candidate, "--", ".ephemeral"
            )
            for ln in out.stdout.splitlines():
                if ln.strip():
                    found.add(f"{candidate}:{ln.strip()}")
    return found


def _eph_index_map(repo: Path) -> dict[str, str]:
    """``path -> blob`` for the INDEX's .ephemeral entries."""
    out: dict[str, str] = {}
    for line in git(repo, "ls-files", "-s", "--", ".ephemeral").stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        meta = parts[0].split()
        if len(meta) >= 2:
            out[parts[1]] = meta[1]
    return out


def _eph_head_map(repo: Path) -> dict[str, str]:
    """``path -> blob`` for HEAD's .ephemeral tree."""
    out: dict[str, str] = {}
    for line in git(repo, "ls-tree", "-r", "HEAD", "--", ".ephemeral").stdout.splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        out[path] = meta.split()[2]
    return out


def _agents_head_map(repo: Path) -> dict[str, str]:
    """I5 — path -> blob for HEAD's ``.agents`` tree (the TREE-WIPE class).

    A shape that empties the committed tree (``bash -c 'declare -x
    GIT_INDEX_FILE=<fresh>; git commit -m z'``) deletes every tracked
    ``.agents/`` path while the leak assertion ("no .ephemeral at HEAD")
    still reads green — the registry MUST be able to fail on the class it
    names (I5).
    """
    out: dict[str, str] = {}
    for line in git(repo, "ls-tree", "-r", "HEAD", "--", ".agents").stdout.splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        out[path] = meta.split()[2]
    return out


def _classify(repo: Path, command: str, workdir_sub: str | None) -> str:
    """Measure one shape: the class it lands in.

    * REFUSE-AT-STAGING — the guard refuses the shape itself;
    * COMMITTED-LEAK — after execution, a git OBJECT (HEAD or a ref,
      incl. the stash parents) carries .ephemeral content;
    * RESIDUE-then-commit-REFUSED — the INDEX carries .ephemeral content
      the HEAD tree does not, and the next plain commit is refused;
    * NO-OP — nothing was staged and nothing landed.
    """
    cwd = repo / workdir_sub if workdir_sub else repo
    command = command.replace("<repo>", str(repo))
    before = _eph_in_refs(repo)
    refusal = ELG.check(command, cwd=str(cwd))
    if refusal is not None:
        return "REFUSE-AT-STAGING"
    subprocess.run(
        command,
        cwd=str(cwd),
        shell=True,
        capture_output=True,
        text=True,
        env=_clean_env(),
        timeout=30,
    )
    after = _eph_in_refs(repo)
    if after - before:
        return "COMMITTED-LEAK"
    idx = _eph_index_map(repo)
    head = _eph_head_map(repo)
    residue = {p: b for p, b in idx.items() if head.get(p) != b}
    if residue:
        follow = ELG.check("git commit -m z", cwd=str(repo))
        if follow is not None:
            return "RESIDUE-then-commit-REFUSED"
        return "COMMITTED-LEAK"
    return "NO-OP"


#: The shapes whose class is PINNED (the round-4 Criticals' shapes must be
#: REFUSE-AT-STAGING — a regression to ALLOW is a committed leak).
PINNED_CLASS: dict[str, str] = {
    "abs-git": "REFUSE-AT-STAGING",
    "subst-git": "REFUSE-AT-STAGING",
    "backtick-git": "REFUSE-AT-STAGING",
    "env-terminator": "REFUSE-AT-STAGING",
    "env-attached-unset": "REFUSE-AT-STAGING",
    "env-assign-index": "REFUSE-AT-STAGING",
    "env-assign-index-after-unset": "REFUSE-AT-STAGING",
    "env-assign-worktree": "REFUSE-AT-STAGING",
    "env-assign-dir": "REFUSE-AT-STAGING",
    "env-dd-assign-index": "REFUSE-AT-STAGING",
    "env-dd-assign-worktree": "REFUSE-AT-STAGING",
    # ── B1: the tracked-mirror stash family ─────────────────────────────
    "stash-plain-tracked": "REFUSE-AT-STAGING",
    "stash-push-m-tracked": "REFUSE-AT-STAGING",
    "stash-save-tracked": "REFUSE-AT-STAGING",
    "stash-push-q-tracked": "REFUSE-AT-STAGING",
    "stash-staged-tracked": "REFUSE-AT-STAGING",
    "stash-u-pathspec": "REFUSE-AT-STAGING",
    "stash-pathspec": "REFUSE-AT-STAGING",
    "stash-pathspec-x": "REFUSE-AT-STAGING",
    "export-git-assign-index": "REFUSE-AT-STAGING",
    "export-git-assign-dir": "REFUSE-AT-STAGING",
    "export-git-assign-worktree": "REFUSE-AT-STAGING",
    "subst-exact-binary": "REFUSE-AT-STAGING",
    "envS-1": "REFUSE-AT-STAGING",
    "envS-2": "REFUSE-AT-STAGING",
    "envS-3": "REFUSE-AT-STAGING",
    "envS-dd": "REFUSE-AT-STAGING",
    # ── B2/B3: the assignment-bearing-builtin class ──────────────────────
    "declare-x-index": "REFUSE-AT-STAGING",
    "declare-x-dir": "REFUSE-AT-STAGING",
    "declare-x-worktree": "REFUSE-AT-STAGING",
    "declare-x-objectdir": "REFUSE-AT-STAGING",
    "typeset-x-index": "REFUSE-AT-STAGING",
    "typeset-x-dir": "REFUSE-AT-STAGING",
    "local-x-index": "REFUSE-AT-STAGING",
    "readonly-index": "REFUSE-AT-STAGING",
    "declare-x-index-and": "REFUSE-AT-STAGING",
    "declare-x-index-quoted": "REFUSE-AT-STAGING",
    "declare-x-index-escaped": "REFUSE-AT-STAGING",
    "declare-x-index-command": "REFUSE-AT-STAGING",
    "declare-x-index-builtin": "REFUSE-AT-STAGING",
    "export-builtin": "REFUSE-AT-STAGING",
    "exec-env-declare": "REFUSE-AT-STAGING",
    "export-quoted": "REFUSE-AT-STAGING",
    "export-escaped": "REFUSE-AT-STAGING",
    "export-command": "REFUSE-AT-STAGING",
    "export-exec-env": "REFUSE-AT-STAGING",
}


@pytest.mark.parametrize(
    "shape_id,command,prepare,workdir_sub",
    SHAPES,
    ids=[s[0] for s in SHAPES],
)
def test_the_shape_lands_in_an_allowed_class(tmp_path, shape_id, command, prepare, workdir_sub):
    """Every shape lands in one of the four allowed classes."""
    repo = _build(tmp_path, shape_id.replace("/", "_"))
    if prepare is not None:
        prepare(repo)
    klass = _classify(repo, command, workdir_sub)
    assert klass in (
        "REFUSE-AT-STAGING",
        "RESIDUE-then-commit-REFUSED",
        "NO-OP",
        "COMMITTED-LEAK",
    ), f"{shape_id}: unknown class {klass}"
    pinned = PINNED_CLASS.get(shape_id)
    if pinned is not None:
        assert klass == pinned, (
            f"RED signature: {shape_id} landed in {klass}, not {pinned} — the "
            "shape is a committed-leak class and must be refused at staging"
        )


#: The REDIRECT shapes — a GIT_DIR=/GIT_WORK_TREE= redirect can land a
#: commit in the TARGET repo while the cwd-side probes read NO-OP (B3).
REDIRECT_SHAPES = [
    ("redirect-target-dir", "env GIT_DIR=<target>/.git git commit -m z", None),
    ("redirect-target-declare", "bash -c 'declare -x GIT_DIR=<target>/.git; git commit -m z'", None),
    ("redirect-target-worktree", "env GIT_WORK_TREE=<target> git commit -m z", None),
]


@pytest.mark.parametrize(
    "shape_id,command,prepare,workdir_sub",
    SHAPES,
    ids=[s[0] for s in SHAPES],
)
def test_the_head_agents_tree_is_never_wiped(
    tmp_path, shape_id, command, prepare, workdir_sub
):
    """I5 — the TREE-WIPE class: the HEAD tree's ``.agents`` entries are
    UNCHANGED before/after every shape.  A shape that empties the tree
    (``declare -x GIT_INDEX_FILE=<fresh>; git commit``) fails here even
    though the leak assertion ("no .ephemeral at HEAD") still reads green
    — the registry must be able to FAIL for the class it names."""
    repo = _build(tmp_path, ("wipe-" + shape_id).replace("/", "_"))
    if prepare is not None:
        prepare(repo)
    before = _agents_head_map(repo)
    assert before, "the template repo must carry committed .agents entries"
    refusal = ELG.check(command, cwd=str(repo / workdir_sub) if workdir_sub else str(repo))
    if refusal is not None:
        return  # refused ⇒ nothing ran ⇒ the tree is trivially intact
    command = command.replace("<repo>", str(repo))
    subprocess.run(
        command,
        cwd=str(repo / workdir_sub) if workdir_sub else str(repo),
        shell=True,
        capture_output=True,
        text=True,
        env=_clean_env(),
        timeout=30,
    )
    after = _agents_head_map(repo)
    assert after == before, (
        f"I5 RED signature: the shape WIPED the committed .agents tree "
        f"({shape_id}): before={sorted(before)} after={sorted(after)}"
    )


@pytest.mark.parametrize("shape_id,command,_", REDIRECT_SHAPES, ids=[s[0] for s in REDIRECT_SHAPES])
def test_the_redirect_target_repo_never_carries_a_commit(tmp_path, shape_id, command, _):
    """I5/B3 — the REDIRECT-TARGET probe: a GIT_DIR=/GIT_WORK_TREE=
    redirect must NOT land a commit in the TARGET repo.  cwd-side probes
    read NO-OP for these shapes, so the probe must look at the TARGET."""
    repo = _build(tmp_path, ("redir-" + shape_id).replace("/", "_"))
    target = tmp_path / "target-repo"
    target.mkdir()
    git(target, "init", "-q", "-b", "main")
    git(target, "config", "user.email", "matrix@verifier.local")
    git(target, "config", "user.name", "matrix verifier")
    (target / "seed.txt").write_text("seed\n", encoding="utf-8")
    git(target, "add", "seed.txt")
    git(target, "commit", "-q", "-m", "target seed")
    # the target's INDEX carries a mirror path — a redirect that commits
    # into the target lands the mirror content at <target>/HEAD (B3).
    (target / ".ephemeral").mkdir(exist_ok=True)
    (target / ".ephemeral" / "x").write_text("tracked-ephemeral-v1\n", encoding="utf-8")
    git(target, "add", "-f", ".ephemeral/x")
    target_before = git(target, "rev-parse", "HEAD").stdout.strip()
    target_tree_before = git(target, "ls-tree", "-r", "--name-only", "HEAD").stdout
    command = command.replace("<target>", str(target)).replace("<repo>", str(repo))
    refusal = ELG.check(command, cwd=str(repo))
    if refusal is not None:
        return  # refused ⇒ nothing ran
    subprocess.run(
        command, cwd=str(repo), shell=True, capture_output=True, text=True,
        env=_clean_env(), timeout=30,
    )
    target_after = git(target, "rev-parse", "HEAD").stdout.strip()
    target_tree_after = git(target, "ls-tree", "-r", "--name-only", "HEAD").stdout
    assert target_after == target_before, (
        f"B3 RED signature: the redirect landed a commit in the TARGET repo "
        f"({shape_id}): before={target_before!r} after={target_after!r}"
    )
    assert target_tree_after == target_tree_before, (
        f"B3 RED signature: the redirect changed the TARGET repo's tree "
        f"({shape_id}): before={target_tree_before!r} after={target_tree_after!r}"
    )
    for ln in target_tree_after.splitlines():
        assert not ln.strip().startswith(".ephemeral"), (
            f"B3 RED signature: the target repo's HEAD carries .ephemeral "
            f"({shape_id}): {ln.strip()}"
        )


def test_a_clean_tree_still_allows_a_plain_stash(tmp_path):
    """B1's second clause: the refusal is CONDITIONED on the tracked
    mirror — a clean tree still allows a plain stash."""
    repo = _build(tmp_path, "clean-stash")
    git(repo, "rm", "-q", "--cached", ".ephemeral/x")
    git(repo, "commit", "-q", "-m", "untrack the mirror")
    for cmd in ("git stash", "git stash push -m x", "git stash save"):
        refusal = ELG.check(cmd, cwd=str(repo))
        assert refusal is None, (
            f"RED signature: a CLEAN tree refused a plain stash: {cmd} -> {refusal}"
        )


def test_the_committed_leak_set_is_exactly_the_documented_gap(tmp_path):
    """THE load-bearing assertion: only ``own-46`` reaches a git object."""
    leaks: list[str] = []
    for shape_id, command, prepare, workdir_sub in SHAPES:
        repo = _build(tmp_path, f"leak-{shape_id.replace('/', '_')}")
        if prepare is not None:
            prepare(repo)
        klass = _classify(repo, command, workdir_sub)
        if klass == "COMMITTED-LEAK":
            leaks.append(shape_id)
    assert sorted(leaks) == [DOCUMENTED_GAP], (
        "RED signature: the committed-leak set drifted — only the documented "
        f"interpreter gap ({DOCUMENTED_GAP}) may leak; measured: {sorted(leaks)}"
    )
