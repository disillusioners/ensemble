"""Stage provenance receipt — durable capture of both build-provenance
sidecars into the release manifest (module sonic-prov-stage).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
UPGRADE_DIR = REPO_ROOT / "scripts" / "upgrade"
EXECUTOR_FAMILY = UPGRADE_DIR / "executor_family.sh"


def _env(repo: Path, home: Path) -> dict:
    return {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".gitconfig"),
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "HOME": str(home),
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "UV_CACHE_DIR": "/home/nea/.cache/uv",
        "ENSEMBLE_FENCED_TEST_CONTEXT": "1",
    }


def _git(repo: Path, env: dict, *args):
    r = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr


def _scratch_repo(tmp_path: Path):
    repo = tmp_path / "repo"
    (repo / "scripts" / "upgrade").mkdir(parents=True)
    for name in ("stage.sh", "lib.sh", "executor_family.sh", "promote.sh",
                 "rollback.sh", "status.sh"):
        src = UPGRADE_DIR / name
        if src.exists():
            shutil.copy2(src, repo / "scripts" / "upgrade" / name)
    if (REPO_ROOT / "scripts" / "stop-ensemble.sh").exists():
        (repo / "scripts").mkdir(exist_ok=True)
        shutil.copy2(REPO_ROOT / "scripts" / "stop-ensemble.sh",
                     repo / "scripts" / "stop-ensemble.sh")
    home = tmp_path / "home"
    (home / "agents-ensemble").mkdir(parents=True, exist_ok=True)
    (home / "agents-ensemble" / ".env").write_text("PORT=4999\n")
    env = _env(repo, home)
    (repo / "agents" / "leader").mkdir(parents=True, exist_ok=True)
    (repo / "daemon" / "migrations" / "versions").mkdir(parents=True, exist_ok=True)
    (repo / "frontend" / "dist" / "frontend" / "browser").mkdir(parents=True, exist_ok=True)
    (repo / "plugins" / "stub_plugin").mkdir(parents=True, exist_ok=True)
    (repo / "docs" / "guidelines").mkdir(parents=True, exist_ok=True)
    (repo / "dist").mkdir(parents=True, exist_ok=True)
    (repo / "daemon" / "tools").mkdir(parents=True, exist_ok=True)
    (repo / "launcher.sh").write_text("#!/bin/bash\n# stub\n")
    (repo / "agents" / "leader" / "soul.md").write_text("stub\n")
    (repo / "config.yaml").write_text("port: 1\n")
    (repo / "frontend" / "dist" / "frontend" / "browser" / "index.html").write_text("stub-index\n")
    (repo / "frontend" / "dist" / "frontend" / "browser" / "main.js").write_text("stub-app\n")
    (repo / "daemon" / "migrations" / "versions" / "20260101_000001_init.sql").write_text(
        "CREATE TABLE x (id int);\n")
    (repo / "plugins" / "stub_plugin" / "MANIFEST.yaml").write_text(
        "plugin: stub_plugin\nlicense: Apache-2.0\n")
    (repo / "plugins" / "stub_plugin" / "data.txt").write_text("stub\n")
    (repo / "docs" / "guidelines" / "g.md").write_text("g\n")
    (repo / "dist" / "ensemble-prod").write_text("#!/bin/bash\nexit 0\n")
    (repo / "dist" / "ensemble-prod").chmod(0o755)
    if EXECUTOR_FAMILY.exists():
        out = subprocess.run(
            ["bash", "-c", f"source {EXECUTOR_FAMILY}; executor_family_paths"],
            capture_output=True, text=True)
        for line in out.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            src = REPO_ROOT / line
            dst = repo / line
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists():
                shutil.copy2(src, dst)
    if (REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py").exists():
        shutil.copy2(REPO_ROOT / "daemon" / "tools" / "upgrade_tools.py",
                     repo / "daemon" / "tools" / "upgrade_tools.py")
    (repo / ".gitignore").write_text("dist/\n*.build-provenance.json\n")
    _git(repo, env, "init", "-q", "-b", "latest")
    _git(repo, env, "add", "-A")
    _git(repo, env, "-c", "user.email=t@t.com", "-c", "user.name=t", "commit", "-q", "-m", "fixture")
    _git(repo, env, "tag", "v0.0.1")
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    # align stamp + floor to this fixture's HEAD
    import re as _re
    lib = repo / "scripts" / "upgrade" / "lib.sh"
    if lib.exists():
        txt = lib.read_text()
        txt = _re.sub(r'^PIPELINE_SCRIPTS_REV=.*$', f'PIPELINE_SCRIPTS_REV={head}',
                      txt, count=1, flags=_re.M)
        lib.write_text(txt)
    ut = repo / "daemon" / "tools" / "upgrade_tools.py"
    if ut.exists():
        txt = ut.read_text()
        txt = _re.sub(r'^PIPELINE_SCRIPTS_FLOOR_COMMIT\s*=\s*"[^"]*"',
                      f'PIPELINE_SCRIPTS_FLOOR_COMMIT = "{head}"',
                      txt, count=1, flags=_re.M)
        ut.write_text(txt)
    return repo, env, home


def _stamp_sidecar(repo, env, artifact, head):
    subprocess.run(
        ["bash", "-c",
         f'REPO_ROOT="{repo}" source "{repo}/scripts/upgrade/lib.sh"; '
         f'_provenance_write "{artifact}" "{head}" "false" "stub:test"'],
        capture_output=True, text=True, check=False, env={**env, "REPO_ROOT": str(repo)})


def _run_stage(repo, home, install_dir, version="v0.0.1", extra_args="",
               extra_env=""):
    out_path = install_dir / "stage_output.txt"
    sentinel = install_dir / "stage_done.txt"
    for f in (out_path, sentinel):
        if f.exists():
            f.unlink()
    cmd = (
        f"export VERSION={version} HOME={home} INSTALL_DIR={install_dir} PORT=18388 "
        f"ENSEMBLE_INSTALL_DEMO=1 GIT_CONFIG_GLOBAL={repo}/.gitconfig "
        f"GIT_CONFIG_SYSTEM=/dev/null GOMODCACHE=/home/nea/go/pkg/mod "
        f"GOCACHE=/home/nea/.cache/go-build UV_CACHE_DIR=/home/nea/.cache/uv "
        # the receipt legs are under test, NOT the stage headroom gate —
        # this host sits BELOW the 12 GiB default, so the test-only
        # threshold override is set explicitly (the gate prints its PASS
        # line with the measured avail and the test carries on)
        f"ENSEMBLE_FENCED_TEST_CONTEXT=1 ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1; "
        f"cd {repo} && bash scripts/upgrade/stage.sh sandbox --skip-build {extra_args} "
        f"> {out_path} 2>&1; echo EXIT=$? >> {out_path}; touch {sentinel}"
    )
    if extra_env:
        # extra env rides the SAME export list (VAR=VALUE tokens, space
        # separated) — appended AFTER the harness's own assignments so it
        # OVERRIDES them (later assignment wins in bash) — used by the
        # headroom-bypass arm (round 2, item 5)
        cmd = cmd.replace("ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1; ",
                          "ENSEMBLE_STAGE_MIN_AVAIL_BYTES=1 " + extra_env + "; ")
    proc = subprocess.Popen(
        ["bash", "-c", cmd], start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    import time
    for _ in range(120):
        if sentinel.exists():
            break
        time.sleep(1)
    if not sentinel.exists():
        try:
            os.killpg(proc.pid, 9)
        except ProcessLookupError:
            pass
    text = out_path.read_text() if out_path.exists() else ""
    file_rc = 0
    for line in text.splitlines():
        if line.startswith("EXIT="):
            try:
                file_rc = int(line.split("=", 1)[1])
            except ValueError:
                pass
    class Result:
        pass
    r = Result()
    r.returncode = file_rc if sentinel.exists() else 124
    r.stdout = text
    r.stderr = ""
    return r


@pytest.mark.timeout(300)
def test_receipt_content_byte_for_byte(tmp_path):
    repo, env, home = _scratch_repo(tmp_path)
    install_dir = tmp_path / "install"
    install_dir.mkdir()
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    be_art = repo / "dist" / "ensemble-prod"
    fe_art = repo / "frontend" / "dist" / "frontend" / "browser" / "index.html"
    _stamp_sidecar(repo, env, be_art, head)
    _stamp_sidecar(repo, env, fe_art, head)
    be_sidecar = Path(str(be_art) + ".build-provenance.json")
    fe_sidecar = Path(str(fe_art) + ".build-provenance.json")
    assert be_sidecar.exists() and fe_sidecar.exists()
    be_data = json.loads(be_sidecar.read_text())
    fe_data = json.loads(fe_sidecar.read_text())

    r = _run_stage(repo, home, install_dir)
    assert r.returncode == 0, r.stdout
    # the release floor/stamp gates MUST have PASSED — a floor refusal also
    # exits 78 and would otherwise masquerade as a receipt failure.
    assert "REFUSING TO STAGE" not in r.stdout, r.stdout
    assert "floor validated" in r.stdout, r.stdout
    manifest_path = install_dir / "releases" / "v0.0.1" / "manifest.json"
    assert manifest_path.exists(), r.stdout
    manifest = json.loads(manifest_path.read_text())
    assert "stage_provenance" in manifest
    sp = manifest["stage_provenance"]
    for key in ("git_head", "git_dirty", "artifact_sha256", "build_at",
                "build_tool", "artifact_path"):
        assert sp["be"][key] == be_data[key], f"be.{key} mismatch"
        assert sp["fe"][key] == fe_data[key], f"fe.{key} mismatch"
    # payload carries NO FE provenance sidecar
    fe_payload_sidecar = (install_dir / "releases" / "v0.0.1" /
                          "frontend" / "dist" / "frontend" / "browser" /
                          "index.html.build-provenance.json")
    assert not fe_payload_sidecar.exists(), "FE sidecar leaked into payload"
    # stage headroom gate (2026-12-15 lane): the `staged` journal row carries
    # the ADDITIVE field root_avail_bytes (entry-gate measurement) and the
    # frozen detail prefix is intact. Round 2 (item 3): the journal value
    # must EQUAL the gate's printed `avail=<N> B` (value fidelity, not just
    # positivity). Round 2 (item 5): a NON-bypass stage keeps the round-1
    # row shape — no headroom_bypassed key.
    printed = re.findall(r"avail=(\d+) B ", r.stdout)
    assert len(printed) == 1, (
        f"expected exactly one gate avail print on the PASS path, got {printed}"
    )
    journal = json.loads((install_dir / "releases" / "state.json").read_text())
    staged = [e for e in journal["history"] if e.get("event") == "staged"]
    assert staged, "no staged row in the journal"
    last = staged[-1]
    assert last["detail"].startswith("release v0.0.1 staged at ")
    avail = last.get("root_avail_bytes")
    assert isinstance(avail, int) and avail > 0, (
        f"root_avail_bytes missing/invalid on the staged row: {last}"
    )
    assert avail == int(printed[0]), (
        f"journal root_avail_bytes ({avail}) != gate-printed avail ({printed[0]})"
    )
    assert "headroom_bypassed" not in last, (
        f"non-bypass stage must keep the round-1 row shape: {last}"
    )


@pytest.mark.timeout(300)
def test_missing_sidecar_refuses(tmp_path):
    repo, env, home = _scratch_repo(tmp_path)
    install_dir = tmp_path / "install"
    install_dir.mkdir()
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    be_art = repo / "dist" / "ensemble-prod"
    fe_art = repo / "frontend" / "dist" / "frontend" / "browser" / "index.html"
    _stamp_sidecar(repo, env, be_art, head)
    _stamp_sidecar(repo, env, fe_art, head)
    # remove FE sidecar
    Path(str(fe_art) + ".build-provenance.json").unlink()

    # --allow-stale-stage unlocks the EARLIER freshness guard (which refuses
    # a missing sidecar with its own "no build provenance" token) so the
    # refusal under test is the RECEIPT's own absent-sidecar branch, not the
    # guard's. The receipt branch is what this module added; the guard is
    # pre-existing. The guard's own refusal is covered by
    # tests/test_stage_freshness_guard.sh (scenario iv).
    r = _run_stage(repo, home, install_dir, extra_args="--allow-stale-stage")
    assert r.returncode == 78, r.stdout
    # the RECEIPT's own wording — names WHICH sidecar (FE) and the reason.
    assert "missing build-provenance sidecar for FE" in r.stdout, r.stdout
    # the floor/stamp gates PASSED (they are validated before the manifest is
    # written) — so the exit-78 is the receipt's refusal, not a floor refusal.
    assert "floor validated" in r.stdout, r.stdout
    assert "REFUSING TO STAGE" not in r.stdout, r.stdout
    manifest_path = install_dir / "releases" / "v0.0.1" / "manifest.json"
    assert not manifest_path.exists(), r.stdout


@pytest.mark.timeout(300)
def test_malformed_sidecar_refuses(tmp_path):
    repo, env, home = _scratch_repo(tmp_path)
    install_dir = tmp_path / "install"
    install_dir.mkdir()
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    be_art = repo / "dist" / "ensemble-prod"
    fe_art = repo / "frontend" / "dist" / "frontend" / "browser" / "index.html"
    _stamp_sidecar(repo, env, be_art, head)
    _stamp_sidecar(repo, env, fe_art, head)
    # malformed: remove build_at from FE sidecar
    fe_sidecar = Path(str(fe_art) + ".build-provenance.json")
    data = json.loads(fe_sidecar.read_text())
    del data["build_at"]
    fe_sidecar.write_text(json.dumps(data))

    r = _run_stage(repo, home, install_dir)
    assert r.returncode == 78, r.stdout
    # the RECEIPT's own wording (the freshness guard tolerates a sidecar
    # without build_at — it only requires git_head/git_dirty/artifact_sha256,
    # so this refusal is reached at the receipt capture, not at the guard).
    assert "malformed build-provenance sidecar for FE" in r.stdout, r.stdout
    assert "missing required key" in r.stdout, r.stdout
    assert "floor validated" in r.stdout, r.stdout
    assert "REFUSING TO STAGE" not in r.stdout, r.stdout
    manifest_path = install_dir / "releases" / "v0.0.1" / "manifest.json"
    assert not manifest_path.exists(), r.stdout


def test_source_pin_rm_and_tree_map_order():
    text = (REPO_ROOT / "scripts" / "upgrade" / "stage.sh").read_text()
    assert 'rm -f "$STAGE_TMP/frontend/dist/frontend/browser/index.html.build-provenance.json"' in text
    rm_idx = text.index('rm -f "$STAGE_TMP/frontend/dist/frontend/browser/index.html.build-provenance.json"')
    after = text[rm_idx:]
    assert "frontend_manifest" in after or "frontend_map" in after or "FRONTEND_TREE" in after


def test_manifest_heredoc_contains_stage_provenance_key():
    text = (REPO_ROOT / "scripts" / "upgrade" / "stage.sh").read_text()
    assert "stage_provenance" in text
    heredoc_idx = text.index('cat > "$STAGE_TMP/manifest.json"')
    assert "stage_provenance" in text[heredoc_idx:]


@pytest.mark.timeout(300)
def test_bypassed_stage_records_headroom_bypassed(tmp_path):
    """Round 2 (item 5), END-TO-END: a full stage that ran the entry gate
    under the EXPLICIT low-disk bypass (20 TB test-only threshold +
    ENSEMBLE_STAGE_ALLOW_LOW_DISK=1) succeeds LOUDLY (the bypass note names
    the override) and its `staged` journal row carries BOTH additive fields —
    root_avail_bytes (equal to the gate's printed avail, item 3) AND
    headroom_bypassed:true — while the frozen detail prefix stays intact."""
    repo, env, home = _scratch_repo(tmp_path)
    install_dir = tmp_path / "install"
    install_dir.mkdir()
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    _stamp_sidecar(repo, env, repo / "dist" / "ensemble-prod", head)
    _stamp_sidecar(repo, env,
                   repo / "frontend" / "dist" / "frontend" / "browser" / "index.html",
                   head)
    r = _run_stage(
        repo, home, install_dir,
        extra_env=("ENSEMBLE_STAGE_MIN_AVAIL_BYTES=20000000000000 "
                   "ENSEMBLE_STAGE_ALLOW_LOW_DISK=1"),
    )
    assert r.returncode == 0, r.stdout
    # the bypass was LOUD: the note names the override verbatim
    assert "BYPASSED" in r.stdout, r.stdout
    assert "ENSEMBLE_STAGE_ALLOW_LOW_DISK=1" in r.stdout, r.stdout
    printed = re.findall(r"avail=(\d+) B ", r.stdout)
    assert len(printed) == 1, f"expected one gate avail print, got {printed}"
    journal = json.loads((install_dir / "releases" / "state.json").read_text())
    staged = [e for e in journal["history"] if e.get("event") == "staged"]
    assert staged, "no staged row in the journal"
    last = staged[-1]
    assert last["detail"].startswith("release v0.0.1 staged at ")
    assert last.get("root_avail_bytes") == int(printed[0]), last
    assert last.get("headroom_bypassed") is True, last
    # key order keeps the additive keys after the core shape
    assert list(last.keys()) == ["ts", "event", "detail", "root_avail_bytes",
                                 "headroom_bypassed"], last
