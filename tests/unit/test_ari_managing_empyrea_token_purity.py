"""ari-managing-empyrea token-purity gate — the lane's env-var token contract.

THE TOKEN: the authoritative env-var name for this lane is the
``_ENABLED``-suffixed form::

    ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED

The BARE form — the same stem WITHOUT the ``_ENABLED`` suffix — is
FORBIDDEN anywhere in the lane's touched files, and the
two forms must never coexist. A stray bare form is the silent-false-green
hazard: the daemon reads a variable that does not exist, ``os.environ.get``
returns ``None``/``False``, the capability stays off forever, and NO error
surfaces anywhere — so a purity gate is the only instrument that can catch
it.

The gate is deliberately NOT vacuous:

  Gate 1 — BARE = 0: the bare form has ZERO hits across the lane's touched
           files (``.env.example``, ``daemon/services/ari_managing_empyrea.py``,
           ``daemon/routers/schemas.py``, ``daemon/routers/settings.py``,
           the lane's backend unit tests). Every hit is reported as
           file:line and REDs the gate.
  Gate 2 — ENABLED present: the ``_ENABLED`` form is PRESENT at the four
           expected sites (.env.example entry, the service module's
           ``ENV_VAR`` constant, the settings route, the schemas response
           model). "Not bare" alone would pass on an EMPTY tree — presence
           is the non-vacuity half of the contract.
  Gate 3 — SHIPPED DEFAULT OFF: the .env.example entry is COMMENTED and no
           ACTIVE (uncommented) assignment of the token exists in it.
  Gate 4 — FE NEVER NAMES THE TOKEN: zero hits of BOTH forms under
           ``frontend/`` (the FE is server-driven; it never reads env).

PRE-MERGE vs MERGED posture: the three backend-owned files exist only once
the backend module merges. The merged-state discriminator is the service
module file itself (``daemon/services/ari_managing_empyrea.py``): absent ⇒
the presence/commented/integrity obligations SKIP with an explicit reason
(a visible skip, never a silent green — they MUST run and pass on the
merged tree); present ⇒ every obligation is ENFORCED and any shortfall
REDs. The bare-zero and FE gates run on EVERY tree.

FENCE DISCIPLINE: read-only over the tree it runs from (grep-shaped scans,
no writes, no env reads of the live shell, no DB). The token literals are
assembled from PARTS in this source so the detector's own file never
carries a contiguous token hit — a naive repo-wide token sweep can never
flag the gate itself, and the self-exclusion in the tests glob is belt-
and-braces on top.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

# Repo root = this file at tests/unit/ → up three.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

# ── the token, built from PARTS on purpose ─────────────────────────────────
# This module's own source never contains the contiguous token literal, so
# the detector cannot flag itself and any repo-wide census stays honest.
TOKEN_STEM = "_".join(("ENSEMBLE", "ARI", "MANAGING", "EMPYREA"))
TOKEN_ENABLED = TOKEN_STEM + "_ENABLED"

# BARE form = the stem NOT immediately followed by _ENABLED (the brief's
# exact definition). A longer suffixed variant (..._ENABLED_X) is neither a
# bare hit nor an exact _ENABLED hit — no such token exists in this lane.
RE_BARE = re.compile(re.escape(TOKEN_STEM) + r"(?!_ENABLED)")
# The authoritative _ENABLED form, exact literal.
RE_ENABLED = re.compile(re.escape(TOKEN_ENABLED))
# ANY occurrence of the stem (bare or suffixed) — used by the FE gate,
# which forbids naming the token in ANY form.
RE_STEM_ANY = re.compile(re.escape(TOKEN_STEM))
# An ACTIVE (uncommented) env assignment/shell-export of the token in
# .env.example — starts with the stem (optionally after `export `).
RE_ACTIVE_ASSIGN = re.compile(r"\s*(?:export\s+)?" + re.escape(TOKEN_STEM))
# The COMMENTED default-off entry shape in .env.example (doc line, not an
# assignment template — the house entry carries no `=`).
RE_COMMENTED_ENTRY = re.compile(r"\s*#\s*" + re.escape(TOKEN_ENABLED))

# ── the lane's touched files ───────────────────────────────────────────────
# Base-tree files: exist on EVERY tree of this repo (their absence is a
# broken tree, always a loud FAIL).
BASE_FILES = (
    Path(".env.example"),
    Path("daemon/routers/settings.py"),
    Path("daemon/routers/schemas.py"),
)
# The backend module's own file — ABSENT until the backend module merges;
# its existence is the merged-state discriminator for every obligation
# keyed on the module.
SERVICE_FILE = Path("daemon/services/ari_managing_empyrea.py")
# Every core file that must exist in the MERGED state.
CORE_FILES = (Path(".env.example"), SERVICE_FILE,
              Path("daemon/routers/settings.py"), Path("daemon/routers/schemas.py"))
# The lane's backend unit tests (glob, self-excluded).
LANE_TESTS_GLOB = "tests/unit/**/*ari_managing*"
FRONTEND_DIR = REPO_ROOT / "frontend"
# Build/cache trees that can never carry a lane token; pruned from the FE walk.
FRONTEND_PRUNE = {"node_modules", "dist", "coverage", ".angular", ".git", ".cache"}


@dataclass(frozen=True)
class TokenHit:
    """One token occurrence: file:line + the trimmed offending line."""

    path: str
    line: int
    text: str

    def where(self) -> str:
        return f"{self.path}:{self.line}: {self.text}"


def backend_module_merged() -> bool:
    """Merged-state discriminator: the backend module's own service file."""
    return (REPO_ROOT / SERVICE_FILE).is_file()


def find_token(text: str, regex: re.Pattern[str]) -> list[TokenHit]:
    """PURE detector: text in → file:line hits out (path filled by caller)."""
    return [
        TokenHit(path="", line=lineno, text=line.strip()[:160])
        for lineno, line in enumerate(text.splitlines(), start=1)
        if regex.search(line)
    ]


def scan_file(rel: Path, regex: re.Pattern[str]) -> list[TokenHit]:
    """Scan one tree file line-by-line; hits carry rel-path:line.

    FAIL-CLOSED on undecodable bytes: a lane file that cannot be read as
    text cannot be token-scanned, and a scan that cannot read must never
    silently count as zero hits.
    """
    path = REPO_ROOT / rel
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{rel} is not valid UTF-8 — a lane file must be decodable text "
            "to be token-scanned; failing closed rather than scanning nothing"
        ) from exc
    hits = find_token(text, regex)
    return [TokenHit(path=str(rel), line=h.line, text=h.text) for h in hits]


def scan_lane_files(regex: re.Pattern[str]) -> tuple[list[TokenHit], list[str], list[str]]:
    """Bare-scan the lane's touched files THAT EXIST on this tree.

    Returns (hits, scanned, absent): ``scanned``/``absent`` are the audit
    trail printed into every verdict so a pass is never silent about WHAT
    it actually measured. BASE_FILES are mandatory (a missing one FAILs at
    the caller); SERVICE_FILE + the lane-tests glob are legitimately absent
    pre-merge and audited.
    """
    hits: list[TokenHit] = []
    scanned: list[str] = []
    absent: list[str] = []
    for rel in (SERVICE_FILE, *BASE_FILES):
        if (REPO_ROOT / rel).is_file():
            hits.extend(scan_file(rel, regex))
            scanned.append(str(rel))
        else:
            absent.append(str(rel))
    for path in sorted(REPO_ROOT.glob(LANE_TESTS_GLOB)):
        if not path.is_file() or path.resolve() == Path(__file__).resolve():
            continue  # never scan the detector's own file (belt-and-braces)
        if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
            continue  # byte-compiled artifacts are not lane files
        rel = path.relative_to(REPO_ROOT)
        hits.extend(scan_file(rel, regex))
        scanned.append(str(rel))
    return hits, scanned, absent


def scan_frontend() -> tuple[list[TokenHit], int]:
    """Scan frontend/ (pruned) for ANY form of the token; returns (hits, files)."""
    hits: list[TokenHit] = []
    files = 0
    if not FRONTEND_DIR.is_dir():
        return hits, files
    for dirpath, dirnames, filenames in os.walk(FRONTEND_DIR):
        dirnames[:] = [d for d in dirnames if d not in FRONTEND_PRUNE]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue  # binaries (images/fonts) cannot name a token
            files += 1
            rel = path.relative_to(REPO_ROOT)
            hits.extend(
                TokenHit(path=str(rel), line=h.line, text=h.text)
                for h in find_token(text, RE_STEM_ANY)
            )
    return hits, files


def _require_merged() -> None:
    """Visible skip, never a silent green, while the backend is unmerged."""
    if not backend_module_merged():
        pytest.skip(
            "backend module NOT merged into this tree "
            f"({SERVICE_FILE} absent): the presence/commented/integrity "
            "obligations have no subject to measure here — on the merged "
            "tree they MUST run and pass. Visible skip, never a silent green."
        )


# ===========================================================================
# Gate 1 — the BARE form: ZERO hits across the lane's touched files
# ===========================================================================
class TestGate1BareFormZero:
    def test_bare_form_zero_hits_across_lane_files(self):
        hits, scanned, absent = scan_lane_files(RE_BARE)
        assert (REPO_ROOT / BASE_FILES[0]).is_file(), ".env.example missing — broken tree"
        for rel in BASE_FILES[1:]:
            assert (REPO_ROOT / rel).is_file(), f"{rel} missing — broken tree"
        assert not hits, (
            "TOKEN PURITY BREACH — the BARE form "
            f"({TOKEN_STEM} not followed by _ENABLED) must have ZERO hits; "
            f"found {len(hits)}:\n  " + "\n  ".join(h.where() for h in hits)
        )
        # The audit trail: what this verdict actually measured.
        assert scanned or absent, "scan set empty — the gate measured nothing"
        assert not (absent and backend_module_merged()), (
            f"merged state but lane files missing from the scan: {absent}"
        )

    def test_bare_form_scanned_census_is_visible(self):
        """The pass must say WHAT it measured (scanned vs absent files)."""
        _, scanned, absent = scan_lane_files(RE_BARE)
        print(f"[token-census] scanned={len(scanned)} {scanned}")
        print(f"[token-census] absent(pre-merge expected)={absent}")
        assert len(scanned) >= 3, (
            f"expected at least the three base files in the scan, got {scanned}"
        )


# ===========================================================================
# Gate 4 — the FE never names the token (either form) — runs on every tree
# ===========================================================================
class TestGate4FrontendNeverNamesTheToken:
    def test_frontend_has_zero_token_hits_both_forms(self):
        hits, files = scan_frontend()
        if files == 0:
            pytest.skip(
                "frontend/ absent or empty on this tree — the FE gate has no "
                "subject to measure (visible skip; runs wherever frontend/ exists)"
            )
        assert not hits, (
            "TOKEN PURITY BREACH — frontend/ must NEVER name the token in "
            f"ANY form (server-driven FE); found {len(hits)}:\n  "
            + "\n  ".join(h.where() for h in hits)
        )
        print(f"[token-census] frontend files scanned={files}, token hits=0")


# ===========================================================================
# Gate 2 — the _ENABLED form PRESENT at the four expected sites (merged-state)
# ===========================================================================
class TestGate2EnabledPresentAtExpectedSites:
    def test_enabled_present_in_env_example(self):
        _require_merged()
        hits = scan_file(BASE_FILES[0], RE_ENABLED)
        assert hits, (
            f"NON-VACUITY RED — .env.example carries no {TOKEN_ENABLED} entry; "
            "the shipped default-off documentation is missing"
        )
        print(f"[token-census] .env.example {TOKEN_ENABLED} at line(s) "
              f"{[h.line for h in hits]}")

    def test_enabled_present_in_service_module_env_var_constant(self):
        _require_merged()
        rel = SERVICE_FILE
        hits = scan_file(rel, RE_ENABLED)
        assert hits, (
            f"NON-VACUITY RED — {rel} carries no {TOKEN_ENABLED} "
            "(the ENV_VAR constant names the authoritative token)"
        )
        print(f"[token-census] {rel} {TOKEN_ENABLED} at line(s) "
              f"{[h.line for h in hits]}")

    def test_enabled_present_in_settings_route(self):
        _require_merged()
        rel = Path("daemon/routers/settings.py")
        hits = scan_file(rel, RE_ENABLED)
        assert hits, (
            f"NON-VACUITY RED — {rel} carries no {TOKEN_ENABLED} "
            "(the route documents the env var it serves)"
        )
        print(f"[token-census] {rel} {TOKEN_ENABLED} at line(s) "
              f"{[h.line for h in hits]}")

    def test_enabled_present_in_schemas_response_model(self):
        _require_merged()
        rel = Path("daemon/routers/schemas.py")
        hits = scan_file(rel, RE_ENABLED)
        assert hits, (
            f"NON-VACUITY RED — {rel} carries no {TOKEN_ENABLED} "
            "(the response model documents the env var behind `enabled`)"
        )
        print(f"[token-census] {rel} {TOKEN_ENABLED} at line(s) "
              f"{[h.line for h in hits]}")


# ===========================================================================
# Gate 3 — the shipped default is OFF: entry commented, no active assignment
# ===========================================================================
class TestGate3EnvExampleShippedDefaultOff:
    def test_entry_is_commented_and_never_active(self):
        _require_merged()
        rel = BASE_FILES[0]
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = text.splitlines()
        entry_lines = [
            (lineno, line) for lineno, line in enumerate(lines, start=1)
            if RE_ENABLED.search(line)
        ]
        assert entry_lines, (
            f"{rel} carries no {TOKEN_ENABLED} entry at all — the commented "
            "default-off entry is missing"
        )
        bad_active = [
            (lineno, line.strip()[:160]) for lineno, line in entry_lines
            if not line.lstrip().startswith("#")
        ]
        assert not bad_active, (
            "SHIPPED DEFAULT BREACH — the .env.example token entry must stay "
            f"COMMENTED (default OFF); ACTIVE (uncommented) at:\n  "
            + "\n  ".join(f"{rel}:{n}: {t}" for n, t in bad_active)
        )
        active_assigns = [
            (lineno, line.strip()[:160]) for lineno, line in enumerate(lines, start=1)
            if RE_ACTIVE_ASSIGN.match(line)
        ]
        assert not active_assigns, (
            "SHIPPED DEFAULT BREACH — .env.example contains an ACTIVE "
            f"(uncommented) assignment of the token:\n  "
            + "\n  ".join(f"{rel}:{n}: {t}" for n, t in active_assigns)
        )
        commented = [
            (lineno, line.strip()[:120]) for lineno, line in entry_lines
            if RE_COMMENTED_ENTRY.match(line)
        ]
        assert commented, (
            f"the {TOKEN_ENABLED} occurrence(s) in {rel} are not in the "
            f"commented-entry shape ('# {TOKEN_ENABLED} …'): "
            f"{[n for n, _ in entry_lines]}"
        )
        print(f"[token-census] .env.example commented entry at line(s) "
              f"{[n for n, _ in commented]}; active assignments=0")


# ===========================================================================
# Merged-state integrity — the discriminator's own obligation
# ===========================================================================
class TestMergedStateIntegrity:
    def test_merged_state_has_every_core_lane_file(self):
        _require_merged()
        missing = [
            str(rel) for rel in CORE_FILES if not (REPO_ROOT / rel).is_file()
        ]
        assert not missing, (
            f"merged state ({SERVICE_FILE} present) but core lane files "
            f"missing: {missing}"
        )


# ===========================================================================
# Negative control — the detectors must be able to go RED
# ===========================================================================
class TestDetectorNegativeControl:
    def test_bare_detector_reds_on_a_synthetic_bare_assignment(self):
        """The exact silent-false-green shape: ENV_VAR = "<bare token>"."""
        synthetic = f'ENV_VAR = "{TOKEN_STEM}"'
        hits = find_token(synthetic, RE_BARE)
        assert len(hits) == 1, "bare detector went GREEN on the breach shape"
        assert hits[0].line == 1

    def test_bare_detector_greens_on_the_enabled_form(self):
        """The lookahead: _ENABLED-suffixed text is NOT a bare hit."""
        synthetic = f'ENV_VAR = "{TOKEN_ENABLED}"'
        assert find_token(synthetic, RE_BARE) == []

    def test_detector_reports_exact_line_numbers(self):
        bare_line = f'os.environ.get("{TOKEN_STEM}")'
        enabled_line = f'# {TOKEN_ENABLED} — commented default-off entry'
        text = "\n".join(
            ["x = 1", "y = 2", bare_line, enabled_line, "z = 3", bare_line]
        )
        hits = find_token(text, RE_BARE)
        assert [h.line for h in hits] == [3, 6], (
            f"detector must report exact line numbers, got {[h.line for h in hits]}"
        )
        enabled_hits = find_token(text, RE_ENABLED)
        assert [h.line for h in enabled_hits] == [4]
