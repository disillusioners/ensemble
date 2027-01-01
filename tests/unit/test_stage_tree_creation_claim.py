"""Stage-tree OWNERSHIP BY CONSTRUCTION — the creation helper + the one authority.

This file pins the 2026-12-27 commission (house-reliability-pack, module
``hrp-stagecreate``), round 1 fixes included:

1. **THE HELPER** ``scripts/maintenance/create_stage_tree.sh`` creates a
   release-stage worktree AND prints the exact ``wt.claim.<slug>`` row
   payload the creating lane writes AT CREATION (before ``stage.sh`` runs).
   The payload MUST carry every field the Close Gate's S2-O2 leg reads:
   ``path``, ``slug``, ``branch``, ``state``, ``role``, ``release_version``,
   ``stage_tag``, ``head_sha`` and the owner instance.  A MISSING field is
   RED — the gate reads those two fields by EQUALITY, so a payload that
   drops one of them silently loses the ownership transfer.
2. **THE PAYLOAD'S ``state`` IS THE HOUSE LIVE-CLAIM VOCABULARY** (``active``).
   The ownership census reads ``state`` against two CLOSED vocabularies —
   live = {active, claimed, running, open}, dead = {closed, released, done,
   retired, merged}.  A state in NEITHER (``staged``) is out of vocabulary:
   on the owner-unresolved fallback path it yields
   ``state_nonlive_owner_unresolved:<state>`` -> UNKNOWN -> the tree is
   classified OWNERSHIP_UNKNOWN and REFUSED — the exact defect the
   creation-time row exists to fix.
3. **THE HELPER FAILS CLOSED** when the tree cannot be created: a non-zero
   exit, a named reason, and NO payload on stdout.  A helper that prints a
   claim row for a tree that does not exist is the worst possible failure:
   it would make the Close Gate attribute ownership to a phantom tree.
4. **THE HELPER NEVER WRITES THE KV ROW ITSELF** — the store is partitioned
   by the caller's ``context_key``, so only the lane's own tool call lands in
   the lane's partition.  The helper PRINTS the call instead.
5. **THE STALE-BASE FENCE** — the default repo (the canonical checkout) is
   CHRONICALLY BEHIND ``origin/latest``, so a tree created from it stages a
   STALE base.  The helper REFUSES (``repo-behind-origin-latest``) unless
   the caller passes the EXPLICIT ``--allow-behind``.  The helper never
   fetches and never fast-forwards the repo.
6. **A POST-CREATE REFUSAL NAMES WHAT IT LEFT BEHIND** — the tree EXISTS,
   carries NO claim row, and must be removed BY HAND (never ``--force``,
   never ``rm -rf``; the script removes nothing).
7. **THE DOC PINS** — the sibling runbook carries the ONE AUTHORITY PER
   TREE statement, the S2-O3 creator-gone leg (creator identity from
   EITHER owner-bearing census row family), the TWO RETIRE SHAPES, the
   ONE-MODEL S2-O1 statement (an OPERATOR/HUMAN check, NEVER an executor
   leg — reconciled 2026-12-28) and the field contract; the
   retire runbook carries the SAME authority statement.

Every fixture is a THROWAWAY git repo under pytest's ``tmp_path`` — the real
host trees are never touched, no tree is ever created under the live install
or any other live path, and no live-shaped path is ever resolved (no
``HOME``-derived install dir is used anywhere in this file).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
HELPER = REPO_ROOT / "scripts" / "maintenance" / "create_stage_tree.sh"
LIFECYCLE_RUNBOOK = REPO_ROOT / "docs" / "runbooks" / "stage-tree-lifecycle.md"
RETIRE_RUNBOOK = REPO_ROOT / "docs" / "runbooks" / "disk-stage-tree-retire.md"

PAYLOAD_BEGIN = "wt-claim-payload-begin"
PAYLOAD_END = "wt-claim-payload-end"

#: The fields the Close Gate's S2-O2 leg reads (plus the house row shape).
#: A payload missing ANY of them is a RED.
REQUIRED_FIELDS = (
    "path",
    "slug",
    "branch",
    "state",
    "role",
    "release_version",
    "stage_tag",
    "head_sha",
    "owner_instance",
)

#: The house LIVE-claim vocabulary (disk_reclaim_eligibility.py:2028).
LIVE_STATE_VOCABULARY = ("active", "claimed", "running", "open")
#: The house DEAD-claim vocabulary (disk_reclaim_eligibility.py:2027).
DEAD_STATE_VOCABULARY = ("closed", "released", "done", "retired", "merged")

OWNER_INSTANCE = "inst-0f1e2d3c4b5a6978"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


@pytest.fixture()
def stage_repo(tmp_path: Path) -> Path:
    """A throwaway repo carrying one release tag (``v0.33.1``)."""
    repo = tmp_path / "src"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
    _git(repo, "config", "user.email", "t@example.test")
    _git(repo, "config", "user.name", "fixture")
    (repo / "app.txt").write_text("fixture\n", encoding="utf-8")
    _git(repo, "add", "app.txt")
    _git(repo, "commit", "-m", "base")
    _git(repo, "tag", "v0.33.1")
    return repo


@pytest.fixture()
def behind_repo(tmp_path: Path) -> Path:
    """A repo whose HEAD is a STRICT ancestor of its ``origin/latest``."""
    origin = tmp_path / "origin.git"
    src = tmp_path / "src"
    subprocess.run(
        ["git", "init", "--bare", "-b", "latest", str(origin)], check=True, capture_output=True
    )
    subprocess.run(["git", "init", "-b", "main", str(src)], check=True, capture_output=True)
    _git(src, "config", "user.email", "t@example.test")
    _git(src, "config", "user.name", "fixture")
    _git(src, "remote", "add", "origin", str(origin))
    (src / "app.txt").write_text("fixture\n", encoding="utf-8")
    _git(src, "add", "app.txt")
    _git(src, "commit", "-m", "base")
    _git(src, "tag", "v0.33.1")
    base = _git(src, "rev-parse", "HEAD")
    # a newer commit, pushed: origin/latest moves AHEAD of the tagged base
    (src / "app2.txt").write_text("newer\n", encoding="utf-8")
    _git(src, "add", "app2.txt")
    _git(src, "commit", "-m", "newer")
    _git(src, "push", "origin", "HEAD:refs/heads/latest")
    # the local HEAD goes back to the tagged base -> a STRICT ancestor of
    # origin/latest (the canonical checkout's shape)
    _git(src, "checkout", "--detach", base)
    return src


def _run_helper(repo: Path, stage_path: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "0.33.1",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(repo),
            "--stage-path",
            str(stage_path),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _payload(stdout: str) -> dict:
    """Parse the printed claim-row payload (the JSON block between the markers)."""
    begin = stdout.index(PAYLOAD_BEGIN) + len(PAYLOAD_BEGIN)
    end = stdout.index(PAYLOAD_END)
    return json.loads(stdout[begin:end].strip())


def _has_payload(stdout: str) -> bool:
    return PAYLOAD_BEGIN in stdout and PAYLOAD_END in stdout


# ---------------------------------------------------------------------------
# 1 — the helper: the payload carries EVERY required field
# ---------------------------------------------------------------------------


def test_helper_payload_carries_every_required_field(stage_repo: Path, tmp_path: Path) -> None:
    """A missing field = RED: the gate reads release_version/stage_tag by EQUALITY."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode == 0, proc.stderr
    assert _has_payload(proc.stdout), proc.stdout
    payload = _payload(proc.stdout)

    for field in REQUIRED_FIELDS:
        assert field in payload, f"the payload must carry the field {field!r}"
        assert payload[field] not in (None, ""), f"the field {field!r} must not be empty"

    # The values are the tree's, not placeholders.
    assert payload["path"] == str(stage_path)
    assert payload["role"] == "release-stage"
    assert payload["release_version"] == "0.33.1"
    assert payload["stage_tag"] == "v0.33.1"
    assert payload["owner_instance"] == OWNER_INSTANCE
    assert payload["branch"] == "none"
    assert re.fullmatch(r"[0-9a-f]{40}", payload["head_sha"]), payload["head_sha"]
    assert payload["head_sha"] == _git(stage_path, "rev-parse", "HEAD")


def test_helper_payload_state_is_the_house_live_claim_vocabulary(
    stage_repo: Path, tmp_path: Path
) -> None:
    """`state` MUST be a LIVE-vocabulary value: `staged` is in NEITHER vocabulary."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode == 0, proc.stderr
    payload = _payload(proc.stdout)
    state = payload["state"]
    assert state in LIVE_STATE_VOCABULARY, (
        f"the payload state {state!r} is outside the live vocabulary "
        f"{LIVE_STATE_VOCABULARY}"
    )
    assert state not in DEAD_STATE_VOCABULARY
    # The out-of-vocabulary value that defeats the item's purpose.
    assert state != "staged", (
        "'staged' is in NEITHER house vocabulary: on the owner-unresolved "
        "fallback path it yields state_nonlive_owner_unresolved -> UNKNOWN -> "
        "the tree is refused as OWNERSHIP_UNKNOWN"
    )


def _strip_comments(script: str) -> str:
    """Drop the shell comment markers so a wrapped header phrase can be read."""
    out = []
    for line in script.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            out.append(stripped.lstrip("#").strip())
        else:
            out.append(line)
    return "\n".join(out)


def test_helper_header_states_the_state_vocabulary_rule() -> None:
    """The helper's header says WHY the state is `active`."""
    script = _flat(_strip_comments(HELPER.read_text(encoding="utf-8")))
    assert '"active" — THE HOUSE LIVE-CLAIM VOCABULARY' in script
    assert "live = {active, claimed, running, open}" in script
    assert "dead = {closed, released, done, retired, merged}" in script
    assert "state_nonlive_owner_unresolved" in script


def test_helper_payload_key_is_the_claim_row_key(stage_repo: Path, tmp_path: Path) -> None:
    """The printed key is ``wt.claim.<slug>`` and the payload's slug matches it."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode == 0, proc.stderr
    payload = _payload(proc.stdout)
    key_line = next(
        ln for ln in proc.stdout.splitlines() if ln.startswith("wt-claim-key:")
    )
    key = key_line.split(":", 1)[1].strip()
    assert key == f"wt.claim.{payload['slug']}"
    assert payload["slug"] == "stage-0.33.1"


def test_helper_prints_the_lane_write_call_and_never_writes_it(
    stage_repo: Path, tmp_path: Path
) -> None:
    """The KV row is PRINTED, not written: the store is partition-scoped."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode == 0, proc.stderr
    assert "shared_meta_kv(set_kv=" in proc.stdout
    assert "it MUST land BEFORE stage.sh runs" in proc.stdout

    # The helper itself must never CALL the tool: every mention of it is a
    # comment or the printed instruction line.
    script = HELPER.read_text(encoding="utf-8")
    for line in script.splitlines():
        if "shared_meta_kv" not in line:
            continue
        stripped = line.lstrip()
        assert stripped.startswith("#") or "printf" in line, (
            "the helper must not CALL shared_meta_kv, only print the call: "
            f"{line!r}"
        )


def test_helper_prohibits_the_dangerous_git_verbs() -> None:
    """Never --force, never rm -rf, never git clean (in the EXECUTABLE body)."""
    script = HELPER.read_text(encoding="utf-8")
    body = "\n".join(
        ln for ln in script.splitlines() if not ln.lstrip().startswith("#")
    )
    # The ONLY body occurrence of those words is the PROHIBITION hint the
    # left-behind notice prints — it is stripped before the check.
    body_wo_hint = body.replace(
        "(NEVER --force, NEVER rm -rf; this script removes nothing)", ""
    )
    assert "--force" not in body_wo_hint
    assert "rm -rf" not in body_wo_hint
    assert "git clean" not in body_wo_hint
    # The prohibitions are still WRITTEN DOWN in the header.
    assert "never `--force` on a git verb" in script
    assert "never `rm -rf` a tree" in script
    assert "`git clean`" in script


# ---------------------------------------------------------------------------
# 2 — the helper FAILS CLOSED
# ---------------------------------------------------------------------------


def test_helper_fails_closed_when_the_tag_is_missing(
    stage_repo: Path, tmp_path: Path
) -> None:
    """No tag -> no tree, no payload, a named reason, a non-zero exit."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "0.33.9",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(stage_repo),
            "--stage-path",
            str(stage_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0, "a tree that cannot be created must NOT exit 0"
    assert not _has_payload(proc.stdout), proc.stdout
    assert "wt-stage-create-refuse:" in proc.stderr
    assert "reason=tag-not-found" in proc.stderr
    assert not stage_path.exists()


def test_helper_fails_closed_when_the_target_path_exists(
    stage_repo: Path, tmp_path: Path
) -> None:
    """An existing path is refused, never removed and never overwritten."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    stage_path.mkdir()
    (stage_path / "keep.txt").write_text("keep\n", encoding="utf-8")

    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode != 0
    assert not _has_payload(proc.stdout), proc.stdout
    assert "reason=stage-path-exists" in proc.stderr
    # The existing path is untouched.
    assert (stage_path / "keep.txt").read_text(encoding="utf-8") == "keep\n"


def test_helper_fails_closed_without_an_owner_instance(
    stage_repo: Path, tmp_path: Path
) -> None:
    """The payload must carry the owner instance — without it, no tree is made."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    proc = subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "0.33.1",
            "--repo",
            str(stage_repo),
            "--stage-path",
            str(stage_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )

    assert proc.returncode != 0
    assert not _has_payload(proc.stdout), proc.stdout
    assert "--owner-instance" in proc.stderr
    assert not stage_path.exists()


def test_helper_refuses_a_path_inside_the_live_install(
    stage_repo: Path, tmp_path: Path
) -> None:
    """The helper never writes under the LIVE INSTALL."""
    proc = subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "0.33.1",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(stage_repo),
            "--stage-path",
            "/home/nea/agents-ensemble/data/never-written",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    assert not _has_payload(proc.stdout), proc.stdout
    assert "reason=stage-path-inside-live-install" in proc.stderr
    assert not Path("/home/nea/agents-ensemble/data/never-written").exists()


def test_helper_refuses_a_non_release_shaped_version(
    stage_repo: Path, tmp_path: Path
) -> None:
    """A version that is not dot-numeric is refused (house version shape)."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v6"
    proc = subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "v6",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(stage_repo),
            "--stage-path",
            str(stage_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0
    assert not _has_payload(proc.stdout), proc.stdout
    assert "reason=version-not-release-shaped" in proc.stderr
    assert not stage_path.exists()


# ---------------------------------------------------------------------------
# 3 — the stale-base fence (the canonical checkout is BEHIND origin/latest)
# ---------------------------------------------------------------------------


def test_helper_refuses_a_repo_behind_origin_latest(
    behind_repo: Path, tmp_path: Path
) -> None:
    """A base behind origin/latest stages a STALE artifact — refuse by default."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(behind_repo, stage_path)

    assert proc.returncode != 0, "a stale base must NOT be staged silently"
    assert not _has_payload(proc.stdout), proc.stdout
    assert "reason=repo-behind-origin-latest" in proc.stderr
    assert not stage_path.exists()


def test_helper_allows_a_behind_repo_with_the_explicit_flag(
    behind_repo: Path, tmp_path: Path
) -> None:
    """The escape is EXPLICIT: --allow-behind, and the receipt says so."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(behind_repo, stage_path, "--allow-behind")

    assert proc.returncode == 0, proc.stderr
    assert _has_payload(proc.stdout), proc.stdout
    receipt = next(
        ln for ln in proc.stdout.splitlines() if ln.startswith("wt-stage-create:")
    )
    assert "allow-behind=yes" in receipt
    assert stage_path.exists()


def test_helper_does_not_refuse_a_repo_at_origin_latest(
    behind_repo: Path, tmp_path: Path
) -> None:
    """No false red: a repo AT origin/latest is not behind it."""
    _git(behind_repo, "checkout", "--detach", "origin/latest")
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    proc = _run_helper(behind_repo, stage_path)

    assert proc.returncode == 0, proc.stderr
    assert "repo-behind-origin-latest" not in proc.stderr
    receipt = next(
        ln for ln in proc.stdout.splitlines() if ln.startswith("wt-stage-create:")
    )
    assert "allow-behind=no" in receipt


def test_helper_never_syncs_the_source_repo() -> None:
    """The fence REFUSES; it never fetches or fast-forwards the repo."""
    script = HELPER.read_text(encoding="utf-8")
    body = "\n".join(
        ln for ln in script.splitlines() if not ln.lstrip().startswith("#")
    )
    assert "fetch" not in body
    assert "pull" not in body
    assert "merge --ff" not in body
    assert "reset --hard" not in body
    assert "never fetch or" in script
    assert "NEVER FETCHES AND NEVER FAST-FORWARDS" in script


# ---------------------------------------------------------------------------
# 4 — a post-create refusal names what it left behind
# ---------------------------------------------------------------------------


def test_helper_post_create_refusal_names_what_it_left_behind(
    stage_repo: Path, tmp_path: Path
) -> None:
    """A refusal AFTER the creation says: the tree EXISTS, NO claim row, BY HAND.

    The stage path carries a `..` segment: git REGISTERS the RESOLVED path, so
    the registry check fails deterministically AFTER the tree was created.
    """
    sub = tmp_path / "sub"
    sub.mkdir()
    stage_path = sub / ".." / "wt-stage-v0.33.1"
    proc = _run_helper(stage_repo, stage_path)

    assert proc.returncode != 0
    assert not _has_payload(proc.stdout), proc.stdout
    assert "reason=tree-not-registered" in proc.stderr
    # The left-behind notice is PART of the refusal.
    assert "wt-stage-create-left-behind:" in proc.stderr
    assert "state=TREE-EXISTS" in proc.stderr
    assert "claim-row=NONE" in proc.stderr
    assert "removal=BY-HAND" in proc.stderr
    assert "NEVER --force" in proc.stderr
    assert "NEVER rm -rf" in proc.stderr
    assert str(stage_path) in proc.stderr
    # The tree really is left behind — the script removed NOTHING.
    assert (tmp_path / "wt-stage-v0.33.1").exists()


def test_every_post_create_refusal_emits_the_left_behind_notice() -> None:
    """No post-create refusal may forget the left-behind notice."""
    script = HELPER.read_text(encoding="utf-8")
    for reason in (
        "worktree-add-failed",
        "head-unreadable",
        "head-mismatch",
        "tree-not-registered",
    ):
        assert f'refuse_after_create "{reason}"' in script, (
            f"the post-create refusal {reason!r} must go through refuse_after_create"
        )
    # Exactly ONE emitter of the notice — the post-create refusal helper.
    body = "\n".join(
        ln for ln in script.splitlines() if not ln.lstrip().startswith("#")
    )
    assert body.count("wt-stage-create-left-behind:") == 1
    assert "removal=BY-HAND" in script
    assert "claim-row=NONE" in script


# ---------------------------------------------------------------------------
# 5 — the doc pins: ONE authority per tree
# ---------------------------------------------------------------------------


def _flat(text: str) -> str:
    return " ".join(text.split())


@pytest.fixture(scope="module")
def lifecycle() -> str:
    return LIFECYCLE_RUNBOOK.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def retire() -> str:
    return RETIRE_RUNBOOK.read_text(encoding="utf-8")


def _authority_section(lifecycle: str) -> str:
    """The ONE AUTHORITY PER TREE section — its own written statement."""
    assert "### THE ONE AUTHORITY PER TREE" in lifecycle, (
        "the runbook must carry the ONE AUTHORITY PER TREE section"
    )
    start = lifecycle.index("### THE ONE AUTHORITY PER TREE")
    end = lifecycle.index("## 1. RULE", start)
    return _flat(lifecycle[start:end])


def test_runbook_states_the_one_authority_per_tree(lifecycle: str) -> None:
    """ONE authority per tree: creator, closer, creator-gone closer, non-closer."""
    section = _authority_section(lifecycle)
    assert (
        "### THE ONE AUTHORITY PER TREE (2026-12-27) — CREATOR, CLOSER, CREATOR-GONE"
        in section
    )
    for role in (
        "THE CREATOR",
        "THE CLOSER (normal)",
        "THE CLOSER (creator-gone)",
        "THE NON-CLOSER",
    ):
        assert role in section, f"the authority section must name {role}"
    # The creator writes the claim row AT CREATION, with the house helper.
    assert "scripts/maintenance/create_stage_tree.sh" in section
    assert "AT CREATION" in section
    # The contradiction is reconciled, not left standing.
    assert "IS TRUE ONLY WHILE THE CREATOR IS ALIVE" in section
    # §5 points at the same statement.
    assert "THE ONE AUTHORITY PER TREE IS STATED AT THE TOP OF THIS RUNBOOK" in lifecycle


def test_runbook_qualifies_the_never_closes_it_clause(lifecycle: str) -> None:
    """§5's 'never closes it' is qualified by the creator-is-alive condition."""
    section = lifecycle[lifecycle.index("## 5. VERBS") : lifecycle.index("## 6. RECEIPT")]
    at = section.index("never closes it")
    window = section[at : at + 260]
    assert "WHILE" in window and "ALIVE" in window, window


def test_runbook_carries_the_s2_o3_creator_gone_leg(lifecycle: str) -> None:
    """The S2-O3 leg names its four legs and what it does NOT relax."""
    flat = _flat(lifecycle)
    assert "S2-O3 CREATOR-GONE CLOSE" in flat
    assert "REGISTRY ATTRIBUTION" in flat
    assert "CREATOR INSTANCE TERMINAL" in flat
    assert "S1 DONE-PURPOSE" in flat
    assert "S4 UNOCCUPIED" in flat
    # It replaces the OWNERSHIP leg only.
    assert "S2-O3 NEVER RELAXES S1, S3, S4, S5 OR S6" in flat


def test_runbook_s2_o3_takes_the_creator_from_either_owner_bearing_row(
    lifecycle: str,
) -> None:
    """The creator identity comes from EITHER owner-bearing census row family."""
    flat = _flat(lifecycle)
    assert (
        "THE CREATOR IDENTITY COMES FROM WHICHEVER OWNER-BEARING CENSUS ROW NAMES "
        "THAT PATH" in flat
    )
    assert "wt.active.<branch>.<task-id>" in flat
    assert "BOTH families carry `owner_instance`" in flat
    # No owner-bearing row at all -> the refusal stands.
    assert "A TREE WITH NO OWNER-BEARING ROW AT ALL" in flat
    assert "reason=no-claim-row" in flat


def test_runbook_s2_o1_is_an_operator_check_never_an_executor_leg(
    lifecycle: str,
) -> None:
    """S2-O1 IS AN OPERATOR/HUMAN CHECK — NEVER AN EXECUTOR LEG (RECONCILED).

    DELIBERATE PIN CHANGE (2026-12-28, fix-round-2 M1 + the M3 contradiction):
    the OLD pin asserted the §S2-O1 heading's "MACHINE-CHECKABLE (SUPERSEDES
    THE SPEC-ONLY TEXT)" claim. That claim was FALSE in exactly the N1 way —
    the executor performs no journal read and never emits S2-O1 — so the
    heading was reconciled to ONE model (S2-O1 operator check / S2-O2 the
    executor-read claim-row leg / S2-O3 the creator-gone leg) and THIS pin
    now asserts the reconciled statement and the STRUCK claim's absence.
    A pin left asserting a false claim is worse than a changed pin.

    MUTANT (must be RED): restore the old "MACHINE-CHECKABLE" heading — the
    struck-claim pin below then fails.
    """
    flat = _flat(lifecycle)
    assert "S2-O1 CREATION RECEIPT — AN OPERATOR/HUMAN CHECK" in flat
    assert "NEVER AN EXECUTOR LEG" in flat
    # the struck claim is GONE — everywhere in the runbook
    assert "MACHINE-CHECKABLE" not in flat
    # the one-model statement is present
    assert "S2-O1" in flat and "OPERATOR/HUMAN check" in flat
    assert "is THE executor-read leg" in flat
    assert "S2-O3 is the creator-gone leg" in flat
    # the substance that must survive: the journal line, the daemon-log
    # gap, the operator grep recipe, and the fallback framing
    assert "THE CREATION RECEIPT IS THE SYSTEMD USER JOURNAL" in flat
    assert "ensemble-exec-" in flat
    assert "THE DAEMON LOG RECORDS NEITHER THE ADD NOR THE REMOVE" in flat
    assert "journalctl --user" in flat
    # It is a fallback, never the primary leg.
    assert "A FALLBACK — NEVER THE PRIMARY LEG" in flat


def test_runbook_field_contract_states_the_live_claim_vocabulary(lifecycle: str) -> None:
    """The field contract says the row's `state` is `active`, NOT `staged`."""
    flat = _flat(lifecycle)
    assert "THE FIELD CONTRACT (2026-07-27)" not in flat  # the date is 2026-12-27
    assert "THE FIELD CONTRACT (2026-12-27)" in flat
    assert "`state` IS `active` — THE HOUSE LIVE-CLAIM VOCABULARY, NOT `staged`" in flat
    assert "live = {`active`, `claimed`, `running`, `open`}" in flat
    assert "dead = {`closed`, `released`, `done`, `retired`, `merged`}" in flat
    assert "state_nonlive_owner_unresolved:<state>" in flat
    assert (
        "THE STAGED-NESS OF THE RELEASE IS CARRIED BY THE `stage_tag` FIELD" in flat
    )


def test_runbook_states_the_two_retire_shapes(lifecycle: str) -> None:
    """Two shapes, and which one applies where; never a bulk delete."""
    flat = _flat(lifecycle)
    assert "THE TWO RETIRE SHAPES" in flat
    assert "SHAPE A — GIT-LANE WORKTREE MODE (DELETE; the lane's OWN rows)" in flat
    assert "SHAPE B — RETIRE EXECUTOR (RETIRE IN PLACE; rows the closer does NOT own)" in flat
    # Shape A: delete, one key per call, read-back {}.
    assert 'delete_keys=["wt.claim.<slug>"]' in flat
    assert "one key per call, read-back `{}`" in flat
    # Shape B: jsonb_set on meta_value, the row KEPT.
    assert "jsonb_set(meta_value,'{state}','\"retired\"')" in flat
    assert "KEPT for audit" in flat
    # Never a bulk delete.
    assert "NEVER BULK-DELETE CLAIM ROWS" in flat
    assert "closed per-row, with a receipt" in flat


def test_retire_runbook_carries_the_same_authority_statement(retire: str) -> None:
    """The retire runbook states the SAME authority, in the same substance."""
    assert "## THE ONE AUTHORITY PER TREE" in retire, (
        "the retire runbook must carry the aligned ONE AUTHORITY PER TREE section"
    )
    start = retire.index("## THE ONE AUTHORITY PER TREE")
    end = retire.index("## Rule set (as implemented)", start)
    section = _flat(retire[start:end])
    assert "ALIGNED WITH THE SIBLING RUNBOOK" in section
    assert "S2-O3 CREATOR-GONE CLOSE" in section
    for role in (
        "THE CREATOR",
        "THE CLOSER (normal)",
        "THE CLOSER (creator-gone)",
        "THE NON-CLOSER",
    ):
        assert role in section, f"the aligned section must name {role}"
    assert "scripts/maintenance/create_stage_tree.sh" in section
    assert "BY CONSTRUCTION" in section
    # The creator identity rule is the SAME rule on both sides.
    assert "WHICHEVER OWNER-BEARING CENSUS ROW NAMES THAT PATH" in section
    assert "wt.active.<branch>.<task-id>" in section
    assert "NO owner-bearing row at all stays `reason=no-claim-row`" in section


def test_retire_runbook_states_the_two_retire_shapes(retire: str) -> None:
    """The retire side names BOTH shapes and says which one the executor uses."""
    flat = _flat(retire)
    assert "THE TWO RETIRE SHAPES" in flat
    assert "SHAPE A — GIT-LANE WORKTREE MODE (DELETE; the lane's OWN rows)" in flat
    assert "SHAPE B — RETIRE EXECUTOR (RETIRE IN PLACE; rows the closer does NOT own)" in flat
    assert "jsonb_set(meta_value,'{state}','\"retired\"')" in flat
    assert "one key per call, read-back `{}`" in flat
    assert "NEVER BULK-DELETE CLAIM ROWS" in flat


def test_retire_runbook_records_the_new_creation_site(retire: str) -> None:
    """The 'no code site creates stage trees' finding is amended, not rewritten."""
    flat = _flat(retire)
    assert "AMENDED 2026-12-27" in flat
    assert "THERE IS NOW A CREATION SITE" in flat
    assert "scripts/maintenance/create_stage_tree.sh" in flat
    # The row's state is the LIVE vocabulary, not `staged`.
    assert "THE ROW'S `state` IS `active`, NOT `staged`" in flat


# ── THE REVIEWER ROUND (2026-12-28) — THE DOC PINS FOR BLOCKING-1/2 + NIT-8 ──
#
# The reviewer found that the RUNBOOK claimed more than the CODE emits:
#   * it said the `creation-receipt=journal(...)` token "is recorded in the
#     close receipt" — the executor never emits that token;
#   * it named the ownership leg as `S2-O1 | S2-O2 | S2-O3` — the executor
#     emits S2-O2 or S2-O3 only;
#   * it said a helper-created tree "leaves NO `ensemble-exec-*` journal
#     line" — a bash-tool run DOES leave one (carrying
#     `create_stage_tree.sh`, not `worktree add`);
#   * it said "a non-empty match IS the receipt" — a match is an INDICATOR.
#
# Every pin below is MUTATION-MEANINGFUL: restoring the struck claim turns
# the pin RED.

def test_runbook_no_longer_claims_the_executor_records_the_creation_receipt(
    lifecycle: str,
) -> None:
    """S2-O1 IS AN OPERATOR CHECK — THE EXECUTOR NEVER EMITS THAT TOKEN.

    MUTANT (must be RED): restore "it is recorded in the close receipt
    beside the other legs" — the pin then finds the struck claim again.
    """
    flat = _flat(lifecycle)
    assert "S2-O1 IS AN OPERATOR/HUMAN CHECK" in flat
    assert "THE EXECUTOR NEVER PERFORMS IT AND NEVER EMITS THAT TOKEN" in flat
    # the STRUCK claim is gone
    assert "and it is recorded in the close receipt beside the other legs" \
        not in flat
    assert "is recorded in the close receipt" not in flat
    # the executor's own receipt names S2-O2 or S2-O3 — never S2-O1
    assert ("`ownership-leg=S2-O2` (the claim row), `ownership-leg=S2-O1`"
            not in flat)
    assert "`ownership-leg=S2-O1` IS NEVER EMITTED BY THE EXECUTOR" in flat


def test_runbook_receipt_section_names_the_ownership_leg_and_refuses_without_one(
    lifecycle: str,
) -> None:
    """THE RECEIPT NAMES THE LEG — AND A LEGLESS CLOSE IS REFUSED."""
    flat = _flat(lifecycle)
    assert "ownership-leg=<S2-O2|S2-O3(owner=<instance[:8]>,registry=<path>)>" in flat
    assert "THE LEG IS NEVER `-` AND NEVER NULL" in flat
    assert "reason=ownership-leg-undetermined" in flat
    assert "a close with no ownership leg named is an incomplete receipt" in flat


def test_runbook_names_the_kv_retire_verb_the_seat_and_the_repair_log_receipt(
    lifecycle: str,
) -> None:
    """THE VERB, THE SEAT, THE THREE GATES AND THE RECEIPT ARE NAMED.

    MUTANT (must be RED): drop the verb/seat block from the SHAPE B
    section — the pin then finds no `ens_db_repair_execute` and no
    `maintenancer`.
    """
    flat = _flat(lifecycle)
    assert "THE VERB: `ens_db_repair_execute`" in flat
    assert "THE SEAT: `maintenancer`" in flat
    assert "THE THREE GATES:" in flat
    assert "ENSEMBLE_REPAIR_ENABLED" in flat
    assert "single-use confirm nonce" in flat
    assert "THE RECEIPT: the `repair_log` ROW ID" in flat
    # the shared_meta_kv limitation is stated (it cannot reach a foreign
    # partition)
    assert "`shared_meta_kv` CANNOT do this job" in flat
    # the unresolved-id path is documented
    assert "THE ROW ID, AND WHAT TO PRINT WHEN IT IS UNKNOWN" in flat
    assert "id=unresolved" in flat
    assert "A PREDICATE THAT IS NOT THE RUNBOOK'S SHAPE IS NEVER PRINTED" in flat


def test_runbook_s2_o1_journal_match_is_an_indicator_not_proof(lifecycle: str) -> None:
    """A NON-EMPTY MATCH IS AN INDICATOR — THE OPERATOR CONFIRMS IT.

    MUTANT (must be RED): restore "A non-empty match IS the receipt" — the
    pin then finds the over-strong claim again.
    """
    flat = _flat(lifecycle)
    assert "A NON-EMPTY MATCH IS AN INDICATOR, NOT PROOF" in flat
    assert "A non-empty match IS the receipt" not in flat
    assert "the OPERATOR can confirm" in flat


def test_runbook_s2_o1_states_the_bash_tool_journal_line_precision(
    lifecycle: str,
) -> None:
    """THE HELPER-CREATED TREE DOES LEAVE A JOURNAL LINE THROUGH THE BASH TOOL.

    The wording was IMPRECISE; the CONCLUSION (S2-O2 carries such a tree)
    still holds.

    MUTANT (must be RED): restore "leaves NO `ensemble-exec-*` journal line"
    without the bash-tool precision — the pin then finds the imprecise
    claim again.
    """
    flat = _flat(lifecycle)
    assert "THROUGH THE BASH TOOL" in flat
    assert "DOES leave a `Started ensemble-exec-*` journal line" in flat
    assert "create_stage_tree.sh" in flat
    assert "the CONCLUSION (such a tree is carried by S2-O2) still holds" in flat


def test_runbook_documents_the_post_close_kv_verification_leg(
    lifecycle: str,
) -> None:
    """THE DEBT IS VISIBLE — THE POST-CLOSE VERIFICATION LEG IS DOCUMENTED."""
    flat = _flat(lifecycle)
    assert "THE POST-CLOSE VERIFICATION LEG (2026-12-27)" in flat
    assert "wt-stage-kv-overdue: path=<path> key=<meta_key> state=active " \
        "reason=kv-retire-overdue" in flat
    assert "records `kv_retire_overdue: true`" in flat
    assert "THE DEBT IS VISIBLE, NEVER SILENT" in flat


def test_the_rendered_commission_names_the_kv_retire_verb_and_the_seat() -> None:
    """THE COMMISSION NAMES THE VERB AND THE SEAT — IT NEVER SAID "THE
    APPLYING LANE RUNS IT" AND NAMED NOTHING.

    The rendered stage-tree commission is the lane's briefing: it must say
    WHICH verb executes the printed statement, WHICH seat may call it, what
    its three gates are, and what its receipt is.

    MUTANT (must be RED): drop the verb + seat from the commission — the
    pin then finds no `ens_db_repair_execute` and no `maintenancer`.
    """
    from daemon.services.disk_watchdog import stage_tree_leg as leg

    text = leg.build_stage_tree_commission(
        None, population="host:/", reason="aged stage trees")
    flat = " ".join(text.split())
    assert "ens_db_repair_execute" in flat
    assert "maintenancer" in flat
    assert "THE VERB IS `ens_db_repair_execute`" in flat
    assert "THE SEAT IS `maintenancer`" in flat
    assert "ENSEMBLE_REPAIR_ENABLED" in flat
    assert "single-use confirm nonce" in flat
    assert "repair_log" in flat
    # the commission also names the ownership leg on the receipt
    assert "ownership-leg=S2-O2" in flat
    assert "ownership-leg=S2-O3(" in flat


# ── THE REVIEWER FOLLOW-UP (2026-12-28) — THE RETIRE RUNBOOK'S VERB/SEAT ──
#
# The reviewer asked that the SIBLING runbook (disk-stage-tree-retire.md)
# name the same verb/seat/gates/receipt that the lifecycle runbook now
# names, so the two runbooks cannot drift on the SHAPE B claim.  A mutant
# that deletes the verb/seat sentence from disk-stage-tree-retire.md MUST go
# RED.

def test_retire_runbook_names_the_kv_retire_verb_the_seat_and_the_repair_log_receipt(
    retire: str,
) -> None:
    """THE RETIRE RUNBOOK NAMES THE VERB, THE SEAT AND THE RECEIPT.

    MUTANT (must be RED): drop the verb/seat block from the retire
    runbook's SHAPE B section — the pin then finds no
    `ens_db_repair_execute` and no `maintenancer`.
    """
    flat = _flat(retire)
    assert "THE VERB: `ens_db_repair_execute`" in flat
    assert "THE SEAT: `maintenancer`" in flat
    assert "daemon/tools/ens_db_tools.py:939" in flat
    assert "ENSEMBLE_REPAIR_ENABLED" in flat
    assert "single-use confirm nonce" in flat
    assert "repair_log" in flat
    # the shared_meta_kv limitation is stated
    assert "shared_meta_kv` CANNOT do this job" in flat
    # the unverified-null semantics are stated
    assert "kv_retire_overdue: null" in flat
    assert "UNVERIFIED" in flat
    assert "NEVER \"clean\"" in flat


def test_retire_runbook_states_the_post_close_kv_verification_leg(
    retire: str,
) -> None:
    """THE RETIRE RUNBOOK CARRIES THE POST-CLOSE VERIFICATION LEG."""
    flat = _flat(retire)
    assert "wt-stage-kv-overdue: path=<path> key=<meta_key> state=active " \
        "reason=kv-retire-overdue" in flat
    assert "kv_retire_overdue" in flat


# ── THE FIX-ROUND-2 DOC ALIGNMENT (2026-12-28) — THE THREE S2 REASONS, THE
#    STATEMENT-KIND CONTRACT AND THE RECEIPT RECONCILIATION ARE WRITTEN ────
#
# The executor now EMITS what these sections document; a mutant that strikes
# the reconciled sentence MUST go RED.

def test_runbook_states_the_three_s2_claim_row_reasons_and_the_not_owned_close(
    lifecycle: str,
) -> None:
    """THE THREE S2 REASONS ARE DISTINCT AND THE EXECUTOR EMITS THEM.

    `no-claim-row` (including the NOT_OWNED verdict — a close asserts WHOSE
    claim row carried it), `claim-row-lacks-release`, `claim-row-stale`.

    MUTANT (must be RED): strike the "THE EXECUTOR EMITS ALL THREE" clause
    or demote the three reasons back to two — the pin then fails.
    """
    flat = _flat(lifecycle)
    assert "The THREE reasons are DISTINCT and are never conflated" in flat
    assert "the EXECUTOR EMITS ALL THREE on the close path" in flat
    assert "guard=S2 reason=no-claim-row" in flat
    assert "guard=S2 reason=claim-row-lacks-release" in flat
    assert "guard=S2 reason=claim-row-stale" in flat
    assert "**THIS INCLUDES THE NOT_OWNED VERDICT**" in flat
    assert "`NOT_OWNED` never carries a close." in flat
    assert "**THE ROW IS NEVER SILENTLY REFRESHED.**" in flat


def test_runbook_states_the_statement_kind_contract(lifecycle: str) -> None:
    """ONE EXECUTABLE STATEMENT — THE RESOLUTION SELECT ALONE, LABELED.

    MUTANT (must be RED): restore the old SELECT+UPDATE concatenation
    wording ("PRINTS THE RESOLUTION SELECT FIRST AND MARKS THE ACTION") —
    the pin then fails.
    """
    flat = _flat(lifecycle)
    assert ("THE EXECUTOR PRINTS THE RESOLUTION SELECT ALONE, LABELED "
            "`statement-kind=resolution-select`") in flat
    assert "ONE EXECUTABLE STATEMENT" in flat
    assert "never a SELECT and an UPDATE concatenated into a string no lane can run" \
        in flat
    assert "statement-kind=<retire-update|resolution-select>" in flat
    assert "rides the ACTION as `followup_statement`" in flat


def test_runbook_states_the_receipt_reconciliation(lifecycle: str) -> None:
    """A RECEIPTED ROW IS RECONCILED, NEVER OVERDUE — AND THE FIELD SAYS WHICH.

    MUTANT (must be RED): strike the reconciliation paragraph — the pin
    then fails.
    """
    flat = _flat(lifecycle)
    assert "**THE RECEIPT RECONCILES THE SHARED CENSUS (2026-12-28).**" in flat
    assert "An **executor-receipted action is NOT overdue**" in flat
    assert "overdue means STILL `pending-executor`" in flat
    assert ("wt-stage-kv-reconciled: path=<path> key=<meta_key> "
            "state=active reason=executor-receipted(<receipt>)") in flat
    assert "`kv_retire_verification` field says" in flat
    assert "`executor-receipted` (a `--kv-receipt` covered the still-active rows)" \
        in flat
    # the census is a SHARED export — the corrected mechanism (not "static"):
    # another lane (or a re-armed claim) CAN change it between the two reads
    assert "SHARED export" in flat
    assert "mixed state" in flat
    # the sibling runbook carries the same reconciliation
    retire_flat = _flat(RETIRE_RUNBOOK.read_text(encoding="utf-8"))
    assert "THE RECEIPT RECONCILES THE SHARED CENSUS (2026-12-28)" in retire_flat
    assert "wt-stage-kv-reconciled" in retire_flat
    # NEGATIVE: the false "static census" over-claim must be GONE from both
    assert "SAME STATIC census" not in flat
    assert "THE RECEIPT RECONCILES THE STATIC CENSUS" not in flat
    assert "SAME STATIC census" not in retire_flat
    assert "THE RECEIPT RECONCILES THE STATIC CENSUS" not in retire_flat


def test_runbook_states_the_truthful_s2_o2_receipt_condition(
    lifecycle: str,
) -> None:
    """S2-O2 IS NAMED ONLY ON A DEAD-LANE CLOSE CARRIED BY AN OWNER ROW.

    MUTANT (must be RED): restore the old unconditional wording
    ("`ownership-leg=S2-O2` (the claim row)") — the pin then fails.
    """
    flat = _flat(lifecycle)
    assert ("**ONLY when the ordinary ownership gate cleared the close on an "
            "OWNER-BEARING census row**") in flat
    assert "**ONLY when the creator-gone leg ESTABLISHED it**" in flat


def test_retire_runbook_states_the_not_owned_close_exception_and_the_one_model(
    retire: str,
) -> None:
    """THE RETIRE RUNBOOK CARRIES THE CLOSE-PATH NOT_OWNED EXCEPTION.

    The GENERIC reclaim contract stays permissive on NOT_OWNED for the
    RECLAIM path; the sibling runbook's CLOSE gate refuses it — and the
    three-leg model is stated the same way in both runbooks.

    MUTANT (must be RED): strike the exception block or the one-model
    statement — the pin then fails.
    """
    flat = _flat(retire)
    assert "THE CLOSE PATH IS THE ONE EXCEPTION (2026-12-28)" in flat
    assert "guard=S2 reason=no-claim-row" in flat
    assert "it never carries a stage-tree close" in flat
    assert "named ONLY on a DEAD-lane verdict carried by an owner-bearing row" in flat
    assert "THE THREE OWNERSHIP LEGS, ONE MODEL (2026-12-28" in flat
    assert "an OPERATOR/HUMAN check, NEVER an executor leg" in flat
    assert "is THE executor-read leg" in flat

# ---------------------------------------------------------------------------
# NEW (item 7): the producer-side self-check refuses a payload lacking `role`
# ---------------------------------------------------------------------------


def test_helper_refuses_to_print_a_payload_lacking_role(
    stage_repo: Path, tmp_path: Path
) -> None:
    """A payload without `role` is refused: no payload block, invalid line printed."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    helper_text = HELPER.read_text(encoding="utf-8")
    malformed = helper_text.replace('"role":"release-stage",', "")
    assert malformed != helper_text, "the fixture must actually drop `role`"
    malformed_helper = tmp_path / "create_stage_tree_norole.sh"
    malformed_helper.write_text(malformed, encoding="utf-8")
    malformed_helper.chmod(0o755)

    proc = subprocess.run(
        [
            "sh",
            str(malformed_helper),
            "--version",
            "0.33.1",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(stage_repo),
            "--stage-path",
            str(stage_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert proc.returncode != 0, proc.stdout
    assert not _has_payload(proc.stdout), proc.stdout
    # Left-behind notice: the tree exists, carries NO claim row.
    assert "wt-stage-create-left-behind:" in proc.stderr, proc.stderr
    assert "state=TREE-EXISTS" in proc.stderr, proc.stderr
    assert "claim-row=NONE" in proc.stderr, proc.stderr
    assert str(stage_path) in proc.stderr or "ensemble-src-wt-stage" in proc.stderr
    assert "wt-claim-payload-invalid" in proc.stderr, proc.stderr
    assert "missing=" in proc.stderr, proc.stderr
    assert "role" in proc.stderr, proc.stderr
    assert PAYLOAD_BEGIN not in proc.stdout
    assert PAYLOAD_END not in proc.stdout
    assert "wt-claim-write:" not in proc.stdout
def test_helper_reports_unavailable_interpreter_distinctly(
    stage_repo: Path, tmp_path: Path
) -> None:
    """When python3 is absent, the helper must not blame the payload."""
    stage_path = tmp_path / "ensemble-src-wt-stage-v0.33.1"
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for name in ("sh", "git", "date", "basename", "dirname", "grep"):
        src = shutil.which(name)
        if src:
            (fakebin / name).symlink_to(src)

    proc = subprocess.run(
        [
            "sh",
            str(HELPER),
            "--version",
            "0.33.1",
            "--owner-instance",
            OWNER_INSTANCE,
            "--repo",
            str(stage_repo),
            "--stage-path",
            str(stage_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": str(fakebin), "HOME": str(tmp_path)},
    )

    assert proc.returncode != 0, proc.stdout
    assert not _has_payload(proc.stdout), proc.stdout
    assert "wt-stage-create-left-behind:" in proc.stderr, proc.stderr
    assert "wt-claim-payload-check-unavailable" in proc.stderr, proc.stderr
    assert "no-python3" in proc.stderr, proc.stderr
    # The misleading all-keys blame must NOT appear.
    assert "missing=path,slug" not in proc.stderr, proc.stderr