"""The D5 rollback-target chain — the PYTHON resolver (Wave 3).

The 5-rung resolution R0 > R1 > R2 > R3 > R4 from §2.5 of
``.agents/shared/planning/self-service-promote/architecture-recommendation.md``
(the BINDING table). THREE implementations exist by necessity — lib.sh
(``_rollback_target_resolve``, the ceremony scripts), launcher.sh
(``_js_rollback_target_resolve``, the staged-standalone sweep twin), and
this module (the daemon closer's ``to=`` payload + the parity harness) —
and AC-D5-12's parity pack pins all three resolve IDENTICALLY over
``tests/fixtures/rollback_target_chain_cases.tsv``.

Rung semantics (identical in all three):

* VALID (a G0 candidate — capture / displaced): non-empty string ∧ ≠ txn
  target ∧ ≠ live symlink target ∧ ``releases/<v>`` exists.
* VALID_to (the R1 ``to=`` — F5): non-empty ∧ ≠ target ∧ ``releases/<v>``
  exists. A ``to=`` failing VALID is treated as ABSENT — never a
  candidate, never a halt.
* R0 capture: absent (null / empty — the flip-prep persist writes null
  when there is no symlink) ⇒ fall through; present ∧ VALID ⇒ candidate
  ``captured``; present ∧ INVALID ⇒ HALT ``capture_invalid`` — NEVER fall
  through (F3).
* R1 to=: VALID ∧ a conflicting VALID R0 ⇒ HALT ``rollback_target_ambiguous``;
  VALID ∧ no R0 ⇒ candidate ``requested``; absent/none/failing-VALID ⇒ fall.
* R2 current: null ⇒ fall; == target (or otherwise not a valid candidate)
  ⇒ fall; else candidate ``current``.
* R3 displaced: null ⇒ fall; present ∧ ≠ a VALID R2 ⇒ HALT
  ``rollback_target_ambiguous``; else VALID ⇒ candidate ``displaced``
  (R2 == R3 keeps the R2 candidate, source=current).
* R4 previous (G1): null / == target / otherwise-invalid ⇒ HALT
  ``no_previous_release`` (the callers map it to the EXISTING "journal
  has no previous release" halt, VERBATIM); VALID ⇒ candidate ``previous``.
* Resolution SHORT-CIRCUITS at the highest VALID rung (clarification (i)):
  a VALID R0 (or R1) resolves OVER any stale-field disagreement between
  the lower rungs — those are never evaluated once a higher rung
  resolves.

THE JOURNAL-INDEPENDENT RUNGS (plan §3.5.2 C-2/C-3, slice 2b) — the
FALLBACK path, consulted ONLY when the journal does NOT parse:

* SIDE    — the sidecar (``$INSTALL_DIR/releases/rollback.facts.json``):
  the journal-UNREADABLE-only rung.
* R-ARCH  — the NEWEST journal-history archive's derived facts: after the
  sidecar, NEVER before it.
* R-DISK  — on-disk inference: last rung, never a peer.

⇒ "Journal intent wins whenever the journal is READABLE" — the 5-rung
chain is the intent ladder and is NOT disturbed.  When the journal is
readable AND a sidecar is supplied, the sidecar is a CONSISTENCY CHECK
ONLY (never a source): a run-id mismatch ⇒ the sidecar is STALE (discarded,
with a notice); any fact disagreement ⇒ HALT ``sidecar_conflict``
(ruling C-2).

THE RUNG TABLE AS IMPLEMENTED (journal UNREADABLE — ``journal_readable=0``):

=====  ==========================================================================
rung   condition                                                            source
=====  ==========================================================================
R0     the in-memory capture is present ∧ VALID (survives a torn journal)   captured
R1-R4  IGNORED (treated absent even when passed)                            —
SIDE   the sidecar is present ∧ not aged ∧ describes THIS txn (the live     sidecar
       pointer ∈ {target, captured_previous, displaced_version}) ∧ carries
       the quarantine state ∧ its candidate (captured_previous, else
       displaced_version) is VALID
R-ARCH the sidecar is absent/aged-away ∧ the newest archive's derived facts  archive
       describe THIS txn ∧ their candidate is VALID
R-DISK the sidecar is absent/aged-away ∧ no usable archive ∧ exactly one      disk
       eligible release dir (a readable manifest.json, minus live / target /
       the quarantined set) survives the ordering + tie-break
=====  ==========================================================================

The halt tokens the fallback path adds: ``sidecar_conflict``,
``sidecar_foreign``, ``sidecar_unknown``, ``archive_conflict``,
``archive_foreign`` (plus the existing ``rollback_target_ambiguous`` and
``no_previous_release``).  ``quarantine_unknown`` is a GATE-level token
(the shell lane's ``journal_is_quarantined_or_unknown``) and is never
produced here.

CLI (the parity harness entry): pass the parsed inputs, get the same
machine line the shell resolvers print — ``resolve <ver> <source>`` or
``halt <reason>``; exit 0 on resolve, 1 on halt.  Notices (a discarded
stale sidecar) go to STDERR ONLY — stdout carries the machine line alone.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HALT_CAPTURE_INVALID = "capture_invalid"
HALT_AMBIGUOUS = "rollback_target_ambiguous"
HALT_NO_PREVIOUS = "no_previous_release"
HALT_SIDECAR_CONFLICT = "sidecar_conflict"
HALT_SIDECAR_FOREIGN = "sidecar_foreign"
HALT_SIDECAR_UNKNOWN = "sidecar_unknown"
HALT_ARCHIVE_CONFLICT = "archive_conflict"
HALT_ARCHIVE_FOREIGN = "archive_foreign"
HALT_QUARANTINE_UNKNOWN = "quarantine_unknown"

_SOURCE_CAPTURED = "captured"
_SOURCE_REQUESTED = "requested"
_SOURCE_CURRENT = "current"
_SOURCE_DISPLACED = "displaced"
_SOURCE_PREVIOUS = "previous"
_SOURCE_SIDECAR = "sidecar"
_SOURCE_ARCHIVE = "archive"
_SOURCE_DISK = "disk"

SIDECAR_MAX_AGE_S = 24 * 60 * 60
"""The sidecar's age window (24 h) — plan §3.5.1d (i) AGE BOUND."""


@dataclass(frozen=True)
class Resolution:
    """One chain verdict: a resolve (value + source rung) or a halt."""

    kind: str  # "resolve" | "halt"
    value: str | None = None
    source: str | None = None
    reason: str | None = None

    def render(self) -> str:
        if self.kind == "resolve":
            return f"resolve {self.value} {self.source}"
        return f"halt {self.reason}"


def _clean(value: object) -> str:
    """Normalize a rung input: JSON null / empty / non-string ⇒ '' (ABSENT).

    The literal strings ``"null"`` and ``"none"`` are ALSO folded to ''
    (T6, tidier fold 2026-11-20): the R1 ``to=none`` sentinel the daemon
    closer writes and the JSON-null text form both mean ABSENT at every
    rung — one vocabulary, folded once HERE (the old ``if r1to == "none"``
    special case in :func:`resolve` was unreachable dead code for exactly
    this reason)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        # the R0 predicate's first conjunct: the capture must be a JSON
        # STRING. A non-string is not an absent field — but it cannot be a
        # candidate either; the shell seam (field extraction) cannot
        # distinguish, so parity treats it as absent (documented).
        return ""
    if value in ("", "null", "none"):
        return ""
    return value


def _valid(releases: Path, ver: str, target: str, live: str) -> bool:
    """The G0-candidate VALID rule."""
    if not ver:
        return False
    if ver == target:
        return False
    if ver == live:
        return False
    return (releases / ver).is_dir()


def _valid_to(releases: Path, ver: str, target: str) -> bool:
    """The R1 to= VALID rule (F5 — no live-link conjunct)."""
    if not ver:
        return False
    if ver == target:
        return False
    return (releases / ver).is_dir()


# ── the fallback path's helpers (plan §3.5.2 — journal-INDEPENDENT) ───────


def _facts_text(value: object) -> str:
    """A facts field as comparable text ('' = ABSENT / null)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return ""
    return value.strip()


def _facts_pointer_set(facts: dict[str, Any]) -> set[str]:
    """The versions the facts claim the txn touched (the POINTER RULE)."""
    out: set[str] = set()
    for key in ("target", "captured_previous", "displaced_version"):
        text = _facts_text(facts.get(key))
        if text:
            out.add(text)
    return out


def _facts_candidate(facts: dict[str, Any]) -> str:
    """The candidate the facts name — ``captured_previous``, else
    ``displaced_version`` (the plan's candidate rule)."""
    return _facts_text(facts.get("captured_previous")) or _facts_text(
        facts.get("displaced_version")
    )


def _facts_age_expired(facts: dict[str, Any], *, now: datetime | None) -> bool:
    """The AGE rule — ``started_at`` older than the 24 h window.

    An ABSENT or unparseable ``started_at`` counts as EXPIRED: an
    unidentifiable age must never leave a marker alive forever (the age
    bound exists so that no marker persists as a permanent veto).
    """
    started_at = facts.get("started_at")
    if not isinstance(started_at, str) or not started_at.strip():
        return True
    started = _parse_iso_utc(started_at.strip())
    if started is None:
        return True
    now_dt = now if now is not None else datetime.now(tz=timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    return (now_dt - started).total_seconds() > SIDECAR_MAX_AGE_S


def _parse_iso_utc(ts: str) -> datetime | None:
    """Parse an ISO-8601 UTC stamp (``Z`` suffix, optional fraction)."""
    text = ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _version_desc_key(version: str) -> tuple[tuple[int, int, str], ...]:
    """THE TIE-BREAK (identical in all three lanes — plan §3.5.2 C-3 S3).

    Compare the dot-separated fields of the version string LEFT-TO-RIGHT:

    * a NUMERIC field compares NUMERICALLY (``"10" > "9"`` — so
      ``v0.32.10 > v0.32.9``);
    * a NON-NUMERIC field compares LEXICALLY (``"v0" < "v1"``);
    * at the same position a NUMERIC field OUTRANKS a non-numeric one;
    * when all the shared fields are equal, FEWER fields is SMALLER
      (``v0.32 < v0.32.10``).

    The key is ASCENDING (bigger = newer); the caller sorts DESCENDING.
    """
    key: list[tuple[int, int, str]] = []
    for field in version.split("."):
        if field.isdigit():
            key.append((1, int(field), ""))
        else:
            key.append((0, 0, field))
    return tuple(key)


def _iso_to_epoch(value: object) -> float | None:
    """The manifest's ``staged_at`` → epoch seconds (None when absent)."""
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = _parse_iso_utc(value)
    if parsed is None:
        return None
    return parsed.timestamp()


def _disk_candidates(releases: Path, excluded: set[str]) -> list[tuple[float, str]]:
    """The R-DISK eligible set (plan §3.5.2 C-3 S0/S1).

    Every ``releases/<v>/`` with a READABLE ``manifest.json``, minus the
    live pointer, the flip target and the quarantined set.  The ordering
    key is ``(staged_at epoch, version tie-break, dir name)`` — the epoch
    falls back to the dir's mtime when the manifest carries no readable
    ``staged_at``.

    NEVER filters on ``rollback_safe``: resolution ≠ permissibility (the
    manifest gate is a separate, later gate — and a silent slide to N-2
    would be a different, wrong operation).
    """
    out: list[tuple[float, str]] = []
    try:
        entries = sorted(p for p in releases.iterdir() if p.is_dir())
    except OSError:
        return out
    for entry in entries:
        version = entry.name
        if version in excluded:
            continue
        manifest = entry / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            doc = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            # an UNREADABLE manifest ⇒ the release is not eligible (the
            # rule says "a readable manifest.json")
            continue
        staged = doc.get("staged_at") if isinstance(doc, dict) else None
        epoch = _iso_to_epoch(staged)
        if epoch is None:
            try:
                epoch = entry.stat().st_mtime
            except OSError:
                epoch = 0.0
        out.append((epoch, version))
    return out


def _facts_runid_mismatch(sidecar: dict[str, Any], arch: dict[str, Any] | None) -> bool:
    """The run-id STALENESS rule (GC rule 3) — the sidecar vs the ARCHIVE.

    The sidecar carries the PIPELINE LOCK's run id (the contract's S2
    publish), while the journal's ``in_flight.run_id`` is the TXN's own
    run id — DIFFERENT namespaces (the promote lane never stamps one).
    Comparing the two would mark EVERY sidecar stale in the restart lane
    and silently skip the fact comparison — a safety hole.  The ARCHIVE's
    run_id is the comparable ceremony-scoped identity, and it is the
    reference the contract's "both run_ids present and different ⇒ STALE"
    rule means when the journal cannot be parsed.

    ⇒ a mismatch means the sidecar describes a DIFFERENT txn ⇒ it is
    STALE ⇒ DISCARDED (never a target source, never a halt).
    """
    if not isinstance(sidecar, dict) or not isinstance(arch, dict):
        return False
    s_run = _facts_text(sidecar.get("run_id"))
    a_run = _facts_text(arch.get("run_id"))
    if not s_run or not a_run:
        return False
    return s_run != a_run


def _sidecar_journal_conflict(
    sidecar: dict[str, Any],
    *,
    target: str,
    capture: str,
    displaced: str,
    journal_quarantined: list[str] | None,
) -> str | None:
    """The sidecar-vs-a-parseable-journal consistency check.

    Returns ``None`` (no conflict), ``"stale"`` (the sidecar describes a
    different run ⇒ DISCARD it, with a notice) or ``"conflict"`` (a fact
    disagreement ⇒ the caller HALTS ``sidecar_conflict``).

    THE COMPARISON RULE — "both present and different": a fact the
    sidecar does not STATE (null / absent) is not a disagreement.  The
    publish/write window makes that necessary: the shell lane publishes
    the sidecar BEFORE the journal write that carries the same fact, so
    the sidecar can legitimately lead the journal for a moment (and the
    journal's own ``in_flight`` may carry a field the sidecar does not
    publish yet).  A fact BOTH sides state, with DIFFERENT values, is a
    genuine divergence (ruling C-2) ⇒ HALT.
    """
    for key, journal_value in (
        ("target", target),
        ("captured_previous", capture),
        ("displaced_version", displaced),
    ):
        side_value = _facts_text(sidecar.get(key))
        journal_text = _facts_text(journal_value)
        if side_value and journal_text and side_value != journal_text:
            return "conflict"
    if journal_quarantined is not None:
        side_q = sidecar.get("quarantined")
        if isinstance(side_q, list):
            if sorted(str(v) for v in side_q) != sorted(
                str(v) for v in journal_quarantined
            ):
                return "conflict"
    return None


def resolve(
    releases_dir: Path | str,
    target: str,
    live_link: str | None,
    capture: str | None,
    r1_to: str | None,
    r2_current: str | None,
    r3_displaced: str | None,
    r4_previous: str | None,
    *,
    journal_readable: bool = True,
    sidecar: dict[str, Any] | None = None,
    arch: dict[str, Any] | None = None,
    journal_quarantined: list[str] | None = None,
    now: datetime | None = None,
    notice: Callable[[str], None] | None = None,
) -> Resolution:
    """Resolve the rollback target per the §2.5 chain table.

    ``journal_readable`` — the journal PARSES (the default) ⇒ R0..R4 EXACTLY
    as the pre-slice-2b resolver (byte-identical semantics, the short
    circuit preserved).  When a ``sidecar`` is ALSO supplied it is a
    CONSISTENCY CHECK ONLY (never a source): a run-id mismatch ⇒ stale
    (discarded, with a notice); a fact disagreement ⇒ HALT
    ``sidecar_conflict``.

    ``journal_readable=False`` ⇒ the journal does NOT parse: R1..R4 are
    IGNORED (treated absent even when passed) and the fallback path runs
    — R0 (the in-memory capture survives a torn journal), then SIDE, then
    R-ARCH, then R-DISK.

    ``sidecar`` / ``arch`` — the facts documents (the sidecar's own
    document, the archive's derived facts).  ``journal_quarantined`` —
    the journal's ``quarantined[]`` (the R-DISK exclusion set).

    THE RUN-ID REFERENCE (the shell lane's ruling, mirrored): the
    sidecar's ``run_id`` is compared with the ARCHIVE's — NOT with the
    journal's ``in_flight.run_id`` (a DIFFERENT namespace: the sidecar
    carries the pipeline LOCK's run id, the journal carries the TXN's own
    run id; comparing the two would mark EVERY sidecar stale and skip
    the fact comparison — a safety hole).  A mismatch ⇒ the sidecar is
    STALE ⇒ discarded with a notice (never a halt).
    """
    releases = Path(releases_dir)
    live = _clean(live_link)
    cap = _clean(capture)
    r1to = _clean(r1_to)
    r2 = _clean(r2_current)
    r3 = _clean(r3_displaced)
    r4 = _clean(r4_previous)

    def _notice(message: str) -> None:
        if notice is not None:
            notice(message)

    if journal_readable:
        # ── the sidecar consistency check (C-2) — a CHECK, never a source ──
        if isinstance(sidecar, dict) and _facts_runid_mismatch(sidecar, arch):
            _notice(
                "sidecar discarded (stale): its run_id differs from the "
                "archive's — the sidecar describes a DIFFERENT txn"
            )
            sidecar = None
        if isinstance(sidecar, dict):
            verdict = _sidecar_journal_conflict(
                sidecar,
                target=target,
                capture=cap,
                displaced=r3,
                journal_quarantined=journal_quarantined,
            )
            if verdict == "stale":
                _notice(
                    "sidecar discarded (stale): its run_id names a different "
                    "run than the journal's — the journal is the record"
                )
                sidecar = None
            elif verdict == "conflict":
                return Resolution("halt", reason=HALT_SIDECAR_CONFLICT)
        # ── R0: the filesystem capture ──
        cand = ""
        src = ""
        if cap:
            if _valid(releases, cap, target, live):
                cand, src = cap, _SOURCE_CAPTURED
            else:
                return Resolution("halt", reason=HALT_CAPTURE_INVALID)

        # ── R1: the rollback_requested row's to= ──
        if r1to:
            if _valid_to(releases, r1to, target):
                if cand and r1to != cand:
                    return Resolution("halt", reason=HALT_AMBIGUOUS)
                if not cand:
                    cand, src = r1to, _SOURCE_REQUESTED
            # a to= failing VALID is treated as ABSENT (F5)

        if cand:
            return Resolution("resolve", value=cand, source=src)

        # ── R2: journal.current at resolution time ──
        r2_cand = ""
        if r2:
            if r2 != target and r2 != live and (releases / r2).is_dir():
                r2_cand = r2
                cand, src = r2, _SOURCE_CURRENT

        # ── R3: in_flight.displaced_version (legacy G0 stamp) ──
        if r3:
            if r2_cand and r3 != r2_cand:
                return Resolution("halt", reason=HALT_AMBIGUOUS)
            if not cand and _valid(releases, r3, target, live):
                cand, src = r3, _SOURCE_DISPLACED

        # ── R4: journal.previous (G1 — the last rung) ──
        if not cand:
            if not r4:
                return Resolution("halt", reason=HALT_NO_PREVIOUS)
            if r4 != target and r4 != live and (releases / r4).is_dir():
                cand, src = r4, _SOURCE_PREVIOUS
            else:
                return Resolution("halt", reason=HALT_NO_PREVIOUS)

        return Resolution("resolve", value=cand, source=src)

    # ══ the journal is UNREADABLE — the fallback path (plan §3.5.2) ══════
    #
    # R1..R4 are IGNORED (treated absent even when passed): the journal
    # does not parse, so its INTENT is unknown — it must never supply a
    # target.  R0 (the in-memory capture) survives a torn journal.
    cand = ""
    src = ""
    if cap:
        if _valid(releases, cap, target, live):
            cand, src = cap, _SOURCE_CAPTURED
        else:
            return Resolution("halt", reason=HALT_CAPTURE_INVALID)

    # ── SIDE: the sidecar (journal-UNREADABLE only) ──
    side = sidecar if isinstance(sidecar, dict) else None
    if side is not None and _facts_runid_mismatch(side, arch):
        # STALE (GC rule 3): the sidecar describes a DIFFERENT txn than the
        # archive ⇒ DISCARDED (never a target source, never a halt).
        _notice(
            "sidecar discarded (stale): its run_id differs from the "
            "archive's — the sidecar describes a DIFFERENT txn"
        )
        side = None
    if side is not None:
        if _facts_age_expired(side, now=now):
            # DISCARD (never blocking) — fall through to R-ARCH
            _notice(
                "sidecar discarded (aged): older than the 24h txn window — "
                "it never becomes a target source"
            )
            side = None
        elif live and live not in _facts_pointer_set(side):
            # the facts describe a DIFFERENT txn ⇒ HALT for a human
            return Resolution("halt", reason=HALT_SIDECAR_FOREIGN)
    if side is not None:
        if not isinstance(side.get("quarantined"), list):
            # the quarantine state is UNKNOWN ⇒ fail closed (ruling C-1)
            return Resolution("halt", reason=HALT_SIDECAR_UNKNOWN)
        candidate = _facts_candidate(side)
        if (
            not candidate
            or candidate == target
            or candidate == live
            or not (releases / candidate).is_dir()
        ):
            return Resolution("halt", reason=HALT_NO_PREVIOUS)
        if cand and cand != candidate:
            return Resolution("halt", reason=HALT_SIDECAR_CONFLICT)
        if cand:
            return Resolution("resolve", value=cand, source=src)
        return Resolution("resolve", value=candidate, source=_SOURCE_SIDECAR)

    # ── R-ARCH: the newest archive's derived facts (AFTER the sidecar) ──
    archive_facts = arch if isinstance(arch, dict) else None
    if archive_facts is not None:
        if _facts_age_expired(archive_facts, now=now):
            _notice(
                "archive facts discarded (aged): older than the 24h txn "
                "window — they never become a target source"
            )
            archive_facts = None
        elif live and live not in _facts_pointer_set(archive_facts):
            return Resolution("halt", reason=HALT_ARCHIVE_FOREIGN)
    if archive_facts is not None:
        candidate = _facts_candidate(archive_facts)
        if (
            not candidate
            or candidate == target
            or candidate == live
            or not (releases / candidate).is_dir()
        ):
            return Resolution("halt", reason=HALT_NO_PREVIOUS)
        if cand and cand != candidate:
            return Resolution("halt", reason=HALT_ARCHIVE_CONFLICT)
        if cand:
            return Resolution("resolve", value=cand, source=src)
        return Resolution("resolve", value=candidate, source=_SOURCE_ARCHIVE)

    # ── R-DISK: the on-disk inference (the LAST rung) ──
    excluded: set[str] = set()
    if live:
        excluded.add(live)
    if target:
        excluded.add(target)
    if journal_quarantined:
        excluded.update(str(v).strip() for v in journal_quarantined if str(v).strip())
    candidates = _disk_candidates(releases, excluded)
    if not candidates:
        return Resolution("halt", reason=HALT_NO_PREVIOUS)
    candidates.sort(
        key=lambda item: (item[0], _version_desc_key(item[1]), item[1]),
        reverse=True,
    )
    top_epoch, top_version = candidates[0]
    if len(candidates) > 1:
        next_epoch, next_version = candidates[1]
        if (
            top_epoch == next_epoch
            and _version_desc_key(top_version) == _version_desc_key(next_version)
        ):
            # A tie on (staged_at, version) is UNBREAKABLE — e.g. v1.2 vs
            # v1.02: numerically equal at every field, two DIFFERENT
            # release dirs claiming the same version ⇒ an ambiguity a human
            # must settle (C-3 S6).  The dir name is the final ORDERING
            # key only — it NEVER decides an outcome.
            return Resolution("halt", reason=HALT_AMBIGUOUS)
    if cand and cand != top_version:
        # R0 vs on-disk disagreement ⇒ HALT (two independent sources)
        return Resolution("halt", reason=HALT_AMBIGUOUS)
    return Resolution("resolve", value=top_version, source=_SOURCE_DISK)


def resolve_from_journal(
    install_dir: Path | str,
    journal: dict,
) -> Resolution:
    """Resolve using the journal's own fields (the closer's ``to=`` path).

    The daemon resolves ONLY from the capture (§2.5 daemon payload): when
    the capture is absent or invalid the answer for the ``to=`` payload is
    ``to none to_source none`` — the daemon never invents a destination
    and never rolls back by itself (upgrade_journal_sweep.py's closer).
    The live-link conjunct reads the REAL symlink (a capture equal to
    where the symlink already points — e.g. a manual rollback already
    happened — is INVALID in the closer's frame too); an unreadable
    symlink degrades to the expected post-flip frame (live == target).
    """
    import os

    install = Path(install_dir)
    in_flight = journal.get("in_flight")
    if not isinstance(in_flight, dict):
        return Resolution("halt", reason=HALT_NO_PREVIOUS)
    target = _clean(in_flight.get("target"))
    if not target:
        return Resolution("halt", reason=HALT_NO_PREVIOUS)
    try:
        live = os.readlink(install / "current").rsplit("/", 1)[-1]
    except OSError:
        live = target
    capture = _clean(in_flight.get("captured_previous"))
    if capture and _valid(install / "releases", capture, target, live):
        return Resolution("resolve", value=capture, source=_SOURCE_CAPTURED)
    return Resolution("halt", reason=HALT_NO_PREVIOUS)


# CYCLE-2 MAJOR-1 (2026-11-20): the strict JSON-number grammar — the SAME
# regex the shell twins' absent-fold uses (lib.sh
# ``_rollback_rung_absent`` / launcher.sh ``_js_rollback_rung_absent``),
# so a numeric fragment folds IDENTICALLY at every seam.
_JSON_NUMBER_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def _argv_token_to_json_value(token: str) -> object:
    """Type one argv token the way the REAL seam delivers it (MAJOR-1).

    Production callers pass PARSED JSON: a capture of ``123`` arrives as
    an int (a non-string — ``_clean`` folds it ABSENT), ``null`` as None,
    a boolean as bool. argv is always TEXT, so before this fix the parity
    CLI turned every token into a STRING and a numeric capture reached
    ``resolve()`` PRESENT — the pack could never express the R0
    python-vs-shell divergence the delta review measured. The CLI now
    maps the BARE JSON literals to their JSON types (the seam simulation)
    and leaves every other token a string — including the R1 ``none``
    sentinel, which is a real JSON *string* folded by ``_clean``'s T6
    rule, not by this coercion.
    """
    if token == "null":
        return None
    if token == "true":
        return True
    if token == "false":
        return False
    if _JSON_NUMBER_RE.fullmatch(token):
        try:
            return int(token)
        except ValueError:
            return float(token)
    return token


def _parse_json_arg(value: str, *, what: str) -> Any:
    """Parse a JSON-valued CLI argument.

    ``"-"`` means ABSENT — the seam's absent marker (the parity fixture's
    absent cell).  It is NOT a stdin request: the parity harness drives
    the resolver in a loop whose STDIN is the args file, so a stdin read
    here would consume the harness's own input.  ``"@stdin"`` is the
    explicit stdin marker (the capability the contract's ``<json|->``
    shape was after).
    """
    text = value
    if text == "@stdin":
        text = sys.stdin.read()
    elif text == "-":
        return None
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"rollback_target_chain: the {what} argument is not valid JSON "
            f"({exc})"
        )


def _parse_csv_arg(value: str) -> list[str] | None:
    """Parse a CSV-valued CLI argument (``"-"`` = ABSENT, ``"@stdin"`` = stdin).

    The items are typed with the SAME argv→JSON seam the rung tokens use
    (``_argv_token_to_json_value``); only the STRING items survive (a
    quarantined entry is a version string — a JSON number/boolean/null is
    not a version and is dropped).
    """
    text = value
    if text == "@stdin":
        text = sys.stdin.read()
    elif text == "-":
        return None
    text = text.strip()
    if not text:
        return None
    out: list[str] = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        typed = _argv_token_to_json_value(item)
        if isinstance(typed, str):
            out.append(typed)
    return out


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The D5 rollback-target chain resolver (parity harness)"
    )
    parser.add_argument("--releases-dir", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument(
        "--live-link",
        default="",
        help="the live symlink target NAME at resolution time (e.g. the flipped version)",
    )
    parser.add_argument(
        "--capture", default="", help="in_flight.captured_previous ('' = absent)"
    )
    parser.add_argument("--to", default="", help="the rollback_requested to= ('' = absent)")
    parser.add_argument("--current", default="", help="journal.current ('' = null)")
    parser.add_argument(
        "--displaced", default="", help="in_flight.displaced_version ('' = null)"
    )
    parser.add_argument("--previous", default="", help="journal.previous ('' = null)")
    parser.add_argument(
        "--journal-readable",
        choices=("1", "0"),
        default="1",
        help="1 = the journal parses (the R0..R4 intent ladder); 0 = the "
        "journal is UNREADABLE (the SIDE → R-ARCH → R-DISK fallback path)",
    )
    parser.add_argument(
        "--sidecar",
        default="",
        help="the sidecar's facts as a facts-schema JSON object ('-' = absent, '@stdin' = read stdin)",
    )
    parser.add_argument(
        "--arch",
        default="",
        help="the newest archive's derived facts as a facts-schema JSON object ('-' = absent, '@stdin' = read stdin)",
    )
    parser.add_argument(
        "--journal-quarantined",
        default="",
        help="the journal's quarantined[] as a CSV ('-' = absent, '@stdin' = read stdin)",
    )
    parser.add_argument(
        "--json",
        dest="json_spec",
        default="",
        help='alternative: a JSON object {"live_link":...,"capture":...,"to":...,"current":...,"displaced":...,"previous":...}',
    )
    args = parser.parse_args(argv)

    if args.json_spec:
        spec = json.loads(args.json_spec)
    else:
        spec = {
            "live_link": _argv_token_to_json_value(args.live_link),
            "capture": _argv_token_to_json_value(args.capture),
            "to": _argv_token_to_json_value(args.to),
            "current": _argv_token_to_json_value(args.current),
            "displaced": _argv_token_to_json_value(args.displaced),
            "previous": _argv_token_to_json_value(args.previous),
        }
    journal_readable = str(
        spec.get("journal_readable", args.journal_readable)
    ).strip().lower() not in ("0", "false", "no", "")
    sidecar = spec.get("sidecar", None)
    if sidecar is None and args.sidecar:
        sidecar = _parse_json_arg(args.sidecar, what="--sidecar")
    arch = spec.get("arch", None)
    if arch is None and args.arch:
        arch = _parse_json_arg(args.arch, what="--arch")
    quarantined = spec.get("journal_quarantined", None)
    if quarantined is None and args.journal_quarantined:
        quarantined = _parse_csv_arg(args.journal_quarantined)
    def _notice(message: str) -> None:
        print(f"notice: {message}", file=sys.stderr)

    res = resolve(
        args.releases_dir,
        args.target,
        spec.get("live_link"),
        spec.get("capture"),
        spec.get("to"),
        spec.get("current"),
        spec.get("displaced"),
        spec.get("previous"),
        journal_readable=journal_readable,
        sidecar=sidecar,
        arch=arch,
        journal_quarantined=quarantined,
        notice=_notice,
    )
    print(res.render())
    return 0 if res.kind == "resolve" else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(_main())
