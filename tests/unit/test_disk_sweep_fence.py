"""Unit pins for the disk-sweep REGISTRATION FENCE
(scripts/maintenance/disk_sweep_fence.sh).

The fence is the structural defence against a repeat of /tmp/wt-base-c2
(2026-12-01): a REGISTERED, DIRTY worktree deleted by a class rule that
carried NO git-worktree-registration membership check.

HARD RULE (mission carve-out, honored verbatim):
  * EVERY fixture is built under a fresh mktemp dir, with umask 077 and a
    FAKE HOME. We NEVER touch /home/nea, the real repos, or the install tree.
  * --root/--repo are passed EXPLICITLY in every invocation so the script's
    DEFAULT roots (/home/nea, /home/nea/Code) are never used by a test.
  * We never chdir into a candidate (the git -C cwd trap).
  * Fake repos are built with git init inside the fixture; fake worktrees
    are registered with git worktree add inside the fixture.
"""

from __future__ import annotations

import os
import hashlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

_NEA_HOST = Path("/home/nea").is_dir()
_nea_only = pytest.mark.skipif(not _NEA_HOST, reason="nea-host protected paths absent on this host (Mac)")
FENCE = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_fence.sh"
LANE_DISK_SWEEP_PATH = REPO_ROOT / "agents" / "maintenancer" / "skills-template" / "lane-disk-sweep.md"

SCRUBBED_VARS = ("DISK_SWEEP_FENCE_ROOTS", "HOME", "DISK_SWEEP_FENCE_HOST", "DISK_SWEEP_FENCE_HOST_FACTS", "DISK_SWEEP_FENCE_LIVE_COMMISSIONS", "DISK_SWEEP_FENCE_LIVE_COMMISSIONS_FILE", "DISK_SWEEP_FENCE_LSOFF_TIMEOUT", "DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT")


def _base_env(home: Path, extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED_VARS}
    env["HOME"] = str(home)
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"
    env.setdefault("DISK_SWEEP_FENCE_HOST", "mac")
    env.setdefault("DISK_SWEEP_FENCE_HOST_FACTS", str(REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"))
    if extra:
        env.update(extra)
    return env


def run_fence(args, home, extra_env=None, timeout=60):
    return subprocess.run(
        [str(FENCE), *args],
        env=_base_env(home, extra_env),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def without_timestamp(stdout):
    """Drop the ONE wall-clock line of the receipt.

    The receipt carries `# timestamp=` (MINOR 4): two invocations a second
    apart MUST differ THERE. Everything else - every row, every counter,
    every flag - must stay byte-identical, so the identity pins compare
    this projection. Accepts bytes or str (the identity pins capture
    bytes; the receipt tests read text).
    """
    if isinstance(stdout, bytes):
        out = stdout.decode("utf-8", "replace")
    else:
        out = stdout
    return "\n".join(
        ln for ln in out.split("\n") if not ln.startswith("# timestamp=")
    )


def rows(stdout: str) -> list[str]:
    """Classify/actions DATA rows: skip '#' summary lines and the header row."""
    out = []
    # split on "\n" ONLY: str.splitlines() also splits on "\r", which would
    # HIDE a CR that survived ingestion (that is exactly the B4 shape).
    for ln in stdout.split("\n"):
        if not ln.strip():
            continue
        if ln.startswith("#"):
            continue
        if ln.startswith("F4_registration\t"):
            continue
        out.append(ln)
    return out


def git(*args, cwd=None, check=True):
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=check,
    )


@pytest.fixture()
def fx(tmp_path: Path):
    # umask 077 for everything we create
    old = os.umask(0o077)
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    yield tmp_path, home, root
    os.umask(old)


def make_repo(root: Path, name="repo") -> Path:
    repo = root / name
    repo.mkdir(parents=True, exist_ok=True)
    git("init", "-q", "--template=", str(repo))
    # one subprocess instead of three (config via -c)
    git("-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-q", "--allow-empty", "-m", "x")
    return repo


# ─── 1. .git is a FILE ⇒ refused (linked worktree) ─────────────────────────
def test_linked_worktree_refused(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    lines = rows(r.stdout)
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "REFUSED_LINKED_WORKTREE", parts
    assert parts[1] == "git_is_file", parts


# ─── 2. registered worktree ⇒ refused ───────────────────────────────────────
def test_registered_worktree_refused(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    # The repo's own path is a registered worktree (it lists itself) and its
    # .git is a DIRECTORY, so rule (i) does not fire and rule (ii) does.
    cands = root / "cands.txt"
    cands.write_text(str(repo) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    lines = rows(r.stdout)
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[1] == "registered_worktree", parts


# ─── 3. plain scratch ⇒ FENCE_OK ────────────────────────────────────────────
def test_plain_scratch_approved(fx):
    tmp, home, root = fx
    # B1: an empty repo set refuses EVERY candidate, so this test needs a
    # non-empty derived repo set to prove the plain-scratch clear.
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    lines = rows(r.stdout)
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "FENCE_OK", parts
    assert parts[1] == "ok", parts


# ─── 4. refusal present in the actions/receipt log ──────────────────────────
def test_refusal_in_actions_log(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    r = run_fence(
        ["--actions-lines", "--candidates", str(cands), "--root", str(root), "--class", "base-extract-clone"],
        home,
    )
    assert r.returncode == 4, r.stderr
    assert r.stdout.strip() != "", "expected a refusal line"
    # format check
    for ln in rows(r.stdout):
        if not ln.strip():
            continue
        assert re.match(
            r"^\S+ FENCE class=\S+ path=\S+ verdict=REFUSED_[A-Z_]+ reason=\S+$", ln
        ), ln
    assert "FENCE_OK" not in r.stdout
    # the receipt log is a REPLAY of the fence's actions lines, so the
    # assertion must be about the FENCE's output (cross-field: the path field
    # is the fixture's worktree - produced by the FIXTURE, not the fence -
    # and the verdict field is the fence's own decision), not merely about
    # bytes the test itself wrote into the file.
    log = root / "actions.log"
    with log.open("a") as f:
        f.write(r.stdout)
    content = log.read_text()
    replayed = [ln for ln in content.splitlines() if ln.strip()]
    assert len(replayed) == len(rows(r.stdout))
    for ln in replayed:
        m = re.match(r"^\S+ FENCE class=\S+ path=(\S+) verdict=(\S+) reason=(\S+)$", ln)
        assert m, ln
        assert m.group(1) == str(wt), ln
        assert m.group(2) == "REFUSED_LINKED_WORKTREE", ln
        assert m.group(3) == "git_is_file", ln


# ─── 5. repo-set derivation INCLUDES Code/vkey ──────────────────────────────
def test_repo_set_includes_vkey(fx):
    tmp, home, root = fx
    # fixture root <tmp>/Code/vkey (a real git init repo)
    vkey = root / "Code" / "vkey"
    vkey.mkdir(parents=True)
    git("init", "-q", "--template=", str(vkey))
    git("-C", str(vkey), "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-q", "--allow-empty", "-m", "x")
    r = run_fence(["--repos", "--root", str(root), "--max-depth", "3"], home)
    assert r.returncode == 0, r.stderr
    assert str(vkey) in r.stdout, r.stdout


def test_default_roots_include_code():
    # static assertion: read the script text, no filesystem access
    text = FENCE.read_text()
    assert "/home/nea/Code" in text


# ─── 6. unreadable repo ⇒ fail closed ───────────────────────────────────────
def test_unreadable_repo_fail_closed(fx):
    tmp, home, root = fx
    # a .git that is not a valid repo
    bad = root / "badrepo"
    bad.mkdir()
    (bad / ".git").mkdir()
    (bad / ".git" / "config").write_text("garbage\n")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 3, r.stderr
    lines = rows(r.stdout)
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ─── 7. read-only by construction (static) ──────────────────────────────────
def test_read_only_by_construction():
    text = FENCE.read_text()
    # Scope the forbidden-token check to CODE only (strip comment lines), so
    # the guard tests the code, not the header prose (MINOR-7).
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    code = "\n".join(code_lines)
    # Single-word COMMAND tokens are matched WHOLE-WORD, so the guard does
    # not cry wolf on a word that merely ENDS in a token: "form"/"warm"/
    # "confirm"/"perform"/"transform" are NOT the rm command. A whole-word
    # match still catches every real invocation shape - `rm x`, `rm -rf x`,
    # `$(rm x)`, `; rm x`, `/bin/rm x` (the leading char is not a word char).
    for tok in ["rm", "mv", "cp", "dd", "chmod", "truncate", "mktemp"]:
        pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(tok) + r"(?![A-Za-z0-9_])")
        m = pat.search(code)
        assert m is None, (
            f"forbidden command token present in code: {tok!r} near "
            f"{code[max(0, m.start() - 25):m.end() + 25]!r}"
        )
    # Multi-token entries keep their literal substring matching.
    for tok in ["git worktree remove", "git clean", "-delete", "-exec"]:
        assert tok not in code, f"forbidden token present in code: {tok!r}"
    # no output redirection to a file path (only stdout/stderr)
    # allow >&2 and >&1; flag any '>' followed by a path-ish target
    for m in re.finditer(r">\s*[$\"'/]", code):
        seg = m.group(0)
        if ">&" not in seg:
            assert False, f"output redirection to file path found: {seg!r}"


# ─── 8. actions-line format ─────────────────────────────────────────────────
def test_actions_line_format(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    r = run_fence(["--actions-lines", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    assert "FENCE_OK" not in r.stdout
    for ln in rows(r.stdout):
        if not ln.strip():
            continue
        assert re.match(
            r"^\S+ FENCE class=\S+ path=\S+ verdict=REFUSED_[A-Z_]+ reason=\S+$", ln
        ), ln


# ─── extra: missing candidates file ⇒ exit 3 ─────────────────────────────────
def test_missing_candidates_file_exit_3(fx):
    tmp, home, root = fx
    r = run_fence(
        ["--classify", "--candidates", str(root / "nope.txt"), "--root", str(root)],
        home,
    )
    assert r.returncode == 3


# ─── extra: exec bit set ─────────────────────────────────────────────────────
def test_exec_bit_set():
    assert FENCE.exists()
    assert os.access(FENCE, os.X_OK)


# ─── extra: git missing ⇒ all refused ────────────────────────────────────────
def test_git_missing_all_refused(fx):
    tmp, home, root = fx
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    # PATH without git
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut", "dirname", "timeout", "date", "grep", "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"PATH": str(bindir)},
    )
    assert r.returncode == 3, r.stderr
    lines = rows(r.stdout)
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    assert parts[1] == "enumeration_error:git_missing", parts


# ─── census is NOT a membership source ───────────────────────────────────────
def test_census_not_membership_source(fx):
    tmp, home, root = fx
    # a real repo (so it gets derived)
    repo = make_repo(root, "repo")
    subdir = repo / "subdir"
    subdir.mkdir()
    # (a) B2: a census path with NO repo ancestor is UNRESOLVABLE - the fence
    #     refuses the affected candidates (never narrows silently).
    gone = root / "definitely_gone_path"
    assert not gone.exists()
    census_gone = root / "census_gone.txt"
    census_gone.write_text('{"path": "%s"}\n' % str(gone))
    cands_gone = root / "cands_gone.txt"
    cands_gone.write_text(str(gone) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands_gone), "--root", str(root),
         "--census", str(census_gone)],
        home,
    )
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    assert parts[1] == "enumeration_error:census_unresolved", parts
    # (b) the census is NOT a MEMBERSHIP source: a census entry naming a
    #     repo-anchored path does NOT refuse an UNRELATED candidate (the
    #     membership refusal comes only from `git worktree list
    #     --porcelain`, never from the census).
    census = root / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(subdir))
    outside = root / "outside_dir"
    outside.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(outside) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    assert r.returncode == 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "FENCE_OK", parts
    # M9(c): the census's ONLY role is to ADD REPOS - proven with an EMPTY
    # root so ONLY the census can put the repo into the derived set (a
    # --root that contains the repo would make this assertion vacuous).
    empty_root = tmp / "emptyroot"
    empty_root.mkdir()
    census2 = root / "census2.txt"
    census2.write_text('{"path": "%s"}\n' % str(repo))
    r2 = run_fence(
        ["--repos", "--root", str(empty_root), "--census", str(census2)],
        home,
    )
    assert str(repo) in r2.stdout, r2.stdout
    # and with NO census at all, the same empty root derives NOTHING
    r3 = run_fence(["--repos", "--root", str(empty_root)], home)
    assert str(repo) not in r3.stdout, r3.stdout


# ─── stdin equivalence: file vs stdin ────────────────────────────────────────
def test_stdin_invocation_identical_to_file_invocation(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{wt}\n{repo}\n{scratch}\n")
    env = _base_env(home)
    args = ["classify", str(cands), "--root", str(root)]
    p_file = subprocess.run(
        ["sh", str(FENCE), *args],
        env=env, capture_output=True, timeout=60,
    )
    with FENCE.open("rb") as fh:
        p_stdin = subprocess.run(
            ["sh", "-s", "--", *args],
            stdin=fh, env=env, capture_output=True, timeout=60,
        )
    assert p_file.returncode == p_stdin.returncode, (p_file.returncode, p_stdin.returncode)
    # the ONLY difference allowed is the receipt's wall-clock timestamp
    assert without_timestamp(p_file.stdout) == without_timestamp(p_stdin.stdout), (
        p_file.stdout, p_stdin.stdout)
    assert p_file.stderr == p_stdin.stderr, (p_file.stderr, p_stdin.stderr)


# ─── stdin from a git object ────────────────────────────────────────────────
def test_stdin_invocation_from_git_object(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    rel = "scripts/maintenance/disk_sweep_fence.sh"
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(FENCE.read_bytes())
    git("-C", str(repo), "add", rel)
    git("-C", str(repo), "commit", "-q", "-m", "add fence")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    env = _base_env(home)
    show = subprocess.run(
        ["git", "-C", str(repo), "show", f"HEAD:{rel}"],
        capture_output=True, check=True,
    )
    p = subprocess.run(
        ["sh", "-s", "--", "classify", str(cands), "--root", str(root)],
        input=show.stdout, env=env, capture_output=True, timeout=60,
    )
    assert p.returncode == 0, p.stderr
    lines = rows(p.stdout.decode())
    assert len(lines) == 1
    parts = lines[0].split("\t")
    assert parts[0] == "FENCE_OK", parts


# ─── actions-lines via stdin shape ───────────────────────────────────────────
def test_actions_lines_via_stdin_matches_shape(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    env = _base_env(home)
    with FENCE.open("rb") as fh:
        p = subprocess.run(
            ["sh", "-s", "--", "actions-lines", str(cands), "--root", str(root)],
            stdin=fh, env=env, capture_output=True, timeout=60,
        )
    assert p.returncode == 4, p.stderr
    for ln in p.stdout.decode().splitlines():
        if not ln.strip():
            continue
        assert re.match(
            r"^\S+ FENCE class=\S+ path=\S+ verdict=REFUSED_[A-Z_]+ reason=\S+$", ln
        ), ln


# ─── positional and flag forms agree ────────────────────────────────────────
def test_positional_and_flag_forms_agree(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{wt}\n{repo}\n{scratch}\n")
    env = _base_env(home)
    p_pos = subprocess.run(
        ["sh", str(FENCE), "classify", str(cands), "--root", str(root)],
        env=env, capture_output=True, timeout=60,
    )
    p_flag = subprocess.run(
        ["sh", str(FENCE), "--classify", "--candidates", str(cands), "--root", str(root)],
        env=env, capture_output=True, timeout=60,
    )
    assert p_pos.returncode == p_flag.returncode
    assert without_timestamp(p_pos.stdout) == without_timestamp(p_flag.stdout)
    assert p_pos.stderr == p_flag.stderr


# ─── Binding 3: the script never reads stdin ────────────────────────────────
def test_script_never_reads_stdin(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{wt}\n{scratch}\n")
    env = _base_env(home)
    args = ["classify", str(cands), "--root", str(root)]
    with open(os.devnull, "rb") as devnull:
        pa = subprocess.run(
            ["sh", str(FENCE), *args],
            stdin=devnull, env=env, capture_output=True, timeout=60,
        )
    sentinel = root / "sentinel.txt"
    sentinel.write_text("GARBAGE ON STDIN\n")
    with sentinel.open("rb") as sf:
        pb = subprocess.run(
            ["sh", str(FENCE), *args],
            stdin=sf, env=env, capture_output=True, timeout=60,
        )
    with FENCE.open("rb") as fh:
        pc = subprocess.run(
            ["sh", "-s", "--", *args],
            stdin=fh, env=env, capture_output=True, timeout=60,
        )
    assert pa.returncode == pb.returncode == pc.returncode
    # the ONLY difference allowed is the receipt's wall-clock timestamp
    assert without_timestamp(pa.stdout) == without_timestamp(pb.stdout) \
        == without_timestamp(pc.stdout)
    assert pa.stderr == pb.stderr == pc.stderr
    text = FENCE.read_text()
    assert text.count("cat -") == 0


# ─── exit code: refusal run exits 4 ─────────────────────────────────────────
def test_refusal_run_exits_4(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr


# ─── exit code: mixed run exits 4 ───────────────────────────────────────────
def test_mixed_run_exits_4(fx):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{wt}\n{scratch}\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr


# ─── B1 named fixtures (CASE-1/2/3/1R) ───────────────────────────────────────
def test_b1_case1_false_positive_guard(fx):
    tmp, home, root = fx
    repo = make_repo(root, "foo")
    foobar = root / "foobar"
    foobar.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(foobar) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "FENCE_OK", parts
    # column 3 is the candidate AS WRITTEN
    assert parts[2] == str(foobar), parts


def test_b1_case2_trailing_slash_refused(fx):
    tmp, home, root = fx
    repo = make_repo(root, "foo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "foo") + "/\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    # column 3 is the candidate AS WRITTEN (the trailing slash is kept)
    assert parts[2] == str(root / "foo") + "/", parts


def test_b1_case3_descendant_refused(fx):
    tmp, home, root = fx
    repo = make_repo(root, "foo")
    (root / "foo" / "bar").mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(root / "foo" / "bar") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    # M2': the REASON is pinned, not only the verdict - a membership check
    # mutated to equality-only (the descendant no longer matches) must go
    # RED here, not stay green on the verdict alone.
    assert parts[1] == "registered_worktree", parts
    # column 3 is the candidate AS WRITTEN
    assert parts[2] == str(root / "foo" / "bar"), parts


def test_b1_case1r_prefix_of_registered(fx):
    """CASE-1R: a RAW STRING PREFIX of a registered path is not membership.

    The candidate is `<root>/fo` and the registered worktree is `<root>/foo`:
    the registered path starts with the candidate's STRING, but NOT with
    `cand + "/"` - so the component-wise check must not match. This is the
    false-positive guard for a naive string-prefix comparison.

    (The fixture changed with the M1 ruling: `<root>` - a COMPONENT-WISE
    ANCESTOR of the registered `<root>/foo` - is now refused by the
    ancestor clause, so it no longer belongs to this test. The ancestor
    shape is pinned by test_m1_ancestor_of_registered_worktree_is_refused.)
    """
    tmp, home, root = fx
    repo = make_repo(root, "foo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "fo") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "FENCE_OK", parts
    # column 3 is the candidate AS WRITTEN
    assert parts[2] == str(root / "fo"), parts


# ─── M1: unattributable candidate refused (verdict column) ───────────────────
def test_m1_out_of_root_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text("/totally/outside/path\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    assert parts[1] == "enumeration_error:not_root_attributed", parts


# ─── M2a: protected set ──────────────────────────────────────────────────────
def test_m2_protected_archive_root(fx):
    tmp, home, root = fx
    # a non-empty derived repo set keeps the refusal at exit 4 (not 3)
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text("/home/nea/reclaim-archive\n")
    # The nea protected set is pinned from the SHIPPED facts file with an
    # EXPLICIT --host: the refusal is a LEXICAL comparison, so the path
    # does not have to exist on the host that runs the test. The test is
    # therefore host-INDEPENDENT (it used to be skipped on every host but
    # nea, and it lost its coverage there).
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--host", "nea", "--host-facts",
         str(REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts")],
        home,
    )
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_PROTECTED", parts
    assert parts[1] == "protected_path", parts


def test_m2_protected_qcow2_name(fx):
    tmp, home, root = fx
    # a non-empty derived repo set keeps the refusal at exit 4 (not 3)
    make_repo(root, "repo")
    (root / "x.qcow2").write_text("x")
    cands = root / "cands.txt"
    cands.write_text(str(root / "x.qcow2") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_PROTECTED", parts


def test_m2_protected_system_img_name(fx):
    tmp, home, root = fx
    # a non-empty derived repo set keeps the refusal at exit 4 (not 3)
    make_repo(root, "repo")
    (root / "system.img").write_text("x")
    cands = root / "cands.txt"
    cands.write_text(str(root / "system.img") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_PROTECTED", parts


# ─── ROUND 2 (G1): the "\r" idiom must not truncate an "r"-terminated record ──
def test_r_terminated_protected_path_is_refused(fx):
    """A protected path ENDING IN "r" must stay whole.

    The old idiom ``${_hf_line%\\r}`` stripped a LITERAL "r" (inside a
    parameter-expansion pattern a backslash escapes the next character), so
    the protected path lost its last character and the candidate under it
    came back FENCE_OK - a silently narrowed protected set with status=ok.
    """
    tmp, home, root = fx
    protected = root / "protected-dir"          # the name ENDS in "r"
    protected.mkdir()
    (protected / "keep").write_text("x")
    facts = tmp / "facts"
    facts.write_text(
        "host testhost\nprotected testhost %s\nroot testhost %s\n" % (protected, root)
    )
    # a non-empty derived repo set keeps the refusal at exit 4 (not 3)
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(protected / "keep") + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--host", "testhost", "--host-facts", str(facts)],
        home,
    )
    assert r.returncode == 4, (r.returncode, r.stderr)
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_PROTECTED", parts
    assert parts[1] == "protected_path", parts
    # the receipt publishes the WHOLE protected path - never a truncated one
    flags = [l for l in r.stdout.split("\n") if l.startswith("# flags:")]
    assert flags, r.stdout
    assert "--protected %s" % protected in flags[0], flags[0]


def test_r_terminated_host_key_resolves(fx, monkeypatch):
    """A host key ENDING IN "r" must resolve - sh dump and Python AGREE.

    The old idiom rewrote ``host near`` into ``host nea``: the two parsers
    then resolved DIFFERENT hosts for the SAME file.
    """
    tmp, home, root = fx
    facts = tmp / "facts"
    facts.write_text("host near\nprotected near /p\n")
    r = run_fence(
        ["--print-host-facts", "near", "--host-facts", str(facts)],
        home,
    )
    assert r.returncode == 0, (r.returncode, r.stderr)
    assert "status=ok" in r.stdout, r.stdout
    assert "canonical=near" in r.stdout, r.stdout
    # the daemon-side parser resolves the SAME host and the SAME protected set
    import importlib
    from daemon.services.disk_watchdog import fences as fmod
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", "near")
    importlib.reload(fmod)
    try:
        protected, status = fmod._parse_host_facts("near")
    finally:
        # the module resolves its host facts at IMPORT time: restore it on
        # the AMBIENT env, or the session's module state leaks.
        monkeypatch.undo()
        importlib.reload(fmod)
    assert status == "ok", status
    assert protected == ("/p",), protected


# ─── M3: census linked worktree repo derived ──────────────────────────────────
def test_m3_census_linked_worktree_repo_derived(fx):
    tmp, home, root = fx
    repo = make_repo(tmp, "repo")
    wt = tmp / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    empty_root = tmp / "emptyroot"
    empty_root.mkdir()
    census = tmp / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(wt))
    r = run_fence(["--repos", "--root", str(empty_root), "--census", str(census)], home)
    assert r.returncode == 0, r.stderr
    assert str(repo) in r.stdout, r.stdout


# ─── M4: discovery timeout ────────────────────────────────────────────────────
def test_m4_discovery_timeout_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "git", "realpath", "readlink",
              "sleep", "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    # fake find that hangs (exec so `timeout` kills the sleep itself)
    try:
        (bindir / "find").unlink()
    except FileNotFoundError:
        pass
    (bindir / "find").write_text("#!/bin/sh\nexec sleep 60\n")
    os.chmod(bindir / "find", 0o755)
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    t0 = time.monotonic()
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--discovery-timeout", "1"],
        home,
        extra_env={"PATH": str(bindir)},
        timeout=30,
    )
    elapsed = time.monotonic() - t0
    # the knob was taken
    assert "# discovery timeout: 1" in r.stderr, r.stderr
    # the knob ACTUALLY bounded the wait (teeth: an ignored knob waits 30s)
    assert elapsed < 15, f"discovery timeout override ignored: {elapsed:.2f}s"
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ─── malformed porcelain ──────────────────────────────────────────────────────
def test_malformed_porcelain_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "git", "realpath", "readlink",
              "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    (bindir / "git").write_text(
        '#!/bin/sh\ncase "$*" in *"worktree"*"list"*"porcelain"*) '
        'printf "garbage without worktree prefix\\n"; exit 0 ;; esac\n'
        'exec /usr/bin/git "$@"\n'
    )
    os.chmod(bindir / "git", 0o755)
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"PATH": str(bindir)},
    )
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ─── unstat-able candidate (permission-denied parent) ────────────────────────
def test_unstatable_candidate_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    secret = root / "secret"
    secret.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(secret / "cand") + "\n")
    os.chmod(secret, 0)
    try:
        r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
        assert r.returncode == 3, r.stderr
        parts = rows(r.stdout)[0].split("\t")
        assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    finally:
        os.chmod(secret, 0o700)


# ─── B2: marker integrity (three-step normalisation chain since v1.2.0) ──────
def test_lane_disk_sweep_marker_integrity():
    path = LANE_DISK_SWEEP_PATH
    text = path.read_text()
    # (a) two-step normalisation stated, not one-step
    assert "Two-step" in text
    assert "strip this BEGIN..END block" in text
    assert 'revert "version: 1.1.0" -> "version: 1.0.0"' in text
    assert "one-step" not in text.lower()
    # (b) base digest inlined
    base = "64f02c5ab32684fe6562aab062d98d66ac586421e938328724ba67ba203992d3"
    assert base in text
    # (c) chain step 1+2: strip the 2026-12-03 block BY NAME — first-find would
    # grab the 2026-12-01 block, which appears EARLIER in the file — then
    # revert "version: 1.2.0" -> "version: 1.1.0" => the v1.1.0 row
    # byte-for-byte (23,563 B, sha256 b7a23d94...1e72).
    raw = path.read_bytes()

    def _strip_block(text, begin_marker, end_marker, eat_blank_line):
        """Strip one ADDED block BY NAME.

        ``eat_blank_line`` also removes the SINGLE blank line that precedes
        the BEGIN marker.  That blank line is load-bearing for the byte
        arithmetic: stripping the 2026-12-10 block WITHOUT it leaves 23,564
        bytes (one too many) and the wrong digest.
        """
        s = text.find(begin_marker)
        assert s != -1, "ADDED block missing: %r" % begin_marker
        e = text.find(end_marker, s)
        assert e != -1, "ADDED block unterminated: %r" % begin_marker
        eol = text.find(b"\n", e)
        stop = eol + 1 if eol != -1 else len(text)
        start = s
        if eat_blank_line:
            assert text[s - 1 : s] == b"\n", (
                "no blank line precedes %r" % begin_marker
            )
            assert text[s - 2 : s - 1] == b"\n", (
                "no blank line precedes %r" % begin_marker
            )
            start = s - 1
        return text[:start] + text[stop:]

    # (c0) strip the 2026-12-25 block BY NAME, together with the single blank
    # line that precedes its BEGIN marker.
    stripped25 = _strip_block(
        raw, b"<!-- BEGIN ADDED 2026-12-25", b"<!-- END ADDED 2026-12-25 -->", True
    )
    # (c0b) strip the 2026-12-10 block BY NAME, together with the single blank
    # line that precedes its BEGIN marker.  The 2026-12-10 lane added its
    # block but never added a strip step for it, so this chain was missing a
    # step and the pin has been red since 2026-12-10.
    stripped10 = _strip_block(
        stripped25, b"<!-- BEGIN ADDED 2026-12-10", b"<!-- END ADDED 2026-12-10 -->", True
    )
    # (c) strip the 2026-12-03 block BY NAME — first-find would grab the
    # 2026-12-01 block, which appears EARLIER in the file — then revert
    # "version: 1.3.0" -> "version: 1.1.0" => the v1.1.0 row byte-for-byte
    # (23,563 B, sha256 b7a23d94...1e72).
    s03 = stripped10.find(b"<!-- BEGIN ADDED 2026-12-03")
    assert s03 != -1, "the 2026-12-03 ADDED block is missing"
    e03 = stripped10.find(b"<!-- END ADDED 2026-12-03", s03)
    assert e03 != -1, "the 2026-12-03 ADDED block is unterminated"
    eol03 = stripped10.find(b"\n", e03)
    end03 = eol03 + 1 if eol03 != -1 else len(stripped10)
    s01_first = stripped10.find(b"<!-- BEGIN ADDED")
    assert s01_first != -1 and s01_first < s03, (
        "the 2026-12-01 block precedes the 2026-12-03 block: a first-find "
        "strip takes the WRONG block, so this chain strips BY NAME"
    )
    stripped03 = stripped10[:s03] + stripped10[end03:]
    v11 = "b7a23d9415e693e4286f4d9f25d01b25ec2391ada701d25663ffca73d8521e72"
    # the version revert is load-bearing: the stripped text alone is NOT the
    # v1.1.0 row (same byte count, different version line)
    assert len(stripped03) == 23563
    assert hashlib.sha256(stripped03).hexdigest() != v11
    recovered11 = stripped03.replace(b"version: 1.3.0", b"version: 1.1.0", 1)
    assert len(recovered11) == 23563
    assert hashlib.sha256(recovered11).hexdigest() == v11
    # (d) chain step 4: from the recovered v1.1.0 row, strip the 2026-12-01
    # block => 8,482 B / 79dfd220..., then revert
    # "version: 1.1.0" -> "version: 1.0.0" => the base digest.
    s01 = recovered11.find(b"<!-- BEGIN ADDED 2026-12-01")
    assert s01 != -1, "the 2026-12-01 ADDED block is missing"
    e01 = recovered11.find(b"<!-- END ADDED 2026-12-01", s01)
    assert e01 != -1, "the 2026-12-01 ADDED block is unterminated"
    eol01 = recovered11.find(b"\n", e01)
    end01 = eol01 + 1 if eol01 != -1 else len(recovered11)
    stripped01 = recovered11[:s01] + recovered11[end01:]
    inter = "79dfd220e1971c5d6f49647ac958c1600e2f87275f663be0927f37231def0029"
    assert len(stripped01) == 8482
    assert hashlib.sha256(stripped01).hexdigest() == inter
    assert hashlib.sha256(stripped01).hexdigest() != base
    recovered_base = stripped01.replace(b"version: 1.1.0", b"version: 1.0.0", 1)
    assert hashlib.sha256(recovered_base).hexdigest() == base


# ─── discovery-timeout knob: bounded, overridable, fail-safe ────────────────
def test_discovery_timeout_default_is_30s(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    assert "# discovery timeout: 30" in r.stderr, r.stderr


def test_discovery_timeout_env_override(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT": "7"},
    )
    assert r.returncode == 0, r.stderr
    assert "# discovery timeout: 7" in r.stderr, r.stderr


def test_discovery_timeout_cli_beats_env(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--discovery-timeout", "5"],
        home,
        extra_env={"DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT": "7"},
    )
    assert r.returncode == 0, r.stderr
    assert "# discovery timeout: 5" in r.stderr, r.stderr


def test_discovery_timeout_malformed_env_falls_back_to_default(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT": "abc"},
    )
    assert r.returncode == 0, r.stderr
    assert "malformed" in r.stderr, r.stderr
    assert "# discovery timeout: 30" in r.stderr, r.stderr


def test_discovery_timeout_nonpositive_env_falls_back_to_default(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT": "0"},
    )
    assert r.returncode == 0, r.stderr
    assert "out of range" in r.stderr, r.stderr
    assert "# discovery timeout: 30" in r.stderr, r.stderr


def test_discovery_timeout_malformed_cli_is_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "scratch") + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--discovery-timeout", "0"],
        home,
    )
    assert r.returncode == 2, (r.returncode, r.stderr)
    assert "must be between 1 and 30" in r.stderr, r.stderr


# ─── F1: the `path` column is the candidate AS WRITTEN ───────────────────────
def test_f1_path_column_is_verbatim(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    link = root / "link"
    link.symlink_to(scratch)
    written = [
        str(scratch) + "/",          # trailing slash
        str(scratch) + "/./",        # embedded /./ plus trailing slash
        str(root) + "//" + "scratch",  # duplicate slash
        str(link),                  # a symlink
    ]
    cands = root / "cands.txt"
    cands.write_text("\n".join(written) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    data = [ln for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("#")]
    assert data[0].split("\t") == ["F4_registration", "reason", "path"], data[0]
    assert len(data) == len(written) + 1, data
    for i, w in enumerate(written):
        parts = data[i + 1].split("\t")
        assert parts[2] == w, (parts, w)


# ─── F2: an ESCAPING symlink under a registered worktree is refused ──────────
def test_f2_escaping_symlink_under_registered_worktree_refused(fx):
    tmp, home, root = fx
    make_repo(root, "foo")
    outside = root / "outside"
    outside.mkdir()
    link = root / "foo" / "escape-link"
    link.symlink_to(outside)
    cands = root / "cands.txt"
    cands.write_text(str(link) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[2] == str(link), parts


# ─── F2: a symlink pointing INTO a protected path is refused ─────────────────
def test_f2_symlink_into_protected_path_refused(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    protected = root / "protected"
    protected.mkdir()
    (protected / "keep.bin").write_text("x")
    link = root / "link-to-protected"
    link.symlink_to(protected)
    cands = root / "cands.txt"
    cands.write_text(str(link) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--protected", str(protected)],
        home,
    )
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_PROTECTED", parts
    assert parts[2] == str(link), parts


# ─── F5: a missing `timeout` binary fails the discovery CLOSED ───────────────
def test_f5_missing_timeout_binary_fails_closed(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    # NOTE: `timeout` is deliberately NOT copied - the discovery must not be
    # able to run an unbounded scan.
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "date", "grep", "git", "realpath", "readlink", "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"PATH": str(bindir)},
    )
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ══════════════════════════════════════════════════════════════════════════
# SECOND BRIEF — the re-gate's five blockers + the rest of the fence's scope
# ══════════════════════════════════════════════════════════════════════════

# ─── Addition 1 + M7: the asymmetry contract and the canonical clause labels ─
def test_add1_asymmetry_header_is_pinned():
    text = FENCE.read_text()
    assert "A REFUSAL IS SAFE (exit 4 => hard stop)" in text
    assert "THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER FENCE_OK" in text
    assert "an EMPTY repo set => REFUSED_ENUMERATION_ERROR" in text
    assert "a CENSUS FAILURE must NOT narrow the set SILENTLY" in text
    assert "WHITESPACE and CR in a candidate path must NORMALISE or REFUSE" in text
    assert "a HALF-NORMALISED root lookup must resolve to the REFUSAL path" in text


def test_m7_header_clause_labels_are_canonical():
    text = FENCE.read_text()
    # the canonical, dispatcher-decided scheme, token for token
    assert "(0) REFUSED_PROTECTED" in text
    assert "(1) REFUSED_ENUMERATION_ERROR" in text
    assert "(2) REFUSED_LINKED_WORKTREE" in text
    assert "(3) REFUSED_REGISTERED_WORKTREE" in text
    assert "(4) FENCE_OK" in text
    # the old scheme and the undefined "(ii)" reference are gone
    assert "1. REFUSED_PROTECTED" not in text
    assert "clause (ii)" not in text
    assert "clause 4" not in text


# ─── B1: the empty repo set is unguarded ─────────────────────────────────────
def test_b1_empty_repo_set_refuses_everything(fx):
    tmp, home, root = fx
    # a root with NO repos at all -> the derived repo set is EMPTY
    plain = root / "plain"
    plain.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{plain}\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    assert parts[1] == "enumeration_error:no_repo_set", parts


def test_b1_max_depth_below_two_is_a_usage_error(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "scratch") + "\n")
    for bad in ("0", "1"):
        r = run_fence(
            ["--classify", "--candidates", str(cands), "--root", str(root),
             "--max-depth", bad],
            home,
        )
        assert r.returncode == 2, (bad, r.returncode, r.stderr)
        assert "at least 2" in r.stderr, r.stderr


def test_b1_repo_count_is_on_classify_stdout(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "scratch") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    # the receipt carries the knowledge claim it rests on
    assert "# repos=1" in r.stdout, r.stdout


def test_b1_symlinked_root_is_resolved(fx):
    tmp, home, root = fx
    real = root / "realroot"
    real.mkdir()
    make_repo(real, "repo")
    link = root / "link-to-realroot"
    link.symlink_to(real)
    cands = root / "cands.txt"
    cands.write_text(str(real / "scratch") + "\n")
    (real / "scratch").mkdir()
    # the symlinked root must resolve, so the repo underneath is derived
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(link)], home)
    assert r.returncode == 0, r.stderr
    assert "# repos=1" in r.stdout, r.stdout


# ─── B2: a census failure must not narrow the set silently ───────────────────
def test_b2_unreadable_census_refuses(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    census = root / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(root / "somewhere"))
    os.chmod(census, 0)
    try:
        cands = root / "cands.txt"
        cands.write_text(str(scratch) + "\n")
        r = run_fence(
            ["--classify", "--candidates", str(cands), "--root", str(root),
             "--census", str(census)],
            home,
        )
        assert r.returncode == 3, r.stderr
        assert "census unreadable" in r.stderr, r.stderr
        parts = rows(r.stdout)[0].split("\t")
        assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
        assert parts[1] == "enumeration_error:census_unreadable", parts
    finally:
        os.chmod(census, 0o600)


def test_b2_relative_census_path_refuses(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    census = root / "census.txt"
    census.write_text('{"path": "relative/no/repo"}\n')
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    assert r.returncode == 3, r.stderr
    assert "census path is relative" in r.stderr, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[1] == "enumeration_error:census_unresolved", parts


# ─── B3: candidate ingestion must not truncate at whitespace ─────────────────
def test_b3_whitespace_candidate_is_the_whole_line(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    spaced = root / "reg worktree with space"
    spaced.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(spaced) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    parts = rows(r.stdout)[0].split("\t")
    # the fence must evaluate the SAME path the caller wrote
    assert parts[2] == str(spaced), parts


# ─── B4: a CR from a CRLF candidate file must not ride into the path ─────────
def test_b4_crlf_candidate_strips_cr(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_bytes((str(scratch) + "\r\n").encode())
    # NOTE: this test inspects the fence's RAW BYTES. run_fence() uses
    # text=True, whose universal-newline translation would silently HIDE a
    # surviving CR - which is exactly the shape this test must catch.
    env = _base_env(home)
    proc = subprocess.run(
        [str(FENCE), "--classify", "--candidates", str(cands), "--root", str(root)],
        env=env, capture_output=True, timeout=60,
    )
    assert b"\r" not in proc.stdout, proc.stdout[:300]
    data = [ln for ln in proc.stdout.decode().split("\n")
            if ln.strip() and not ln.startswith("#")
            and not ln.startswith("F4_registration\t")]
    parts = data[0].split("\t")
    assert parts[2] == str(scratch), parts


# ─── B5: a half-normalised root lookup must refuse, never default to ok ──────
def test_b5_trailing_slash_root_still_refused(fx):
    tmp, home, root = fx
    # B5's load-bearing path: a repo whose LISTING fails marks the ROOT failed
    # in ROOT_STATUS WITHOUT adding it to FAILED_PREFIXES - so the row-level
    # verdict depends ENTIRELY on the root-status lookup. A root passed WITH a
    # trailing slash must still match (write-time == read-time normalisation),
    # and an unknown root must REFUSE, never default to "ok".
    bad = root / "badrepo"
    bad.mkdir()
    (bad / ".git").mkdir()
    (bad / ".git" / "config").write_text("garbage\n")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root) + "/"],
        home,
    )
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ─── M1: the discovery-timeout knob is bounded ABOVE by the 30s default ──────
def test_m1_discovery_timeout_ceiling_cli(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "scratch") + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--discovery-timeout", "31"],
        home,
    )
    assert r.returncode == 2, (r.returncode, r.stderr)
    assert "must be between 1 and 30" in r.stderr, r.stderr


def test_m1_discovery_timeout_ceiling_env(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(str(root / "scratch") + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT": "31"},
    )
    assert r.returncode == 0, r.stderr
    assert "out of range (1..30)" in r.stderr, r.stderr
    assert "# discovery timeout: 30" in r.stderr, r.stderr


# ─── M5: a repo whose listing HANGS times out into exit 3 ────────────────────
def test_m5_slow_repo_listing_times_out_fail_closed(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    real_timeout = shutil.which("timeout")
    real_git = shutil.which("git")
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "date", "grep", "realpath", "readlink", "tr", "sleep"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    # a `timeout` wrapper that bounds EVERY command to 2s (keeps the test fast
    # while proving the real path: timeout -> rc=124 -> fail closed -> exit 3)
    try:
        (bindir / "timeout").unlink()
    except FileNotFoundError:
        pass
    (bindir / "timeout").write_text(
        "#!/bin/sh\ndur=$1\nshift\nexec %s 1 \"$@\"\n" % real_timeout
    )
    os.chmod(bindir / "timeout", 0o755)
    # a git that HANGS on `worktree list`
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    (bindir / "git").write_text(
        '#!/bin/sh\ncase "$*" in *"worktree"*"list"*) exec sleep 60 ;; esac\n'
        'exec %s "$@"\n' % real_git
    )
    os.chmod(bindir / "git", 0o755)
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    t0 = time.monotonic()
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"PATH": str(bindir)},
        timeout=30,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 20, f"the hung listing was not bounded: {elapsed:.2f}s"
    assert r.returncode == 3, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts


# ─── M6: --repos must not exit 0 when a repo listing failed ──────────────────
def test_m6_repos_exits_3_on_listing_failure(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    real_git = shutil.which("git")
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "realpath", "readlink", "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    (bindir / "git").write_text(
        '#!/bin/sh\ncase "$*" in *"worktree"*"list"*"porcelain"*) '
        'printf "garbage without worktree prefix\\n"; exit 0 ;; esac\n'
        'exec %s "$@"\n' % real_git
    )
    os.chmod(bindir / "git", 0o755)
    r = run_fence(["--repos", "--root", str(root)], home,
                  extra_env={"PATH": str(bindir)})
    assert r.returncode == 3, (r.returncode, r.stderr)


# ─── M9(a): candidate-side normalisation is pinned by a NON-descendant ───────
def test_m9a_non_descendant_candidate_is_still_refused(fx):
    tmp, home, root = fx
    make_repo(root, "foo")
    (root / "foo" / "bar").mkdir()
    # NOT a plain descendant: the RAW string is <root>/x/../foo/bar (which is
    # NOT a component-wise descendant of <root>/foo), and only the
    # candidate-side normalisation collapses it to <root>/foo/bar. Removing
    # the normalisation makes this test RED - that is the pin.
    cands = root / "cands.txt"
    cands.write_text(str(root / "x" / ".." / "foo" / "bar") + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts


# ─── M9(b): the default roots are the ones the fence ACTUALLY uses ───────────
@_nea_only
def test_m9b_default_roots_are_actually_used(fx):
    tmp, home, root = fx
    # A repo at /home/nea/Code/opensource-projects/<name>/.git sits at depth 4
    # from the default root /home/nea but at depth 2 from /home/nea/Code - so
    # it is reachable ONLY if the fence's ACTUAL default root list contains
    # /home/nea/Code. (Live-host pin: this host has that repo; gutting
    # /home/nea/Code from the defaults makes this RED, unlike a raw-text
    # assertion on the script.)
    r = run_fence(["--repos"], home)
    assert r.returncode == 0, r.stderr
    code_repos = [ln.split("\t")[0] for ln in r.stdout.splitlines()
                  if ln.startswith("/home/nea/Code/opensource-projects/")]
    assert code_repos, r.stdout


# ─── M3: the gitdir: fallback must be reachable on its own ───────────────────
def test_m3_gitdir_fallback_resolves_when_git_C_fails(fx):
    tmp, home, root = fx
    repo = make_repo(tmp, "mainrepo")
    # a synthetic worktree whose .git FILE points at a worktree entry that
    # does NOT exist: `git -C <wt> rev-parse --git-common-dir` FAILS, so ONLY
    # the gitdir: line-parse can resolve the owning repo.
    wt = tmp / "synthetic-wt"
    wt.mkdir()
    (wt / ".git").write_text("gitdir: %s/.git/worktrees/nowhere\n" % repo)
    empty_root = tmp / "emptyroot"
    empty_root.mkdir()
    census = tmp / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(wt))
    r = run_fence(["--repos", "--root", str(empty_root), "--census", str(census)], home)
    assert r.returncode == 0, r.stderr
    assert str(repo) in r.stdout, r.stdout


# ─── the registry-sweep proof (HERMETIC) ─────────────────────────────────────
def test_registry_sweep_hermetic_every_registered_path_refused(fx):
    """A synthetic registry of N registered paths; EVERY path is refused and
    the FENCE_OK count is 0.

    The candidate list is enumerated INDEPENDENTLY of the fence's own
    discovery: for each repo we run `git -C <repo> worktree list --porcelain`
    OURSELVES and take the `worktree ` lines. An empty or broken fence
    discovery therefore cannot shrink the candidate list - the list comes
    from git, not from the fence.
    """
    tmp, home, root = fx
    repos = []
    for i in range(3):
        repo = make_repo(root, "repo%d" % i)
        wt = root / ("wt%d" % i)
        git("-C", str(repo), "worktree", "add", "-q", str(wt))
        repos.append(repo)
    # INDEPENDENT enumeration (the same route the live sweep uses)
    candidates = []
    for repo in repos:
        out = subprocess.run(
            ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, check=True,
        ).stdout
        for ln in out.splitlines():
            if ln.startswith("worktree "):
                candidates.append(ln[len("worktree "):])
    assert len(candidates) >= 6, candidates
    # INTERIOR cases: a path INSIDE a registered worktree (the DESCENDANT
    # shape). Built from the SAME independent git enumeration, so the fence's
    # own discovery cannot shrink the population - and the interior really
    # exists on disk, so it is a real descendant, not a name.
    interiors = []
    for wt in sorted(set(candidates)):
        interior = os.path.join(wt, "interior_dir")
        os.makedirs(interior, exist_ok=True)
        interiors.append(interior)
    population = sorted(set(candidates) | set(interiors))
    assert len(population) == len(set(candidates)) + len(interiors)
    cands = root / "registry_cands.txt"
    cands.write_text("\n".join(population) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    data = rows(r.stdout)
    assert len(data) == len(population), (len(data), len(population))
    ok = [ln for ln in data if ln.split("\t")[0] == "FENCE_OK"]
    assert ok == [], ok
    for ln in data:
        assert ln.split("\t")[0].startswith("REFUSED_"), ln
    # every INTERIOR case is refused as a descendant of a registered
    # worktree - never cleared
    by_path = {ln.split("\t")[2]: ln.split("\t") for ln in data}
    for interior in interiors:
        parts = by_path[interior]
        assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
        assert parts[1] == "registered_worktree", parts
    assert "# fence_ok=0" in r.stdout, r.stdout
    assert r.returncode == 4, r.stderr


# ══════════════════════════════════════════════════════════════════════════
# THIRD BRIEF — Requirement 2, the self-describing receipt, the credential tree
# ══════════════════════════════════════════════════════════════════════════

def _documented_reasons() -> set[str]:
    """Parse the --help 'Reason values' enum out of the script text.

    The block is the one introduced by the 'Reason values (' line in the help
    heredoc; each reason is a bare token line (no spaces / parentheses).
    """
    text = FENCE.read_text()
    anchor = "Reason values (the COMPLETE emitted set"
    i = text.index(anchor)
    block = text[i:].split("\n\n", 1)[0]
    reasons = set()
    for ln in block.splitlines()[1:]:
        ln = ln.strip()
        if not ln:
            continue
        if re.fullmatch(r"[a-z_]+(:[a-z_]+)?", ln):
            reasons.add(ln)
    return reasons


def _emitted_reasons() -> set[str]:
    """Every reason="..." literal plus _LC_REASON="..." in the script (the EMITTED set)."""
    text = FENCE.read_text()
    reasons = set(re.findall(r'reason="([^"]+)"', text))
    reasons |= set(re.findall(r'_LC_REASON="([^"]+)"', text))
    return reasons


def test_req2_documented_reason_enum_equals_emitted_set():
    """The documented enum must EQUAL the emitted set, in BOTH directions."""
    documented = _documented_reasons()
    emitted = _emitted_reasons()
    assert emitted - documented == set(), (
        "emitted but NOT documented: %r" % sorted(emitted - documented))
    assert documented - emitted == set(), (
        "documented but NEVER emitted: %r" % sorted(documented - emitted))
    assert documented == emitted


def test_req2_protected_is_documented_in_help_including_defaults():
    text = FENCE.read_text()
    # the option itself, inside the help heredoc region
    i = text.index("_fence_help()")
    help_text = text[i:text.index("EOF\n}", i)]
    assert "--protected <path>" in help_text
    assert "ADDITIVE" in help_text
    assert "NO\n                        switch that turns the protected set off" in help_text \
        or "no switch that turns the protected set off" in help_text.lower()
    # host-keyed description (facts file + resolution order + fail-closed rule)
    assert "disk_sweep_host_facts" in help_text
    assert "Resolution order" in help_text or "resolution order" in help_text.lower()
    assert "fail closed" in help_text.lower() or "FAILS CLOSED" in help_text


def test_req2_credential_tree_is_default_protected(fx):
    """The giter skill's RULE 4 HARD BOUNDARY must be protected IN CODE."""
    tmp, home, root = fx
    # a non-empty repo set keeps the refusal at exit 4 (not 3)
    make_repo(root, "repo")
    signing = "/home/nea/opt/vkey-signing"
    cands = root / "cands.txt"
    cands.write_text(signing + "\n" + signing + "/keystore.properties\n")
    # The nea protected set is pinned from the SHIPPED facts file with an
    # EXPLICIT --host: the refusal is a LEXICAL comparison, so the path
    # does not have to exist on the host that runs the test. The test is
    # therefore host-INDEPENDENT (it used to be skipped on every host but
    # nea, and it lost its coverage there).
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--host", "nea", "--host-facts",
         str(REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts")],
        home,
    )
    assert r.returncode == 4, r.stderr
    data = rows(r.stdout)
    assert len(data) == 2, data
    for ln in data:
        parts = ln.split("\t")
        assert parts[0] == "REFUSED_PROTECTED", parts
        assert parts[1] == "protected_path", parts


@pytest.mark.parametrize("host_key,protected_literal", [
    ("nea", "/home/nea/reclaim-archive/"),
    ("mac", "/Users/nguyenminhkha/agents-ensemble/"),
])
def test_req2_stdout_receipt_summary_matches_rows(fx, host_key, protected_literal):
    tmp, home, root = fx
    repo = make_repo(root, "repo")
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    scratch = root / "scratch"
    scratch.mkdir()
    extra_prot = root / "extra-protected"
    extra_prot.mkdir()
    cands = root / "cands.txt"
    cands.write_text(f"{scratch}\n{wt}\n{protected_literal}\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--max-depth", "3", "--protected", str(extra_prot),
         "--host", host_key, "--host-facts", str(REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts")],
        home,
    )
    assert r.returncode == 4, r.stderr
    data = rows(r.stdout)
    # counts match the rows
    ok = [ln for ln in data if ln.split("\t")[0] == "FENCE_OK"]
    refused = [ln for ln in data if ln.split("\t")[0].startswith("REFUSED_")]
    assert "# candidates=%d" % len(data) in r.stdout, r.stdout
    assert "# refused=%d" % len(refused) in r.stdout, r.stdout
    assert "# fence_ok=%d" % len(ok) in r.stdout, r.stdout
    # per-reason counts match the rows
    from collections import Counter
    by_reason = Counter(ln.split("\t")[1] for ln in data)
    line = [l for l in r.stdout.split("\n") if l.startswith("# refused_by_reason:")]
    assert line, r.stdout
    # only REFUSAL reasons appear in the refused_by_reason line ("ok" is a
    # clear, counted on # fence_ok=)
    for reason, n in by_reason.items():
        if reason == "ok":
            continue
        assert "%s=%d" % (reason, n) in line[0], (reason, n, line[0])
    # the summary is AFTER the rows, never interleaved
    first_summary = min(i for i, l in enumerate(r.stdout.split("\n"))
                        if l.startswith("# "))
    last_row = max(i for i, l in enumerate(r.stdout.split("\n"))
                   if l and not l.startswith("#"))
    assert first_summary > last_row, r.stdout
    # flags: every root, the depth, and EACH protected path in effect
    flags = [l for l in r.stdout.split("\n") if l.startswith("# flags:")]
    assert len(flags) == 1, r.stdout
    assert "--root %s" % root in flags[0], flags[0]
    assert "--max-depth 3" in flags[0], flags[0]
    if host_key == "nea":
        expected_protected = ["/home/nea/reclaim-archive",
            "/home/nea/opt/android-build/sdk/system-images/android-34/google_apis/x86_64/system.img",
            "/home/nea/.android/avd/vkey36.avd/userdata-qemu.img.qcow2",
            "/home/nea/opt/vkey-signing"]
    else:
        expected_protected = ["/Users/nguyenminhkha/agents-ensemble",
            "/Users/nguyenminhkha/agents-ensemble-demo",
            "/Users/nguyenminhkha/.cache/ari-patrol-evidence",
            "/Users/nguyenminhkha/.cache/trivy-db",
            "/Users/nguyenminhkha/.cache/osv-go-db",
            "/Users/nguyenminhkha/go/pkg/mod"]
    for pth in expected_protected + [str(extra_prot)]:
        assert "--protected %s" % pth in flags[0], (pth, flags[0])


# ══════════════════════════════════════════════════════════════════════════
# FOURTH BRIEF — D1 (inside a repo working tree), D2 (depth contract),
# D3 (census yields no paths), D4 (per-source receipt)
# ══════════════════════════════════════════════════════════════════════════

def _repo_at(root: Path, parts) -> Path:
    """A real git repo nested at root/<parts...> (a .git DIRECTORY)."""
    repo = root.joinpath(*parts)
    repo.mkdir(parents=True, exist_ok=True)
    git("init", "-q", "--template=", str(repo))
    # one subprocess instead of three (config via -c)
    git("-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-q", "--allow-empty", "-m", "x")
    return repo


def test_d1_candidate_inside_a_missed_repo_is_refused(fx):
    """D1: a candidate inside a repo working tree that DISCOVERY MISSED must
    be REFUSED (never cleared), and the guard must not depend on discovery."""
    tmp, home, root = fx
    # a DISCOVERED repo, so the repo set is non-empty and the empty-set
    # refusal cannot mask the D1 clause
    _repo_at(root, ["visible-repo"])
    # a repo the discovery MISSES (its .git is deeper than --max-depth 2)
    hidden = _repo_at(root, ["l1", "l2", "hidden-repo"])
    inside = hidden / "sub"
    inside.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(inside) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--max-depth", "2"],
        home,
    )
    assert r.returncode != 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[1] == "repo_working_tree", parts
    assert "# fence_ok=0" in r.stdout, r.stdout


def test_d1_repo_root_itself_is_refused(fx):
    """D1: the candidate IS the repo root (its .git is a DIRECTORY)."""
    tmp, home, root = fx
    repo = _repo_at(root, ["repo"])
    cands = root / "cands.txt"
    cands.write_text(str(repo) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts


def test_d1_linked_worktree_stays_a_worktree(fx):
    """D1 must NOT sweep up a linked worktree (its .git is a FILE): the
    existing .git-as-FILE refusal stays exactly as it is."""
    tmp, home, root = fx
    repo = _repo_at(root, ["repo"])
    wt = root / "wt_linked"
    git("-C", str(repo), "worktree", "add", "-q", str(wt))
    cands = root / "cands.txt"
    cands.write_text(str(wt) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LINKED_WORKTREE", parts
    assert parts[1] == "git_is_file", parts


def test_d2_default_max_depth_is_four(fx):
    """D2: the default depth is 4 (at depth 3 the discovery misses repos)."""
    tmp, home, root = fx
    # a repo whose .git is at depth 4 from the root: found at depth 4, missed
    # at depth 3
    repo = _repo_at(root, ["a", "b", "repo"])
    cands = root / "cands.txt"
    cands.write_text(str(repo) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert "--max-depth 4" in r.stdout, r.stdout
    # the repo was DISCOVERED at the default depth (so the derived repo set
    # is non-empty and the candidate is refused as a registered worktree)
    assert "# repos=1" in r.stdout, r.stdout
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[1] == "registered_worktree", parts


def test_d2_depth_three_misses_a_deep_repo(fx):
    """D2: at depth 3 the same repo is MISSED (the false-clear shape)."""
    tmp, home, root = fx
    repo = _repo_at(root, ["a", "b", "repo"])
    cands = root / "cands.txt"
    cands.write_text(str(repo) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--max-depth", "3"],
        home,
    )
    assert "# repos=0" in r.stdout, r.stdout


def test_d3_nonempty_census_with_no_parseable_paths_refuses(fx):
    """D3: a census file that is NON-EMPTY but yields ZERO parseable paths is
    structurally inert - it must refuse, never narrow the set silently."""
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    census = root / "census.txt"
    census.write_text("%s\n" % str(scratch))   # a bare path list: zero parsed paths
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    assert r.returncode == 3, r.stderr
    assert "census yields no parseable paths" in r.stderr, r.stderr
    assert str(census) in r.stderr, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_ENUMERATION_ERROR", parts
    assert "# fence_ok=0" in r.stdout, r.stdout


def test_d3_empty_census_is_the_no_census_case(fx):
    """D3: an EMPTY census file stays the no-census case (discovery only)."""
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    census = root / "census.txt"
    census.write_text("")
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    assert r.returncode == 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "FENCE_OK", parts


def test_d4_receipt_records_census_and_repo_sources(fx):
    """D4: the receipt must show what each source contributed, and name the
    --census/--repo flags in effect."""
    tmp, home, root = fx
    repo = _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    census = root / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(repo))
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census), "--repo", str(repo)],
        home,
    )
    assert r.returncode == 0, r.stderr
    flags = [l for l in r.stdout.split("\n") if l.startswith("# flags:")]
    assert len(flags) == 1, r.stdout
    assert "--census %s" % census in flags[0], flags[0]
    assert "--repo %s" % repo in flags[0], flags[0]
    sources = [l for l in r.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources) == 1, r.stdout
    assert "roots=1" in sources[0], sources[0]
    assert "census_files=1" in sources[0], sources[0]
    assert "census_paths=1" in sources[0], sources[0]
    assert "census_repos=1" in sources[0], sources[0]
    assert "repo_args=1" in sources[0], sources[0]


def test_d4_census_contributing_nothing_is_visible(fx):
    """D4: a reader must SEE "the census contributed nothing" - not infer it."""
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    # no --census at all: every census counter is visibly 0
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    sources = [l for l in r.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources) == 1, r.stdout
    assert "census_files=0" in sources[0], sources[0]
    assert "census_paths=0" in sources[0], sources[0]
    assert "census_repos=0" in sources[0], sources[0]
    assert "repo_args=0" in sources[0], sources[0]
    # and a census that DOES contribute shows non-zero counts
    census = root / "census.txt"
    census.write_text('{"path": "%s"}\n' % str(root / "repo"))
    r2 = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    sources2 = [l for l in r2.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources2) == 1, r2.stdout
    assert "census_files=1" in sources2[0], sources2[0]
    assert "census_paths=1" in sources2[0], sources2[0]
    assert "census_repos=1" in sources2[0], sources2[0]


# ══════════════════════════════════════════════════════════════════════════
# FINAL GATE ROUND — CLUSTER A (the fence): B1, M1, M2, M2' and the four
# minors. Every test below pins ONE shape by name.
# ══════════════════════════════════════════════════════════════════════════

# ─── B1: a candidate INSIDE a LINKED WORKTREE whose repo discovery MISSED ────
def test_b1_candidate_inside_a_linked_worktree_is_refused(fx):
    """B1: the interior of a LINKED worktree must be refused.

    The D1 walk tested `-d "$dir/.git"` - a DIRECTORY only. A linked
    worktree's `.git` is a FILE, so the walk ran straight THROUGH the
    worktree root and cleared its interior (FENCE_OK, exit 0) whenever the
    discovery missed the owning repo. The walk must stop at a `.git` ENTRY
    (directory OR file).
    """
    tmp, home, root = fx
    # a DISCOVERED repo, so the repo set is non-empty and the empty-set
    # refusal cannot mask the D1 clause
    _repo_at(root, ["visible-repo"])
    # the repo the discovery MISSES (its .git is deeper than --max-depth 2)
    hidden = _repo_at(root, ["l1", "l2", "hidden-repo"])
    # a LINKED worktree of the missed repo, at a depth the discovery reaches:
    # the find hit is a `.git` FILE, so it is never a repo root - and the
    # owning repo stays undiscovered.
    wt = root / "wt_linked"
    git("-C", str(hidden), "worktree", "add", "-q", str(wt))
    interior = wt / "interior"
    interior.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(interior) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--max-depth", "2"],
        home,
    )
    assert r.returncode != 0, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[1] == "repo_working_tree", parts
    assert "# fence_ok=0" in r.stdout, r.stdout


# ─── M1: an ANCESTOR of a registered worktree is refused ─────────────────────
def test_m1_ancestor_of_registered_worktree_is_refused(fx):
    """M1: the CONTAINER of a working tree is refused.

    Live shape: /home/nea/Code/opensource-projects holds 7 registered MAIN
    checkouts - a sweep fed that parent would delete all seven. A fence
    whose contract is "refuse anything that is, or is inside, a working
    tree" must refuse the container too.
    """
    tmp, home, root = fx
    # the registered worktree is <root>/repo (a repo's main worktree)
    _repo_at(root, ["repo"])
    container = root          # the ANCESTOR of <root>/repo
    cands = root / "cands.txt"
    cands.write_text(str(container) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_REGISTERED_WORKTREE", parts
    assert parts[1] == "registered_worktree_ancestor", parts
    assert "# fence_ok=0" in r.stdout, r.stdout
    # the check is COMPONENT-WISE: a raw string prefix of the registered
    # path is not an ancestor and stays clear (CASE-1R's shape).
    cands2 = root / "cands2.txt"
    cands2.write_text(str(root / "rep") + "\n")
    r2 = run_fence(["--classify", "--candidates", str(cands2), "--root", str(root)], home)
    assert r2.returncode == 0, r2.stderr
    assert rows(r2.stdout)[0].split("\t")[0] == "FENCE_OK", r2.stdout


# ─── M2: the KV census form must PARSE ──────────────────────────────────────
def test_m2_kv_census_form_yields_paths(fx):
    """M2: the KV census form must yield paths.

    The bracket expression in the KV sed was [^[:space],}] - the comma was
    dropped, so the bracket was UNTERMINATED: GNU sed failed with an
    "unterminated 's' command" error and yielded NOTHING, and every
    non-JSON census degraded to zero paths (=> rc 3).
    """
    tmp, home, root = fx
    repo = _repo_at(root, ["repo"])
    census = root / "census.txt"
    census.write_text("wt.claim.demo.path=%s\n" % str(repo))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    sources = [l for l in r.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources) == 1, r.stdout
    assert "census_paths=1" in sources[0], sources[0]
    # the gate's form: census_paths >= 1 (self-verifying - it confirms or
    # refutes the broken-bracket defect in ONE run)
    n_paths = int(re.search(r"census_paths=(\d+)", sources[0]).group(1))
    assert n_paths >= 1, sources[0]
    assert "census_repos=1" in sources[0], sources[0]
    assert "census yields no parseable paths" not in r.stderr, r.stderr
    assert r.returncode == 0, r.stderr


# ─── MINOR 1: an EMPTY candidate file is an enumeration error ────────────────
def test_minor1_empty_candidate_file_is_an_enumeration_error(fx):
    """An EMPTY candidate file means NOTHING WAS CHECKED - never "all clear"."""
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    cands = root / "cands.txt"
    cands.write_text("")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 3, r.stderr
    assert "EMPTY" in r.stderr, r.stderr
    assert "# enumeration_error=empty_candidate_set" in r.stdout, r.stdout
    assert "# candidates=0" in r.stdout, r.stdout
    assert "# fence_ok=0" in r.stdout, r.stdout
    # the actions-lines mode refuses the same way
    r2 = run_fence(["--actions-lines", "--candidates", str(cands), "--root", str(root)], home)
    assert r2.returncode == 3, r2.stderr


# ─── MINOR 2: ALL paths, from BOTH census forms ──────────────────────────────
def test_minor2_two_json_objects_on_one_line_yield_both_paths(fx):
    """A census with two JSON objects on ONE line must yield BOTH paths.

    The JSON sed was GREEDY (one match per line - the LAST "path" key), so
    one of the two paths was silently dropped.
    """
    tmp, home, root = fx
    repo_a = _repo_at(root, ["a"])
    repo_b = _repo_at(root, ["b"])
    census = root / "census.txt"
    census.write_text('{"path": "%s"} {"path": "%s"}\n' % (repo_a, repo_b))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    sources = [l for l in r.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources) == 1, r.stdout
    assert "census_paths=2" in sources[0], sources[0]
    assert "census_repos=2" in sources[0], sources[0]
    assert r.returncode == 0, r.stderr


def test_minor2_mixed_json_and_kv_census_yields_both_paths(fx):
    """A census that MIXES the JSON form and the KV form must yield BOTH.

    The KV form was a FALLBACK ("first-form-wins"), so a mixed census
    dropped every KV row.
    """
    tmp, home, root = fx
    repo_a = _repo_at(root, ["a"])
    repo_b = _repo_at(root, ["b"])
    census = root / "census.txt"
    census.write_text('{"path": "%s"}\npath=%s\n' % (repo_a, repo_b))
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root),
         "--census", str(census)],
        home,
    )
    sources = [l for l in r.stdout.split("\n") if l.startswith("# sources:")]
    assert len(sources) == 1, r.stdout
    assert "census_paths=2" in sources[0], sources[0]
    assert r.returncode == 0, r.stderr


# ─── MINOR 3: the stderr failure marker is the DOCUMENTED verdict token ──────
def test_minor3_stderr_repo_failure_uses_the_documented_verdict_token(fx):
    """The reader's documented grep must find the failed repo.

    The stderr repos table marked a failed listing with a bare "ERROR" -
    a token that is NOT in the verdict vocabulary, so an operator grepping
    stderr for the documented token found nothing.
    """
    tmp, home, root = fx
    make_repo(root, "repo")
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "git", "realpath", "readlink",
              "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    try:
        (bindir / "git").unlink()
    except FileNotFoundError:
        pass
    (bindir / "git").write_text(
        '#!/bin/sh\ncase "$*" in *"worktree"*"list"*"porcelain"*) '
        'printf "garbage without worktree prefix\\n"; exit 0 ;; esac\n'
        'exec /usr/bin/git "$@"\n'
    )
    os.chmod(bindir / "git", 0o755)
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(
        ["--classify", "--candidates", str(cands), "--root", str(root)],
        home,
        extra_env={"PATH": str(bindir)},
    )
    assert r.returncode == 3, r.stderr
    # the documented reader recipe: grep -c 'REFUSED_ENUMERATION_ERROR' >&2
    assert "REFUSED_ENUMERATION_ERROR" in r.stderr, r.stderr
    repo_rows = [ln for ln in r.stderr.split("\n") if ln.startswith(str(root))]
    assert repo_rows, r.stderr
    for ln in repo_rows:
        assert ln.split("\t")[1] == "REFUSED_ENUMERATION_ERROR", ln
    # the bare marker is gone
    assert not re.search(r"\tERROR$", r.stderr, re.M), r.stderr


# ─── MINOR 4: the receipt carries the file, the digest and the timestamp ─────
def test_minor4_receipt_carries_candidates_file_digest_and_timestamp(fx):
    """The receipt must let a reader PROVE which set was checked.

    The set digest is what makes "BOUND vs PRESENT" checkable at the
    reader layer: the reader recomputes it from the candidate file.
    """
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    # the candidates-file path
    assert "# candidates-file=%s" % cands in r.stdout, r.stdout
    # the timestamp
    ts = [l for l in r.stdout.split("\n") if l.startswith("# timestamp=")]
    assert len(ts) == 1, r.stdout
    assert re.fullmatch(r"# timestamp=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ts[0]), ts
    # the set digest, recomputed by the reader from the candidate file
    expected = hashlib.sha256((str(scratch) + "\n").encode()).hexdigest()
    assert "# candidate-set-digest=sha256:%s" % expected in r.stdout, r.stdout


def test_receipt_carries_the_host_facts_sha(fx):
    """The receipt carries the sha256 of the EVALUATED host-facts file.

    The protected set comes from that file, so the receipt has to name the
    exact bytes it was read from: 64-hex, or "unavailable" when no sha256
    tool is on PATH. The pin also proves the value is the sha of the file
    the fence actually read - not a constant.
    """
    tmp, home, root = fx
    _repo_at(root, ["repo"])
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 0, r.stderr
    lines = [l for l in r.stdout.split("\n") if l.startswith("# host_facts_sha256=")]
    assert len(lines) == 1, r.stdout
    value = lines[0].split("=", 1)[1]
    if value == "unavailable":
        # "unavailable" is only legitimate when NO sha256 tool is on PATH
        assert shutil.which("sha256sum") is None, "sha256sum IS on PATH"
        assert shutil.which("shasum") is None, "shasum IS on PATH"
    else:
        assert re.fullmatch(r"[0-9a-f]{64}", value), value
        facts = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"
        assert value == hashlib.sha256(facts.read_bytes()).hexdigest(), value


# ══════════════════════════════════════════════════════════════════════════
# R6 — host-aware protected set + live-commission exclusion (NEW)
# ══════════════════════════════════════════════════════════════════════════

FACTS = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"


def _facts_override():
    return str(FACTS)


@pytest.mark.parametrize("protected_path", [
    "/home/nea/reclaim-archive",
    "/home/nea/opt/android-build/sdk/system-images/android-34/google_apis/x86_64/system.img",
    "/home/nea/.android/avd/vkey36.avd/userdata-qemu.img.qcow2",
    "/home/nea/opt/vkey-signing",
])
def test_r6_host_nea_record_protected(fx, protected_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text(protected_path + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "nea", "--host-facts", _facts_override()], home)
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_PROTECTED"


def test_r6_host_mac_record_protected(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text("/Users/nguyenminhkha/agents-ensemble\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "Nguyens-MacBook-Air", "--host-facts", _facts_override()], home)
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_PROTECTED"


def test_r6_host_mac_alias_protected(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cands = root / "cands.txt"
    cands.write_text("/Users/nguyenminhkha/go/pkg/mod\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "mac", "--host-facts", _facts_override()], home)
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_PROTECTED"


def test_r6_host_nea_roots(fx):
    # nea record roots include /home/nea and /home/nea/Code; verify via --repos with default roots
    tmp, home, root = fx
    r = run_fence(["--repos", "--host", "nea", "--host-facts", _facts_override()], home)
    # repos may be 0 on this Mac (paths absent) but roots flag shows them
    assert r.returncode in (0, 3), r.stderr


def test_r6_fail_closed_unresolved_host(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "no-such-host-xyz", "--host-facts", _facts_override()], home)
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"


def test_r6_fail_closed_empty_protected_list(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    facts = tmp_path / "empty.facts"
    facts.write_text("host emptyhost\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "emptyhost", "--host-facts", str(facts)], home)
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"


def test_r6_fail_closed_malformed_facts(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    facts = tmp_path / "bad.facts"
    facts.write_text("this is not a valid record\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "nea", "--host-facts", str(facts)], home)
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"


def test_r6_fail_closed_missing_facts_file(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "nea", "--host-facts", "/nonexistent/facts/file"], home)
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"


def test_r6_fail_closed_host_facts_directory(fx, tmp_path):
    """`--host-facts <directory>` is MALFORMED - never a crash, never a clear.

    A directory was READ as if it were a file: the read failed, the read
    variable stayed UNBOUND, the script aborted mid-parse (rc 1, NO receipt)
    and the `set -f` / IFS / positional-argument restores never ran. The
    fence must fail CLOSED instead: every candidate refused, exit 3, and a
    receipt emitted (the operator must be able to see WHY it refused).
    """
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    facts_dir = tmp_path / "facts-dir"
    facts_dir.mkdir()
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "nea", "--host-facts", str(facts_dir)], home)
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"
    # the RECEIPT is emitted (the old unbound-variable crash produced none)
    assert "# fence_ok=0" in r.stdout, r.stdout
    assert "# refused=1" in r.stdout, r.stdout


def test_r6_host_resolution_chain_host_beats_env(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text("/home/nea/reclaim-archive\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "nea", "--host-facts", _facts_override()],
                  home, extra_env={"DISK_SWEEP_FENCE_HOST": "mac"})
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_PROTECTED"


def test_r6_host_resolution_chain_env_beats_hostname(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host-facts", _facts_override()],
                  home, extra_env={"DISK_SWEEP_FENCE_HOST": "unknownhost"})
    assert r.returncode == 3, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_HOST_UNRESOLVED"


def test_r6_host_resolution_chain_hostname_failure_unresolved(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "find", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "git", "realpath", "readlink", "tr"):
        src = shutil.which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host-facts", _facts_override()], home,
                  extra_env={"PATH": str(bindir), "DISK_SWEEP_FENCE_HOST": ""})
    assert r.returncode == 3, r.stderr


def test_r6_fence4_a_only(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    cand = root / "foo-live-bar"
    cand.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LIVE_COMMISSION"
    assert parts[1] == "live_commission_family"


def test_r6_fence4_b_only(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    parent = root
    cand = parent / "cs-live"
    cand.mkdir()
    sib = parent / "cs-live-qa"
    sib.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    # hold sibling open
    proc = subprocess.Popen(["sleep", "30"], cwd=str(sib))
    try:
        time.sleep(0.3)
        r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
        assert r.returncode == 4, r.stderr
        parts = rows(r.stdout)[0].split("\t")
        assert parts[0] == "REFUSED_LIVE_COMMISSION"
        assert parts[1] == "live_commission_open_handle"
    finally:
        proc.terminate()
        proc.wait()


def test_r6_fence4_b_lsof_unavailable_fails_closed(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    parent = root
    cand = parent / "cs-live"
    cand.mkdir()
    sib = parent / "cs-live-qa"
    sib.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    bindir = root / "bin"
    bindir.mkdir()
    # fake lsof that fails (exit 2) -> fail-closed branch
    try:
        (bindir / "lsof").unlink()
    except FileNotFoundError:
        pass
    (bindir / "lsof").write_text("#!/bin/sh\nexit 2\n")
    os.chmod(bindir / "lsof", 0o755)
    orig_path = os.environ.get("PATH", "")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home,
                  extra_env={"PATH": str(bindir) + ":" + orig_path})
    # lsof unavailable => fail closed => refused
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_LIVE_COMMISSION"


def test_r6_fence4_b_lsof_timeout(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    parent = root
    cand = parent / "cs-live"
    cand.mkdir()
    sib = parent / "cs-live-qa"
    sib.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    bindir = root / "bin"
    bindir.mkdir()
    # lsof that hangs -> timeout -> fail closed
    try:
        (bindir / "lsof").unlink()
    except FileNotFoundError:
        pass
    (bindir / "lsof").write_text("#!/bin/sh\nsleep 30\n")
    os.chmod(bindir / "lsof", 0o755)
    orig_path = os.environ.get("PATH", "")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home,
                  extra_env={"PATH": str(bindir) + ":" + orig_path,
                             "DISK_SWEEP_FENCE_LSOFF_TIMEOUT": "1"})
    assert r.returncode == 4, r.stderr
    assert rows(r.stdout)[0].split("\t")[0] == "REFUSED_LIVE_COMMISSION"


def test_r6_fence4_b_trailing_slash(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    parent = root
    cand = parent / "cs-live"
    cand.mkdir()
    sib = parent / "cs-live-qa"
    sib.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "//\n")
    proc = __import__("subprocess").Popen(["sleep", "30"], cwd=str(sib))
    try:
        __import__("time").sleep(0.3)
        r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
        assert r.returncode == 4, r.stderr
        parts = rows(r.stdout)[0].split("\t")
        assert parts[0] == "REFUSED_LIVE_COMMISSION"
        assert parts[1] == "live_commission_open_handle"
    finally:
        proc.terminate()
        proc.wait()


def test_r6_fence4_c_only(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    cand = root / "scratch"
    cand.mkdir()
    nested = cand / "inner"
    nested.mkdir()
    # top-level mtime old
    old_ts = time.time() - 10 * 86400
    os.utime(cand, (old_ts, old_ts))
    # nested entry recent
    (nested / "f.txt").write_text("x")
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "comm.facts"
    # need a window covering now; use now-1h .. now+1h
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    end = (now + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    facts.write_text("host testhost\n")
    # Actually host key must resolve; use a facts file with a host matching --host
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    comm_file = tmp_path / "commissions.txt"
    comm_file.write_text(f"scratch\t{start}\t{end}\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm_file)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LIVE_COMMISSION"
    assert parts[1] == "live_commission_recent_write"


def test_r6_regression_fixture(fx):
    tmp, home, root = fx
    make_repo(root, "repo")
    parent = root
    # cs-live-qa held open
    qa = parent / "cs-live-qa"
    qa.mkdir()
    proc = subprocess.Popen(["sleep", "30"], cwd=str(qa))
    try:
        time.sleep(0.3)
        for name in ("cs-live-build", "cs-live-mine"):
            d = parent / name
            d.mkdir()
            # entries inside window
            (d / "f.txt").write_text("x")
        # control dir
        control = parent / "control-scratch"
        control.mkdir()
        (control / "f.txt").write_text("x")
        cands = root / "cands.txt"
        cands.write_text("\n".join([str(parent / "cs-live-build"),
                                    str(parent / "cs-live-mine"),
                                    str(control)]) + "\n")
        r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root)], home)
        assert r.returncode == 4, r.stderr
        data = rows(r.stdout)
        verdicts = {ln.split("\t")[2]: ln.split("\t")[0] for ln in data}
        assert verdicts[str(parent / "cs-live-build")] == "REFUSED_LIVE_COMMISSION"
        assert verdicts[str(parent / "cs-live-mine")] == "REFUSED_LIVE_COMMISSION"
        assert verdicts[str(control)] == "FENCE_OK"
        lc_line = [l for l in r.stdout.split("\n") if l.startswith("# refused_by_reason:")]
        assert lc_line, r.stdout
        import re as _re
        assert _re.search(r"(^| )live_commission=2( |$)", lc_line[0]), lc_line[0]
    finally:
        proc.terminate()
        proc.wait()


def test_r6_malformed_live_commission_input(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    scratch = root / "scratch"
    scratch.mkdir()
    cands = root / "cands.txt"
    cands.write_text(str(scratch) + "\n")
    comm = tmp_path / "badcomm.txt"
    comm.write_text("fam\tnot-a-date\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 2, r.stderr


def test_r6_fence4_c_hit(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    cand = root / "scratch"
    cand.mkdir()
    (cand / "inner.txt").write_text("x")
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    comm = tmp_path / "comm.txt"
    comm.write_text(f"scratch\t{start}\t{end}\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LIVE_COMMISSION"
    assert parts[1] == "live_commission_recent_write"


def test_r6_fence4_c_find_failure_is_hit(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    cand = root / "scratch"
    cand.mkdir()
    (cand / "inner.txt").write_text("x")
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    comm = tmp_path / "comm.txt"
    comm.write_text(f"scratch\t{start}\t{end}\n")
    bindir = root / "bin"
    bindir.mkdir()
    for c in ("sh", "dash", "env", "sort", "sed", "awk", "printf", "cut",
              "dirname", "timeout", "date", "grep", "git", "realpath", "readlink", "tr"):
        src = __import__("shutil").which(c)
        if src:
            try:
                (bindir / c).symlink_to(src)
            except FileExistsError:
                pass
    sentinel = tmp_path / "find_ran.sentinel"
    # find exits 137 with empty output, but only after touching sentinel
    try:
        (bindir / "find").unlink()
    except FileNotFoundError:
        pass
    (bindir / "find").write_text("#!/bin/sh\nif echo \"$*\" | grep -q scratch; then /usr/bin/touch " + str(sentinel) + "; exit 137; fi\nexec /usr/bin/find \"$@\"\n")
    __import__("os").chmod(bindir / "find", 0o755)
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)],
                  home, extra_env={"PATH": str(bindir)})
    assert sentinel.exists(), "fake find did not run"
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LIVE_COMMISSION"
    assert parts[1] == "live_commission_recent_write"


def test_r6_fence4_c_miss(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    cand = root / "scratch"
    cand.mkdir()
    # entry older than window start
    old_ts = 1  # epoch-ish old; set via touch not possible easily; use os.utime
    f = cand / "inner.txt"
    f.write_text("x")
    import os as _os
    _os.utime(f, (1000, 1000))
    _os.utime(cand, (1000, 1000))
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    comm = tmp_path / "comm.txt"
    comm.write_text(f"scratch\t{start}\t{end}\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 0, r.stderr


def test_r6_fence4_c_now(fx, tmp_path):
    tmp, home, root = fx
    make_repo(root, "repo")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    comm = tmp_path / "comm.txt"
    comm.write_text(f"scratch\t{start}\n")
    # case A: entry older than start -> FENCE_OK
    cand = root / "oldscratch"
    cand.mkdir()
    f = cand / "inner.txt"
    f.write_text("x")
    import os as _os
    _os.utime(f, (1000, 1000))
    _os.utime(cand, (1000, 1000))
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 0, r.stderr
    # case B: entry newer than start -> refused
    cand2 = root / "newscratch"
    cand2.mkdir()
    (cand2 / "inner.txt").write_text("x")
    cands2 = root / "cands2.txt"
    cands2.write_text(str(cand2) + "\n")
    r2 = run_fence(["--classify", "--candidates", str(cands2), "--root", str(root),
                    "--host", "testhost", "--host-facts", str(facts),
                    "--live-commissions-file", str(comm)], home)
    assert r2.returncode == 4, r2.stderr


# ---------------------------------------------------------------------------
# FIX ROUND 1b - MUST 2: the (c) window scan must target the RESOLVED subtree.
# ---------------------------------------------------------------------------

def _symlink_dotdot_fixture(fx, tmp_path):
    """A candidate whose ".." CROSSES a SYMLINK.

    Layout (under the fixture root):

        live/scratch/      the LEXICAL subtree  (every entry OUT of window)
        live/alias -> ../other/real
        other/scratch/     the RESOLVED subtree  (the in-window entry)

    The candidate is written as "<root>/live/alias/../scratch". The kernel
    follows the symlink BEFORE it applies "..", so the path the filesystem
    SEES is "<root>/other/scratch"; the LEXICAL normalisation pops ".."
    textually and yields "<root>/live/scratch". The two forms therefore
    point at DIFFERENT subtrees, and only the RESOLVED one carries an
    in-window entry - a scan of the lexical subtree alone finds nothing.
    """
    tmp, home, root = fx
    make_repo(root, "repo")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    comm = tmp_path / "comm.txt"
    comm.write_text(f"scratch\t{start}\t{end}\n")
    # the LEXICAL subtree: harmless - every entry is OUTSIDE the window
    lex = root / "live" / "scratch"
    lex.mkdir(parents=True)
    old = lex / "old.txt"
    old.write_text("x")
    os.utime(old, (1000, 1000))
    os.utime(lex, (1000, 1000))
    # the symlinked parent and the RESOLVED subtree
    other = root / "other"
    (other / "real").mkdir(parents=True)
    (root / "live" / "alias").symlink_to("../other/real")
    res = other / "scratch"
    res.mkdir()
    (res / "inner.txt").write_text("x")
    # the candidate AS WRITTEN (".." crossing the symlink)
    cand = root / "live" / "alias" / ".." / "scratch"
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    assert ".." in str(cand), "the candidate must carry the '..' component"
    return home, root, facts, comm, cands, cand


def test_r6_fence4_c_symlink_dotdot_scans_the_resolved_subtree(fx, tmp_path):
    """The in-window entry in the RESOLVED subtree keeps the candidate."""
    home, root, facts, comm, cands, cand = _symlink_dotdot_fixture(fx, tmp_path)
    r = run_fence(["--classify", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 4, r.stderr
    parts = rows(r.stdout)[0].split("\t")
    assert parts[0] == "REFUSED_LIVE_COMMISSION"
    assert parts[1] == "live_commission_recent_write"
    assert parts[2] == str(cand)


def test_r6_fence4_c_symlink_dotdot_actions_lines_scans_the_resolved_subtree(fx, tmp_path):
    """The SECOND call site (actions-lines) resolves the candidate too."""
    home, root, facts, comm, cands, cand = _symlink_dotdot_fixture(fx, tmp_path)
    r = run_fence(["--actions-lines", "--candidates", str(cands), "--root", str(root),
                   "--host", "testhost", "--host-facts", str(facts),
                   "--live-commissions-file", str(comm)], home)
    assert r.returncode == 4, r.stderr
    assert "verdict=REFUSED_LIVE_COMMISSION" in r.stdout, r.stdout
    assert "reason=live_commission_recent_write" in r.stdout, r.stdout
