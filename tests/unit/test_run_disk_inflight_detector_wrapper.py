"""Tests for the F17 envelope wrapper.

The wrapper is the production envelope: it verifies the pinned git object,
verifies the blob sha256, and only THEN runs the detector.  It must FAIL
CLOSED on every guard.

CREDENTIAL/DB HAZARD — THE ENVIRONMENT CONTRACT (2026-12-01 amendment)
----------------------------------------------------------------------
This suite NEVER reads a live-shaped path and NEVER carries real secret
material into a subprocess:

* NO test resolves a sibling live-install ``.env`` (a live-shaped path
  carrying dozens of real credential keys).  Reading it from a unit test is
  the TOPOLOGY-IS-NOT-IDENTITY defect class: a suite that only passes where
  the live install exists is not a unit test (the house's 2026-10-12
  precedent: two live-install deletions came from an unfenced live-shape
  fixture).  An AST guard below
  (``test_no_live_shaped_path_or_prod_name_in_this_module``) makes that
  refusal STRUCTURAL: no string literal in this module may name a live
  install path, a production db, or a real secret key.
* The five fail-closed tests run with NO credentials AT ALL — that is the
  point of a fail-closed test; they inherit nothing.
* The wrapper's happy-path plumbing is proven with a JSON-printing STUB —
  no database, no credentials.
* The DB-touching leg (``test_good_run_against_a_real_db_is_opt_in_and_fenced``)
  is EXPLICITLY OPT-IN (``ENSEMBLE_DETECTOR_E2E_DB_URL`` +
  ``ENSEMBLE_DETECTOR_E2E_DB_NAME``) and goes through the detector's OWN
  fence (refuse-before-connect + ``current_database()`` re-verify), so a
  target that is not explicitly allowed cannot be reached.  It SKIPS by
  default; the plain-clone topology (no sibling install) is a SUPPORTED way
  to run this suite — everything above the opt-in leg is topology-independent.

THE RECEIPT: an autouse fixture prints a one-line environment receipt
(topology / credentials source / DB reached or not) so "green" can never
again be read as "green against prod".

TOPOLOGY REQUIREMENT (stated, not discovered): the wrapper pins a commit, so
the wrapper legs need a FULL-HISTORY clone — a ``--depth 1`` clone has no
pinned commit object and a ``git archive`` export has no ``.git`` at all
(both refuse at guard (a), a venue reason, not a defect).  "green in a plain
clone" means a FULL-HISTORY plain clone.  The UNIT detector suite
(test_disk_inflight_detector.py) has no such requirement.
"""

from __future__ import annotations

import ast
import collections
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
WRAPPER = REPO_ROOT / "scripts" / "maintenance" / "run_disk_inflight_detector.sh"
PINNED_SHA = "652bf1c756a96bd8048fcda5ad6825a292dd44ab"
PINNED_BLOB = "0cbc5762d236fce593df2ff64dfbc5a484ef33b55894237fca00edf8335ad38c"
ENSEMBLE_PINNED_PATH = "scripts/maintenance/disk_inflight_detector.py"

# The ONLY db name the default (non-opt-in) suite may name.  It cannot exist.
FAKE_DB = "ensemble_fake"        # what $2 allow-lists
AMBIENT_DB = "ambient_other_db"  # what the ambient env resolves (MUST differ)
FAKE_HOST = "127.0.0.1"   # loopback, port 1 below: instant ECONNREFUSED, never a live hop

#: R7 — THE WRAPPER'S INVOCATION ENV is ALLOWLIST-BUILT, not
#: copy-and-subtract: a copy-whole-env inherits every future secret NAME by
#: omission (the lane requires NO real secret material in any subprocess
#: env).  Only these keys — plus the ENSEMBLE_* overrides (name-screened
#: below) and the synthetic POSTGRES_* set — may reach the WRAPPER
#: subprocess.
#:
#: NARROWED 2026-12-01 (T4): that claim is about the WRAPPER'S INVOCATION
#: ENV ONLY.  It is NOT a claim about the whole harness: the CENSUS/GIT
#: children (the ``--collect-only`` census, and the ``git show`` /
#: ``git merge-base`` children) are a DIFFERENT set and are scrubbed by
#: their OWN allowlist (``_git_child_env()`` here, ``_census_child_env()``
#: in the unit detector file) — see
#: test_the_git_children_inherit_no_secret_shaped_env.  Do NOT read this
#: comment as "the harness is scrubbed".
SUBPROCESS_ENV_ALLOWLIST = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TZ")
SUBPROCESS_ENV_ALLOWLIST_PREFIXES = ("ENSEMBLE_",)
#: R7 — the named real secret keys this guard asserts NEVER appear in a
#: subprocess env (module-level so the AST literal guard can skip its own
#: needles, exactly as it skips _FORBIDDEN_SUBSTRINGS).
R7_NAMED_SECRET_NAMES = (
    "OPENAI_API_KEY", "SYSTEM_ENCRYPTION_KEY", "ENSEMBLE_AUTH_CLIENT_SECRET",
)
#: secret-NAME pattern sweep (defence in depth on the ENSEMBLE_* prefix):
#: any key matching this never passes the allowlist, synthetic or not.
SECRET_NAME_RE = re.compile(
    r"SECRET|KEY|TOKEN|PASSWORD|CREDENTIAL|DSN|AUTH", re.IGNORECASE)
#: the synthetic DB keys are the ONE credential-shaped exception — they are
#: fake values minted in this module (never read from the environment).
SYNTHETIC_DB_KEYS = (
    "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
    "POSTGRES_USER", "POSTGRES_PASSWORD",
)
#: credential-bearing variables scrubbed ONE BY ONE (bash does not glob env
#: names — ``env -u POSTGRES_*`` is a silent NO-OP, house convention).
CREDENTIAL_ENV_KEYS = (
    "DATABASE_URL", "DATABASE_URL_POSTGRES",
    "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
    "POSTGRES_USER", "POSTGRES_PASSWORD",
    "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGOPTIONS",
    "PGSSLPASSWORD", "PGPASSFILE", "PGSERVICEFILE",
)

OPT_IN_URL_VAR = "ENSEMBLE_DETECTOR_E2E_DB_URL"

#: T4 — the env handed to a GIT child (``git show`` / ``git merge-base``): an
#: explicit ALLOWLIST plus the ``GIT_*`` variables a git child may
#: legitimately need — never a copy of the ambient environment.  An
#: allowlist is preferred over a name-pattern DENYLIST because a denylist has
#: to guess every future secret NAME, while an allowlist cannot leak a name
#: nobody thought of.
GIT_CHILD_ENV_ALLOWLIST = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ")


def _git_child_env() -> dict[str, str]:
    """The env for a ``git`` child — an allowlist, never ambient inheritance."""
    env = {
        k: v for k, v in os.environ.items()
        if k in GIT_CHILD_ENV_ALLOWLIST or k.startswith("GIT_")
    }
    env.setdefault("PATH", "/usr/bin:/bin")
    env.setdefault("HOME", "/tmp")
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"
    return env
OPT_IN_NAME_VAR = "ENSEMBLE_DETECTOR_E2E_DB_NAME"


# ─────────────────────────────────────────────────────────────────────────────
# Environment receipt (amendment (e))
# ─────────────────────────────────────────────────────────────────────────────

def _environment_receipt() -> dict[str, str]:
    """Name the environment this suite runs in — target / credentials / DB.

    So "green" can never again be read as "green against prod": the receipt
    is printed by the autouse fixture below and asserted by the opt-in DB
    leg BEFORE it runs.
    """
    if os.environ.get(OPT_IN_URL_VAR):
        creds = f"OPT-IN ({OPT_IN_URL_VAR})"
        db = f"reached, fenced to {os.environ.get(OPT_IN_NAME_VAR, '<unset>')!r}"
    else:
        creds = "synthetic-only (no live credential material)"
        db = "NOT reached (no DB leg ran)"
    return {
        "topology": f"in-tree worktree at {REPO_ROOT} (no sibling-install read)",
        "credentials": creds,
        "db": db,
    }


@pytest.fixture(autouse=True)
def _print_environment_receipt():
    receipt = _environment_receipt()
    print(
        "[ENV RECEIPT] topology={topology} | credentials={credentials} | db={db}".format(
            **receipt
        )
    )
    yield


# ─────────────────────────────────────────────────────────────────────────────
# Credential environments (amendment (a)+(b))
# ─────────────────────────────────────────────────────────────────────────────

def _scrub_credentials(base: dict[str, str] | None = None) -> dict[str, str]:
    """R7: build the subprocess env from an ALLOWLIST (never copy-whole-env).

    Every key in the returned env is either on the explicit allowlist, an
    ENSEMBLE_* override whose NAME passes the secret-name sweep, or a
    synthetic POSTGRES_* key minted in this module.  A future secret name in
    the ambient env therefore cannot leak into a subprocess by omission.
    (The per-variable CREDENTIAL_ENV_KEYS subtraction remains as a
    belt-and-suspenders filter INSIDE the allowlist pass.)
    """
    src = dict(os.environ if base is None else base)
    for key in CREDENTIAL_ENV_KEYS:
        src.pop(key, None)  # per-variable — never a glob idiom
    env: dict[str, str] = {}
    for key in SUBPROCESS_ENV_ALLOWLIST:
        if key in src:
            env[key] = src[key]
    for prefix in SUBPROCESS_ENV_ALLOWLIST_PREFIXES:
        for k, v in src.items():
            if k.startswith(prefix) and not SECRET_NAME_RE.search(k):
                env[k] = v
    return env


def _no_credentials_env() -> dict[str, str]:
    """(b) the fail-closed legs run with NO credentials at all."""
    return _scrub_credentials()


def _synthetic_env(tmp_path: Path) -> dict[str, str]:
    """(a) a SYNTHETIC credential environment — fake host, fake db, fake
    password, FAKE HOME.  No real secret material reaches the subprocess."""
    env = _scrub_credentials()
    fake_home = tmp_path / "fake_home"
    fake_home.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(fake_home)
    env["GOMODCACHE"] = "/home/nea/go/pkg/mod"  # fake-HOME fence: pin toolchain caches
    env["GOCACHE"] = "/home/nea/.cache/go-build"
    env["POSTGRES_HOST"] = FAKE_HOST
    env["POSTGRES_PORT"] = "1"            # reserved port: connection refused instantly
    env["POSTGRES_DB"] = FAKE_DB
    env["POSTGRES_USER"] = "fake_user"
    env["POSTGRES_PASSWORD"] = "fake_password_not_a_secret"
    return env


def _base_invocation_env(env: dict[str, str]) -> dict[str, str]:
    """Pin the repo root for the wrapper subprocess; pin the interpreter ONLY
    when this tree actually has a venv.  A plain clone (no .venv) must run
    this suite green too — the wrapper then resolves python3 itself (its own
    fallback chain), so hardcoding a venv path that may not exist would make
    the suite topology-DEPENDENT again."""
    env["ENSEMBLE_REPO_ROOT"] = str(REPO_ROOT)
    venv_python = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_python.exists():
        env["ENSEMBLE_PYTHON"] = str(venv_python)
    else:
        env.pop("ENSEMBLE_PYTHON", None)
    return env


def _mutate_wrapper(tmp_path: Path, **replacements: str) -> Path:
    text = WRAPPER.read_text()
    for old, new in replacements.items():
        changed = old in text
        assert changed, f"pattern not found: {old}"
        text = text.replace(old, new, 1)
    out = tmp_path / "wrapper.sh"
    out.write_text(text)
    out.chmod(0o755)
    return out


def _run_wrapper(argv: list[str], env: dict[str, str], timeout: int = 60):
    return subprocess.run(
        [str(WRAPPER)] + argv, capture_output=True, text=True,
        timeout=timeout, env=env, cwd=str(REPO_ROOT),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Happy path — PLUMBING ONLY (stub detector; no DB, no credentials)
# ─────────────────────────────────────────────────────────────────────────────

_STUB_JSON = ('printf \'{"disk_pct": 1.0, "sustained_pct": null, "in_flight": [], '
              '"action_needed": false, "idle_grace_s": 21600}\'')
_DETECTOR_INVOCATION = '"$PYTHON" "$OUT_FILE.script" --allow-db "$DB_NAME" "$@" >"$OUT_FILE"'


def test_good_run_exits_zero_and_emits_json(tmp_path):
    """The happy path: exit 0, valid JSON, shipped grace default.

    The detector invocation is replaced by a JSON-printing STUB so the
    wrapper's PLUMBING (object verify -> blob verify -> run -> JSON validate
    -> exit 0 -> cat) is proven with NO database and NO credentials.  The
    real-DB end-to-end run is the OPT-IN leg below.
    """
    w = _mutate_wrapper(tmp_path, **{_DETECTOR_INVOCATION: f"{_STUB_JSON} >\"$OUT_FILE\""})
    env = _base_invocation_env(_synthetic_env(tmp_path))
    r = subprocess.run(
        [str(w), str(REPO_ROOT), FAKE_DB, "--no-state-write"],
        capture_output=True, text=True, timeout=60, env=env, cwd=str(REPO_ROOT),
    )
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload["idle_grace_s"] == 21600
    assert "in_flight" in payload
    assert r.stderr == "" or "wrapper:" not in r.stderr


# ─────────────────────────────────────────────────────────────────────────────
# Fail-closed guards — NO credentials at all (amendment (b))
# ─────────────────────────────────────────────────────────────────────────────

def test_absent_sha_fails_closed(tmp_path):
    """Guard (a): a non-existent commit SHA must fail closed."""
    w = _mutate_wrapper(tmp_path, **{PINNED_SHA: "0" * 40})
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(w), str(REPO_ROOT), FAKE_DB], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "pinned commit" in r.stderr


def test_absent_path_fails_closed(tmp_path):
    """Guard (a): a missing path must fail closed."""
    w = _mutate_wrapper(tmp_path, **{"PINNED_PATH:=scripts/maintenance/disk_inflight_detector.py": "PINNED_PATH:=scripts/maintenance/does_not_exist.py"})
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(w), str(REPO_ROOT), FAKE_DB], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "pinned path" in r.stderr


def test_wrong_blob_hash_fails_closed(tmp_path):
    """Guard (b): a wrong blob hash must fail closed."""
    bad = "0" * 64
    w = _mutate_wrapper(tmp_path, **{PINNED_BLOB: bad})
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(w), str(REPO_ROOT), FAKE_DB], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "blob sha256 mismatch" in r.stderr


def test_empty_stdout_fails_with_its_own_guard_message(tmp_path):
    """Guard (d): an EMPTY stdout must fail with ITS OWN message.

    MAJOR 3: the wrapper has 10 ``exit 2`` sites; neutering the empty-stdout
    guard used to fall through to the JSON-validity guard and stay GREEN.
    The stderr STRING binds THIS guard to THIS site.
    """
    # mutate the wrapper so the python runs a no-op that prints nothing
    w = _mutate_wrapper(tmp_path, **{"\"$PYTHON\" \"$OUT_FILE.script\" --allow-db": "true --"})
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(w), str(REPO_ROOT), FAKE_DB], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "wrapper: detector produced no output on stdout" in r.stderr
    assert "not valid JSON" not in r.stderr, "the empty-stdout site must not fall through to the JSON guard"


def test_non_json_stdout_fails(tmp_path):
    """Guard (d, distinct site): a NON-JSON stdout must fail with ITS OWN
    message — the counterpart case that keeps the two ``exit 2`` guards
    separately bound (neutering either leaves this one RED)."""
    w = _mutate_wrapper(tmp_path, **{_DETECTOR_INVOCATION: "echo 'not json at all' >\"$OUT_FILE\""})
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(w), str(REPO_ROOT), FAKE_DB], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "wrapper: detector stdout is not valid JSON" in r.stderr
    assert "produced no output" not in r.stderr, "the non-JSON site must not fall through to the empty-stdout guard"


def test_missing_db_name_fails(tmp_path):
    env = _base_invocation_env(_no_credentials_env())
    r = subprocess.run([str(WRAPPER), str(REPO_ROOT)], capture_output=True, text=True,
                       timeout=60, env=env, cwd=str(REPO_ROOT))
    assert r.returncode == 2
    assert "usage:" in r.stderr


def test_fence_refusal_json_is_surfaced_on_stderr(tmp_path):
    """Minor 2 + Fix B: the wrapper→detector ALLOW-LIST seam, bound at the
    wrapper layer.

    The AMBIENT synthetic env resolves a target whose NAME (AMBIENT_DB) is
    NOT the $2 the wrapper allow-lists (FAKE_DB) — so the detector's fence
    must REFUSE BEFORE CONNECTING with the ``not in --allow-db`` message.
    (The previous shape set ambient POSTGRES_DB == $2, so the fence PASSED
    and any error JSON naming that db satisfied the assertions — a neutered
    ``check_fence`` left the leg fully GREEN: the seam was untested.)
    The refusal JSON must then reach stderr (Minor 2: the wrapper used to
    discard OUT_FILE on a non-zero rc, hiding WHY it refused).
    """
    env = _base_invocation_env(_synthetic_env(tmp_path))
    env["POSTGRES_DB"] = AMBIENT_DB  # != $2 -> the fence MUST refuse
    r = subprocess.run([str(WRAPPER), str(REPO_ROOT), FAKE_DB],
                       capture_output=True, text=True, timeout=60, env=env,
                       cwd=str(REPO_ROOT))
    assert r.returncode == 2
    # the SPECIFIC fence message — binds THIS leg to the allow-list seam
    assert "not in --allow-db" in r.stderr, (
        f"expected the fence's 'not in --allow-db' refusal on stderr, got: {r.stderr!r}"
    )
    # the refusal JSON is on stderr, with the resolved target named
    assert '"error"' in r.stderr, f"refusal JSON missing from stderr: {r.stderr!r}"
    assert AMBIENT_DB in r.stderr, "the REFUSED target must be named on stderr"
    assert FAKE_DB in r.stderr, "the ALLOWED name must appear (the allow-list echo)"


def test_pass_shaped_body_with_nonzero_rc_exits_two_and_names_the_rc(tmp_path):
    """A PASS-SHAPED body does not make a non-zero run succeed.

    The exit code is the OTHER half of the caller contract: the detector's
    degraded body is pass-shaped (an empty ``in_flight``), so a caller that
    ignores the rc can read a REFUSAL as a clean empty census.  This leg
    pins the envelope side of that seam — a detector that prints a
    pass-shaped JSON body and exits 2 must make the WRAPPER exit 2 and name
    the rc on stderr.

    The stub replaces the detector invocation with a SUBSHELL that writes the
    body to ``$OUT_FILE`` and exits 2, so the wrapper's own rc guard is the
    thing under test (the stub does not exit the wrapper itself).  It names
    no database and carries no credential material.

    No stdout shape is asserted: the sibling detector lane owns the payload
    contract; this leg is about the rc envelope only.
    """
    stub = (
        "( printf '{\"disk_pct\": 0.0, \"sustained_pct\": null, \"in_flight\": [], "
        "\"action_needed\": false, \"error\": \"stub refusal\", "
        "\"db_target\": null}' >\"$OUT_FILE\"; exit 2 )"
    )
    w = _mutate_wrapper(tmp_path, **{_DETECTOR_INVOCATION: stub})
    env = _base_invocation_env(_synthetic_env(tmp_path))
    r = subprocess.run(
        [str(w), str(REPO_ROOT), FAKE_DB, "--no-state-write"],
        capture_output=True, text=True, timeout=60, env=env, cwd=str(REPO_ROOT),
    )
    assert r.returncode == 2, r.stderr
    assert "wrapper: detector exited non-zero (rc=2)" in r.stderr, (
        f"the envelope must name the detector's non-zero rc on stderr, got: {r.stderr!r}"
    )


def test_trap_cleans_the_staged_script_file(tmp_path):
    """Minor 1: the trap must clean ``"$OUT_FILE.script"`` too — it leaks to
    $TMPDIR on HUP/INT/TERM (and after the staged-sha mismatch exit)."""
    text = WRAPPER.read_text()
    assert "trap 'rm -f \"$OUT_FILE\"' EXIT HUP INT TERM" in text or \
        "trap 'rm -f \"$OUT_FILE\" \"$OUT_FILE.script\"' EXIT HUP INT TERM" in text, \
        "the trap must remove both OUT_FILE and OUT_FILE.script"
    assert 'trap \'rm -f "$OUT_FILE" "$OUT_FILE.script"\' EXIT HUP INT TERM' in text, (
        "the trap must remove BOTH files: OUT_FILE and OUT_FILE.script "
        "(the .script staging copy leaks to $TMPDIR on HUP/INT/TERM otherwise)"
    )


# ─────────────────────────────────────────────────────────────────────────────
# OPT-IN DB leg (amendment (c)) — through the detector's OWN fence
# ─────────────────────────────────────────────────────────────────────────────

def test_good_run_against_a_real_db_is_opt_in_and_fenced(tmp_path):
    """The REAL end-to-end run is EXPLICITLY OPT-IN and env-gated.

    Set BOTH ``ENSEMBLE_DETECTOR_E2E_DB_URL`` (a DSN you are allowed to use)
    and ``ENSEMBLE_DETECTOR_E2E_DB_NAME`` (the db NAME that DSN resolves to).
    The wrapper passes ``--allow-db <NAME>`` and the extra ``--db-url``, so
    the detector's fence refuses before connecting unless the resolved
    target's NAME is exactly <NAME>, and re-verifies ``current_database()``
    after connecting.  A target that is not explicitly allowed cannot be
    reached — not even by accident.

    Skips (with the receipt) when the opt-in vars are unset: the default
    suite run reaches NO database.
    """
    url = os.environ.get(OPT_IN_URL_VAR)
    name = os.environ.get(OPT_IN_NAME_VAR)
    if not url or not name:
        pytest.skip(
            f"opt-in DB leg: set {OPT_IN_URL_VAR} + {OPT_IN_NAME_VAR} to run "
            f"(default run reaches no DB). receipt={_environment_receipt()}"
        )
    receipt = _environment_receipt()
    assert name in receipt["db"], "the opt-in target must be the receipt's named target"
    env = _base_invocation_env(_scrub_credentials())
    r = subprocess.run(
        [str(WRAPPER), str(REPO_ROOT), name, "--no-state-write", "--db-url", url],
        capture_output=True, text=True, timeout=120, env=env, cwd=str(REPO_ROOT),
    )
    assert r.returncode == 0, r.stderr
    payload = json.loads(r.stdout)
    assert payload["idle_grace_s"] == 21600
    assert payload.get("db_target") == name, "the fence must report the allowed name"


# ─────────────────────────────────────────────────────────────────────────────
# Structural guards on THIS module (amendment (a)+(d), AST-level)
# ─────────────────────────────────────────────────────────────────────────────

#: Any string literal containing one of these is a live-shaped path or a
#: production db name — FORBIDDEN in this module (the 2026-10-12 precedent:
#: two live-install deletions came from an unfenced live-shape fixture).
_FORBIDDEN_SUBSTRINGS = (
    "/home/nea",            # a live-shaped absolute path
    "agents-ensemble",      # the sibling LIVE INSTALL's directory name
    "ensemble_prod",        # the production database name
    "ensemble-demo",        # a live-shaped deployment name
    "SYSTEM_ENCRYPTION_KEY",
    "OPENAI_API_KEY",
    "PLANE_MCP_API_KEY",
)


def test_no_live_shaped_path_or_prod_name_in_this_module():
    """AST guard: no string literal in THIS test module may name a live
    install path, a production db, or a real secret KEY.  The suite's
    green-ness is independent of the tree topology (a plain clone with no
    sibling install runs it green), and no real credential material can be
    reintroduced silently."""
    src = Path(__file__).resolve().read_text(encoding="utf-8")
    tree = ast.parse(src)
    body = list(tree.body)
    # the module docstring DOCUMENTS the hazard (naming the forbidden shapes
    # in prose) — it is not code and resolves nothing.  Everything else,
    # including this guard's own needle declaration (skipped separately), is
    # scanned for live-shaped literals.
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    offenders: dict[str, list[str]] = collections.defaultdict(list)
    for node in body:
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", None) in ("_FORBIDDEN_SUBSTRINGS",
                                       "R7_NAMED_SECRET_NAMES")
            for t in node.targets
        ):
            continue  # this guard's own needle lists (R7 + forbidden shapes)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                for needle in _FORBIDDEN_SUBSTRINGS:
                    if needle in sub.value:
                        offenders[needle].append(sub.value[:80])
            elif isinstance(sub, ast.JoinedStr):  # f-string
                for value in sub.values:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        for needle in _FORBIDDEN_SUBSTRINGS:
                            if needle in value.value:
                                offenders[needle].append(value.value[:80])
    assert not offenders, (
        f"live-shaped path or production name found in test literals: {dict(offenders)} "
        "— the suite must stay topology-independent and credential-free"
    )
    # and the scrub list must be non-empty (the per-variable scrub is real)
    assert CREDENTIAL_ENV_KEYS, "the per-variable credential scrub list is empty"
    assert "POSTGRES_PASSWORD" in CREDENTIAL_ENV_KEYS
    assert "DATABASE_URL" in CREDENTIAL_ENV_KEYS

    # R7 legs — the SUBPROCESS ENV ITSELF carries no real secret material:
    # built from an allowlist, so no ambient secret NAME can leak by
    # omission.  RED-FIRST: reverting _scrub_credentials to copy-whole-env
    # (dict(os.environ) + per-variable subtraction) fails the allowlist leg
    # on the ambient env's ordinary non-allowlisted keys.
    scrubbed = _scrub_credentials()
    named = [k for k in R7_NAMED_SECRET_NAMES if k in scrubbed]
    assert not named, f"real secret NAMES reached the subprocess env: {named}"
    pattern_hits = [k for k in scrubbed if SECRET_NAME_RE.search(k)]
    assert not pattern_hits, (
        f"secret-NAME pattern reached the subprocess env: {pattern_hits}"
    )
    unallowlisted = [
        k for k in scrubbed
        if k not in SUBPROCESS_ENV_ALLOWLIST
        and not k.startswith(SUBPROCESS_ENV_ALLOWLIST_PREFIXES)
    ]
    assert not unallowlisted, (
        f"the subprocess env is NOT allowlist-built; inherited keys outside "
        f"the allowlist: {unallowlisted[:8]} — copy-whole-env leaks future "
        "secret names by omission"
    )
    # the synthetic env's ONLY credential-shaped keys are the synthetic
    # POSTGRES_* set (fake values minted here, never read from the ambient
    # env); it inherits no other secret name either.
    import tempfile
    with tempfile.TemporaryDirectory() as _td:
        synthetic = _synthetic_env(Path(_td))
    synthetic_secrets = [
        k for k in synthetic
        if SECRET_NAME_RE.search(k) and k not in SYNTHETIC_DB_KEYS
    ]
    assert not synthetic_secrets, (
        f"the synthetic env carries credential-shaped names beyond the "
        f"declared synthetic set: {synthetic_secrets}"
    )
    assert set(SYNTHETIC_DB_KEYS) <= set(synthetic), (
        "the synthetic env lost its synthetic POSTGRES_* set"
    )
    assert synthetic["POSTGRES_PASSWORD"] == "fake_password_not_a_secret", (
        "the synthetic password must be the fake minted here, never real"
    )


def test_pinned_blob_is_the_blob_head_actually_runs():
    """FIX A — the PIN-HONESTY assertion (the durable drift detector).

    The old pin test checks only ancestor-of-HEAD and sha256(blob@pinned) —
    BOTH stay true when the detector moves on and the pin is left behind, so
    the wrapper silently executes a PRE-close-out detector.  This assertion
    ties the pin to what HEAD actually ships: sha256(git show
    HEAD:<detector path>) MUST equal PINNED_BLOB, so the next detector change
    CANNOT pass silently.

    RED-FIRST PROOF (2026-12-01 close-out, this tree): a ONE-BYTE detector
    change made THIS test go RED on the working-tree leg while
    test_pinned_constants_are_real_and_verifiable stayed GREEN — that
    contrast IS the finding (the old checks — ancestor-of-HEAD and
    sha256(blob@pinned) — are BOTH blind to a detector that moved past its
    pin).  R1 proof: re-pointing the WRAPPER's two ``:=`` defaults ALONE
    (to the stale pair) made the third leg RED while every other leg stayed
    GREEN — the runtime reads the wrapper's embedded defaults; the tests
    compared only the TEST FILE's constants.

    WHAT THIS GUARD IS AND IS NOT: it is a CONSISTENCY detector, not an
    approval gate.  The chain it enforces is
    wrapper ``:=`` defaults == test constants == sha256(HEAD's detector
    blob).  A COORDINATED re-pin of all four values (the two wrapper
    defaults AND the two test constants) to the new blob+commit stays GREEN
    — that is the sanctioned update path; this guard never approves or
    denies WHICH blob is pinned, only that the two copies agree and that
    they name the blob HEAD actually ships.

    Also verifies — does not assume — that the THREE docstring sections
    designated as the Phase-2 handoff surface (DEDUPE CORRECTION /
    OVER-COUNT DISCLOSURE / RELAY RULING) are present in the blob the
    wrapper ACTUALLY EXECUTES (blob at the pinned commit).
    """
    import hashlib, subprocess as sp
    detector_path = REPO_ROOT / ENSEMBLE_PINNED_PATH
    # Leg 1 — COMMITTED drift (the original finding's exact shape): the pin
    # said 7b7951c0… while HEAD's committed blob was 0c0048f0…; both old pin
    # checks (ancestor-of-HEAD, sha256(blob@pinned)) stayed true throughout.
    head_blob = sp.run(
        ["git", "show", f"HEAD:{ENSEMBLE_PINNED_PATH}"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), env=_git_child_env(),
    )
    assert head_blob.returncode == 0, head_blob.stderr
    head_sha = hashlib.sha256(head_blob.stdout.encode()).hexdigest()
    assert head_sha == PINNED_BLOB, (
        f"PIN DRIFT (committed): the wrapper executes the blob pinned at "
        f"PINNED_BLOB ({PINNED_BLOB[:12]}…) but HEAD's detector blob is "
        f"{head_sha[:12]}… — the wrapper would run a STALE detector. Re-pin "
        "ENSEMBLE_PINNED_COMMIT_SHA / ENSEMBLE_PINNED_BLOB_SHA256 (wrapper "
        "+ this file's constants) to the commit that carries the new blob."
    )
    # Leg 2 — IN-FLIGHT drift: the WORKING TREE detector must still be the
    # pinned blob, so a one-byte detector edit cannot sneak past this guard
    # before its commit (this is also the red-first leg: a one-byte change
    # turns the test RED on exactly this assertion).
    worktree_sha = hashlib.sha256(detector_path.read_bytes()).hexdigest()
    assert worktree_sha == PINNED_BLOB, (
        f"PIN DRIFT (working tree): the detector on disk hashes "
        f"{worktree_sha[:12]}… but the pin is {PINNED_BLOB[:12]}… — re-pin "
        "the blob (+ commit) together with the detector change, or revert "
        "the edit; the wrapper must never execute un-pinned bytes."
    )
    # Leg 3 (R1) — the WRAPPER'S EMBEDDED DEFAULTS must equal the test
    # constants.  The runtime reads the wrapper's ``:=`` defaults; this
    # file's constants previously formed a SECOND, unbound copy, so
    # re-pointing the wrapper alone left the whole suite GREEN while the
    # wrapper executed a pre-close-out detector.  Full chain:
    # wrapper defaults == test constants == sha256(HEAD's detector blob).
    wrapper_text = WRAPPER.read_text(encoding="utf-8")
    m_commit = re.search(
        r'^: "\$\{ENSEMBLE_PINNED_COMMIT_SHA:=(\w+)\}"$', wrapper_text, re.M)
    m_blob = re.search(
        r'^: "\$\{ENSEMBLE_PINNED_BLOB_SHA256:=(\w+)\}"$', wrapper_text, re.M)
    assert m_commit and m_blob, (
        "could not parse the wrapper's ``:=`` pin defaults — the pin "
        "defaults moved; re-anchor this leg"
    )
    assert m_commit.group(1) == PINNED_SHA, (
        f"PIN DRIFT (wrapper commit default {m_commit.group(1)[:12]}… != "
        f"test constant {PINNED_SHA[:12]}…) — the wrapper would resolve a "
        "DIFFERENT commit than the tests verify; re-pin BOTH copies "
        "together (this is a consistency detector, not an approval gate: a "
        "coordinated four-value re-pin stays green)."
    )
    assert m_blob.group(1) == PINNED_BLOB, (
        f"PIN DRIFT (wrapper blob default {m_blob.group(1)[:12]}… != test "
        f"constant {PINNED_BLOB[:12]}…) — the wrapper would verify a "
        "DIFFERENT blob than the tests verify; re-pin BOTH copies together "
        "(a coordinated four-value re-pin stays green)."
    )
    # Leg 4 (A-5) — THE PINNED COMMIT MUST ACTUALLY CARRY THE PINNED BLOB.
    # Legs 1-3 are ALL satisfiable by a pin that NAMES a commit whose
    # detector blob is NOT the pinned blob: HEAD's blob, the working tree's
    # blob and the wrapper's two ``:=`` defaults would agree with PINNED_BLOB
    # while PINNED_SHA pointed at a commit carrying a DIFFERENT detector —
    # the wrapper's own runtime guard (b) then verifies bytes it does not
    # have and refuses, so the WHOLE envelope is non-functional, with every
    # leg above still GREEN.
    #
    # THE A->B WINDOW, MEASURED: at commit 00fda63df ("A") the wrapper and
    # this file both pinned SHA=b4d001d25 with BLOB=5193e6df — but the blob
    # AT b4d001d25 was 5e58edc3, so the wrapper refused at its blob guard
    # (NON-FUNCTIONAL) while legs 1-3 were all GREEN.  Commit c935c818a
    # ("B") re-pointed the SHA to the commit that CARRIES the blob.  This leg
    # fails at "A" — the window is honestly red, not softened.
    pinned_bytes = sp.run(
        ["git", "show", f"{PINNED_SHA}:{ENSEMBLE_PINNED_PATH}"],
        capture_output=True, cwd=str(REPO_ROOT), env=_git_child_env(),
    )
    assert pinned_bytes.returncode == 0, pinned_bytes.stderr
    pinned_sha = hashlib.sha256(pinned_bytes.stdout).hexdigest()
    assert pinned_sha == PINNED_BLOB, (
        f"PIN DRIFT (pinned commit): the detector blob AT THE PINNED COMMIT "
        f"{PINNED_SHA[:12]}… hashes {pinned_sha[:12]}… but the pin says "
        f"{PINNED_BLOB[:12]}… — the wrapper's own blob guard would refuse "
        f"(it verifies the blob AT the pinned commit), so the envelope is "
        f"NON-FUNCTIONAL while the head/tree/defaults legs stay GREEN. "
        f"Re-pin PINNED_SHA (wrapper + this file) to the commit that CARRIES "
        f"the blob."
    )
    # the executed blob (at the pinned commit) must carry the Phase-2
    # handoff sections — the docstring IS part of the contract surface.
    executed = sp.run(
        ["git", "show", f"{PINNED_SHA}:{ENSEMBLE_PINNED_PATH}"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), env=_git_child_env(),
    )
    assert executed.returncode == 0, executed.stderr
    for section in ("DEDUPE CORRECTION", "OVER-COUNT DISCLOSURE", "RELAY RULING"):
        assert section in executed.stdout, (
            f"the blob the wrapper executes lacks the {section!r} docstring "
            "section (a Phase-2 handoff surface)"
        )


def test_pinned_constants_are_real_and_verifiable():
    """The pinned values must match the committed detector blob (sanity).

    The pinned commit (652bf1c75) IS the blob-carrying commit — at this
    round-6 re-cut it is HEAD itself, so it is trivially an ancestor of
    HEAD, and the blob AT it is exactly the blob the wrapper executes (the
    cleanup-child-precedence build).  The drift guard is
    test_pinned_blob_is_the_blob_head_actually_runs (blob@HEAD == pin).
    """
    import subprocess as sp
    # the pinned commit must be an ancestor of HEAD
    anc = sp.run(["git", "merge-base", "--is-ancestor", PINNED_SHA, "HEAD"],
                 capture_output=True, text=True, cwd=str(REPO_ROOT),
                 env=_git_child_env())
    assert anc.returncode == 0, "the pinned commit is not an ancestor of HEAD"
    blob = sp.run(["git", "show", f"{PINNED_SHA}:scripts/maintenance/disk_inflight_detector.py"],
                  capture_output=True, text=True, cwd=str(REPO_ROOT),
                  env=_git_child_env()).stdout
    import hashlib
    assert hashlib.sha256(blob.encode()).hexdigest() == PINNED_BLOB


def test_round3_repin_resolves_to_the_message_queue_capable_detector():
    """ROUND-3 RE-PIN PROOF — the MOVED pin RESOLVES (hermetic, read-only git).

    A pin is a CLAIM about a blob; this test is the executable form of that
    claim, and it is the only leg that proves the OPERATIONAL path: the blob
    the wrapper will execute carries the message_queue carrier code
    (``MQ_LIVE_STATUSES`` + the ``message_queue`` second-ledger fetch) AND
    the control-plane trailer grammar (``_TRAILING_META_RE`` /
    ``extract_kind_token``) — the C1 carrier fix this re-pin exists for.

    Three legs, all read-only git against THIS checkout (no DB, no daemon,
    no detector subprocess — the detector is never executed here):
      (a) the pinned commit is an ANCESTOR of HEAD (guard (a) can resolve
          the object at all);
      (b) the blob AT the pinned commit hashes to the pinned sha256 (guard
          (b) verifies exactly these bytes — a commit that does NOT carry
          the blob makes the whole envelope NON-FUNCTIONAL);
      (c) that blob carries the message_queue carrier + trailer grammar —
          the operational proof the re-pin exists for.
    """
    import hashlib, subprocess as sp
    # Leg (a) — the pinned commit is an ancestor of HEAD.
    anc = sp.run(["git", "merge-base", "--is-ancestor", PINNED_SHA, "HEAD"],
                 capture_output=True, text=True, cwd=str(REPO_ROOT),
                 env=_git_child_env())
    assert anc.returncode == 0, (
        f"the pinned commit {PINNED_SHA} is not an ancestor of HEAD — the "
        "wrapper's guard (a) could not resolve it in this checkout"
    )
    # Leg (b) — the blob AT the pinned commit IS the pinned blob.
    blob = sp.run(
        ["git", "show", f"{PINNED_SHA}:{ENSEMBLE_PINNED_PATH}"],
        capture_output=True, cwd=str(REPO_ROOT), env=_git_child_env(),
    )
    assert blob.returncode == 0, blob.stderr
    blob_sha = hashlib.sha256(blob.stdout).hexdigest()
    assert blob_sha == PINNED_BLOB, (
        f"PIN DRIFT (round-3 re-pin): the detector blob AT {PINNED_SHA} "
        f"hashes {blob_sha[:12]}… but the wrapper pins {PINNED_BLOB[:12]}… — "
        "the wrapper's own blob guard would refuse (it verifies the blob AT "
        "the pinned commit), so the envelope would be NON-FUNCTIONAL"
    )
    # Leg (c) — the executed blob carries the message_queue carrier code and
    # the trailer grammar (the C1 fix this re-pin exists for).
    executed = blob.stdout.decode("utf-8")
    for needle in ("message_queue", "MQ_LIVE_STATUSES", "_MQ_STATUS_LITERALS_SQL",
                   "CLEANUP_KIND_TOKENS", "_TRAILING_META_RE", "extract_kind_token"):
        assert needle in executed, (
            f"the pinned blob does not carry {needle!r} — the pin names a "
            "detector WITHOUT the message_queue carrier / trailer grammar, "
            "so the operational path would NOT carry the C1 fix"
        )


def test_the_git_children_inherit_no_secret_shaped_env():
    """T4 — the git children inherit NO ambient secret-shaped name.

    Two legs: (a) the allowlist-built env carries no secret-shaped NAME —
    an ALLOWLIST, not a name-pattern denylist, because a denylist has to
    guess every future secret name while an allowlist cannot leak one; and
    (b) EVERY subprocess call in this module passes an explicit ``env=``, so
    a future child cannot silently fall back to ambient inheritance.

    The census child (the ``--collect-only`` child) has its own allowlist in
    the unit detector file — the R7 comment above is narrowed to the
    WRAPPER's invocation env, not to "the whole harness".
    """
    env = _git_child_env()
    named = [k for k in R7_NAMED_SECRET_NAMES if k in env]
    assert not named, f"real secret NAMES reached the git child env: {named}"
    pattern_hits = [k for k in env if SECRET_NAME_RE.search(k)]
    assert not pattern_hits, (
        f"secret-NAME pattern reached the git child env: {pattern_hits}"
    )
    # every child in this module gets an explicit env= (no ambient inheritance)
    src = Path(__file__).resolve().read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in ("subprocess", "sp")
    ]
    assert calls, "the git children must still exist"
    for call in calls:
        assert any(kw.arg == "env" for kw in call.keywords), (
            "every subprocess child in this module must receive an explicit env= "
            "(no ambient inheritance)"
        )
