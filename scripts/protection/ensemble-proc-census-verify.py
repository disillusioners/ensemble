#!/usr/bin/python3
# ── REPO SOURCE OF TRUTH — mirror of deployed host artifact ─────────────
# Host path: /usr/local/lib/ensemble/ensemble-proc-census-verify.py
#            root:root 0755 (no group/other write) — installed by devops
#            from scripts/protection/ensemble-proc-census-verify.py, next
#            to the instrument it guards.
# Commission: D2 privileged census helper — Emperor-approved narrow form
# (Discord 2026-12-08).  Edit HERE, then redeploy — see
# scripts/protection/README.md (deployment map) and
# docs/runbooks/ensemble-proc-census-install.md (handover runbook).
# ────────────────────────────────────────────────────────────────────────
"""ensemble-proc-census-verify.py — THE PIN VERIFIER (REV-1).

WHAT IT IS.  ONE job, run by the unit's `ExecStartPre=` BEFORE the census
instrument starts: compute the sha256 of the installed instrument and compare it
with the digest recorded in the root-owned pin file.  Exit 0 means "the bytes on
disk ARE the pinned bytes".  Any other outcome is a NON-ZERO exit and the unit
does not run the instrument at all.

WHY IT IS NOT A HASH CLI (REV-1).  The house's hash dialect is INVERTED: the
upgrade ceremony uses macOS `shasum`, 15 code sites use GNU `sha256sum`, macOS
has no `sha256sum` and a minimal Ubuntu may have no `shasum`.  A pinned artefact
whose verification depends on which hash CLI the host happens to ship is a
verification path that can be SKIPPED — and "drift ⇒ refuse loudly" is the
Emperor's condition.  So the verification path is python3 + hashlib (the
interpreter the instrument itself needs, so it is present wherever the
instrument can run).  External hash CLIs are a FALLBACK / human cross-check
ONLY: `sha256sum --check` and `shasum -a 256 -c` may CONFIRM this verdict, they
may never BE it.

THE INVARIANT (the whole point of this file):  "CANNOT VERIFY THE PIN" IS NOT
"THE PIN MATCHED".  A missing file, an unreadable file, a malformed digest, a
pin that names a different artefact, a python error — every one of those is a
REFUSAL with its own explicit message and a non-zero exit.  There is no code
path in which a failure to verify results in "match".

THE DIGEST COVERS THE WHOLE FILE, INCLUDING THE PLATFORM SEAM.  The
seam-selection logic (select_census_source and the CensusSource implementations)
is part of what is pinned — not a Linux-only fragment.  A verifier that hashed
only "the part that runs on this host" would let the seam drift unobserved.

THIS VERIFIER IS ROOT-OWNED AND IS NOT ITSELF PINNED — deliberately, and
circularity is the reason: a verifier pinned by the pin it enforces could not
enforce itself.  Its trust basis is the same as the other root-owned artefacts
around it (the unit file in /etc, the pin file, /usr/bin/python3 itself): the
owner and mode of /usr/local/lib/ensemble/.  What the PIN protects is the
INSTRUMENT — the artefact that reads the privileged boundary — against drift
(an accidental edit, a bad deploy, a mis-pinned release).  It is not a defence
against an attacker who can already write root-owned paths.

EXIT CODES:
  0   the installed bytes match the pin  (the unit may proceed)
  78  REFUSAL — the pin could not be verified, or the bytes have drifted
      (78 is the house's "refuser" code; any non-zero fails the ExecStartPre
      and therefore the unit)
"""
from __future__ import annotations

import hashlib
import os
import sys

#: the default pair the unit passes explicitly; overridable by argv for the
#: runbook's verification steps (and for a test against a scratch copy).
DEFAULT_PIN = "/usr/local/lib/ensemble/ensemble-proc-census.sha256"
DEFAULT_TARGET = "/usr/local/lib/ensemble/ensemble-proc-census.py"

EXIT_MATCH = 0
EXIT_REFUSED = 78

HEX = "0123456789abcdef"


def refuse(message: str) -> None:
    """THE FAIL-CLOSED PATH.  One message shape for every refusal, so a reader
    (human or log scraper) never has to distinguish 'could not check' from
    'checked and did not match' by style — only by the leading keyword."""
    sys.stderr.write(f"ensemble-proc-census-verify: CANNOT VERIFY THE PIN: {message}\n")
    sys.exit(EXIT_REFUSED)


def drift(expected: str, observed: str) -> None:
    """The pin was read and parsed, and the bytes do NOT match it."""
    sys.stderr.write(
        "ensemble-proc-census-verify: PIN DRIFT: the installed bytes are NOT the "
        f"pinned bytes (expected sha256={expected}, observed sha256={observed}). "
        "The instrument is NOT run. Do NOT 'fix' the pin to match what is on disk — "
        "redeploy the reviewed script and the pin TOGETHER from the repo.\n")
    sys.exit(EXIT_REFUSED)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_expected_digest(pin_path: str) -> str:
    """Parse the pin file.  Format: `<64 hex>  <absolute path>` (sha256sum
    layout).  A malformed pin is a REFUSAL, never a wildcard."""
    try:
        with open(pin_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError as exc:
        refuse(f"pin file unreadable: {pin_path}: {type(exc).__name__}:{exc.errno}:{exc.strerror}")
    except UnicodeDecodeError as exc:
        refuse(f"pin file is not text: {pin_path}: {type(exc).__name__}")
    fields = raw.split()
    if not fields:
        refuse(f"pin file is empty: {pin_path}")
    digest = fields[0].strip().lower()
    if len(digest) != 64 or any(c not in HEX for c in digest):
        refuse(f"malformed pin digest in {pin_path}: {digest[:80]!r}")
    if len(fields) > 1:
        named = fields[1].lstrip("*")
        if named != DEFAULT_TARGET:
            # the pin must name THIS artefact — a pin pointing at another path
            # is not a pin for this file
            refuse(f"pin names {named!r}, expected {DEFAULT_TARGET!r}")
    return digest


def main(argv: list[str]) -> int:
    pin_path = argv[0] if len(argv) > 0 else DEFAULT_PIN
    target = argv[1] if len(argv) > 1 else DEFAULT_TARGET
    if not os.path.isfile(pin_path):
        refuse(f"pin file missing: {pin_path}")
    if not os.access(pin_path, os.R_OK):
        refuse(f"pin file not readable: {pin_path}")
    if not os.path.isfile(target):
        refuse(f"instrument missing: {target}")
    if not os.access(target, os.R_OK):
        refuse(f"instrument not readable: {target}")
    expected = read_expected_digest(pin_path)
    try:
        observed = sha256_file(target)
    except OSError as exc:
        refuse(f"instrument digest could not be computed: {target}: "
               f"{type(exc).__name__}:{exc.errno}:{exc.strerror}")
    if expected != observed:
        drift(expected, observed)
    sys.stderr.write(
        f"ensemble-proc-census-verify: pin verified: sha256={observed} "
        f"(whole file, including the platform seam) against {pin_path}\n")
    return EXIT_MATCH


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — an unexpected error is a REFUSAL
        sys.stderr.write(
            "ensemble-proc-census-verify: CANNOT VERIFY THE PIN: unexpected error: "
            f"{type(exc).__name__}: {exc}\n")
        sys.exit(EXIT_REFUSED)
