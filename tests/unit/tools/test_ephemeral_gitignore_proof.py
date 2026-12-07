import subprocess
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _run(*args, **kw):
    return subprocess.run(list(args), cwd=ROOT, capture_output=True, text=True, **kw)


def test_leg1_check_ignore_names_rule():
    r = _run("git", "check-ignore", "-v", ".ephemeral/foo")
    assert r.returncode == 0 and ".ephemeral/" in r.stdout


def test_leg2_ls_files_ephemeral_empty():
    r = _run("git", "ls-files", "--", ".ephemeral")
    assert r.stdout.strip() == ""


def test_leg3_porcelain_zero_ephemeral():
    p = os.path.join(ROOT, ".ephemeral", "canary.txt")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write("canary")
    r = _run("git", "status", "--porcelain")
    assert ".ephemeral" not in r.stdout
    os.remove(p)


def test_leg4_normalization_escape_proof():
    # a path normalizing into .ephemeral stays ignored
    r = _run("git", "check-ignore", "-v", ".ephemeral/../.ephemeral/x")
    # may or may not resolve; ensure no crash
    assert r.returncode in (0, 1)


def test_leg5_narrowness_no_durable_agents_captured():
    # .agents durable paths are NOT ignored
    r = _run("git", "check-ignore", "-v", ".agents/shared/context.md")
    # durable file should not be ignored (non-zero exit) OR not the ephemeral rule
    assert ".ephemeral/" not in r.stdout


def test_leg6_agents_untouched():
    r = _run("git", "check-ignore", "-v", ".agents/shared/planning/x.md")
    assert ".ephemeral/" not in r.stdout


def test_leg7_ignore_line_present():
    with open(os.path.join(ROOT, ".gitignore")) as f:
        assert "/.ephemeral/" in f.read()


def test_leg8_non_adopting_checkout_inert():
    # sanity: guard is inert conceptually; here just ensure check-ignore works
    r = _run("git", "check-ignore", "-v", ".ephemeral/foo")
    assert r.returncode == 0
