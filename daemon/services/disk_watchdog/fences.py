"""``disk_watchdog.fences`` — the dispatch fences (rules 6 and 3).

EMPEROR RULING K4(a) — BINDING: THE DAEMON EVALUATOR IS THE ONLY AUTHORISER of a reclaim dispatch. The CLI detector is suppress-only: it may refuse a run, it may never authorise one.

Rule 6 — ONE lane per 24 h per population (KIND-AGNOSTIC)
========================================================
AT MOST ONE reclaim lane per 24 h per population, anchored AT
DISPATCH time, structural + DB-backed via ``disk_watchdog_lane_anchor``.
The anchor row is written bound to the dispatch moment; a FAILED
dispatch never leaves a live anchor (``void_anchor`` deletes the row
this process just minted). A second lane on the SAME population
inside the window is barred outright; a DIFFERENT population is
admissible.

TWO SOURCES, ONE EFFECTIVE ANCHOR (disk-cleanup-v2 §6): the rule-6
read consults the anchor ROW (this service's own lanes) AND the
dispatch LEDGER (``storage.latest_reclaim_lane_anchor``: the newest
TERMINAL ``job_queue_items`` row whose commission's final line carries
``kind=<requested kind>``) so a ``kind=disk-cleanup`` lane dispatched by
ANY OTHER dispatcher (front door, another instance, a system wake)
still opens the 24 h window instead of sidestepping it. The effective
anchor is the NEWEST of the two by dispatch time; the view names its
source (``anchor_source`` = "anchor-row" | "dispatch-ledger"). A read
failure of EITHER source is BARRED (fail-closed) — never "no lane".

The 24 h window is KIND-AGNOSTIC for the anchor ROW (fix-round 1
ruling): rule 6 counts ONE lane per population per window regardless of
the row's kind. The LEDGER side is KIND-FILTERED to the requested kind
(deliberate asymmetry, design §6): R3 names ``kind=disk-cleanup`` and
broadening the ledger rule to every reclaim family would change the
existing kind-agnostic-window semantics for foreign families. Only
rule 3's census is KIND-FILTERED by explicit design, a live
``worktree-reclaim`` lane does not suppress a ``disk-cleanup`` CENSUS
check.

``population`` = the lane's TARGET population — the fenced unit. For
this service the fenced unit is the FILESYSTEM, so the default is
``host:{mount}`` (e.g. ``host:/``). One mount = one population: a
lane dispatched for ``host:/`` does not bar a lane for ``host:/data``.
A future lane family that fences a narrower unit (a class, a subtree)
carries its own population string; the anchor row is the single
dedupe key.

Rule 3 — the cross-project in-flight census, by TYPED token
===========================================================
The census reads the dispatch ledger IN-PROCESS through the daemon's
own repositories + pool (``manager.engine`` — NO shell DSN, NO
``--allow-db``, NO subprocess census, K4(a) term 1). It reads every
LIVE/ACTIVE ``job_queue_items`` row ACROSS ALL PROJECTS and parses
each row's OWN commission FINAL NON-EMPTY LINE with the frozen
grammar ``^kind=[a-z][a-z-]*$`` FULL MATCH — NO lstrip, trailing
whitespace tolerated (mirror of
``scripts/maintenance/disk_inflight_detector.py::extract_kind_token``).

TWO LEDGERS, ONE DISPATCH (anomaly 6c7690f6, 2026-12-15): a dispatch
lives in BOTH tables — the parent-facing ``job_queue_items`` row AND
the child-facing ``message_queue`` row. The census reads BOTH:

* ``message_queue`` carries the CHILD dispatch
  (``source = "internal_agent:<parent_instance_id>"``); its text is the
  SAME commission the transport delivered — including the
  ``<meta>{"load_skill": ...}</meta>`` control trailer
  ``send_message(load_skill=...)`` appends AFTER the typed token line.
  The trailer is stripped before the final-line test (the census parses
  the text the recipient saw), so a load_skill dispatch is no longer
  invisible.
* a child dispatch's typed kind is ATTRIBUTED to the live job row whose
  ``instance_id`` the child's ``source`` names (the dispatching parent)
  — the lane is the job row, and a lane whose OWN text carries no bare
  token but whose child dispatch does is still a lane of that kind.
* a ``message_queue`` row that MIRRORS a job row's own dispatch (same
  instance + identical text) is the SAME dispatch recorded twice and is
  DE-DUPLICATED (never counted twice).

Rule 3 — the LANE KIND, in PRECEDENCE order
===========================================
The kind that NAMES a lane is resolved in exactly this order:

1. the LANE's OWN token — the typed ``kind=`` line on the lane carrier's
   own commission (its final non-empty line);
2. a LIVE kinded CHILD's token — the FIRST kinded child dispatch of the
   lane (the load_skill dispatch shape: the child's text ends
   ``kind=<token>`` + the ``<meta>`` trailer);
3. the CARRIED-FORWARD kind (``kind_hint`` on the lane's carrier) — the
   LOWEST precedence, consulted ONLY when rules 1 and 2 both came up
   empty. It is ACCEPTED ONLY as a bare kind token per the SAME frozen
   grammar (the captured group of ``^kind=[a-z][a-z-]*$`` — no lstrip, no
   whitespace, no prefix): a census key IS the suppression key, so a key
   the frozen grammar could not have produced is refused and the lane
   stays UNNAMED (the pre-fix behaviour).

The carried-forward kind exists because a kinded child can be CONSUMED
(terminal) BEFORE the census runs: the lane's own row then carries no
token of its own AND no LIVE child supplies one, so the census would
count the lane as NOTHING while a live lane was running. The storage
read resolves the lane's kind from its CONSUMED children and carries it
forward on the LANE's carrier (``kind_hint``). A CONSUMED child is a
NAME source only — it is NEVER a countable carrier.

The carried-forward kind NAMES the lane and nothing more: it never
introduces a new lane, never creates an extra count (the lane is
counted once by the job counting loop), and never touches
``inherited_from`` (a consumed child is not a carrier, so there is no
carrier id to point at).

A census that cannot be read AT ALL is **UNKNOWN — never "none"**:
UNKNOWN ⇒ REFUSE to dispatch and SAY SO (alert). Silence is not
evidence of absence.

The census is KIND-FILTERED: a live ``worktree-reclaim`` lane does
NOT suppress a ``disk-cleanup`` dispatch and vice versa — only a live
lane of the SAME kind suppresses.

Rule 5 — exhausted class with a lane running ⇒ REPORT
=====================================================
When the trigger fires but rule 6 bars a new lane (a lane already
dispatched for this population inside 24 h), the fence does NOT go
silent: the caller alerts (rule 5 — report, never silence).

The dispatch MODES (disk-cleanup-v2 §2/§5)
==========================================
``pre_dispatch(kind, mode=...)`` is the single switch:

* ``auto``          — the cap-level evaluator tick path: ALL gates
                      (post-void backoff, spacing, rule 6, rule 3).
* ``timer``         — the hourly row's request: ALL gates (the 24 h rule
                      is unchanged for the timer).
* ``auto-critical`` — the metric event at >= 95%: rule 6 BYPASSED;
                      backoff + spacing + rule 3 APPLY.
* ``manual``        — the operator/front-door run-now: rule 6, backoff
                      and spacing BYPASSED; rule 3 APPLIES (the one-lane
                      census binds in EVERY mode).

An unknown mode is refused fail-closed. The gate order is
backoff -> spacing -> consecutive-void cap -> rule 6 -> rule 3; every
reason is collected so the alert says everything at once. (The M2
consecutive-void cap is an AUTOMATIC-mode gate: it rides with the
backoff and the spacing and is skipped for ``manual`` — the operator's
escape is the path that can run the productive lane that lifts it.)
"""

from __future__ import annotations

import logging
import os
import re
import socket
import sys
import time
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any, Callable

from . import storage
from .config import WatchdogConfig

logger = logging.getLogger(__name__)

#: The rule-6 window (seconds) — ONE lane per population per window.
LANE_WINDOW_S = 24 * 3600

#: K2: the POST-VOID retry backoff. The anchor row was the ONLY retry
#: backoff; voiding it on failure (so the spurious 24 h bar clears) would
#: otherwise re-dispatch every tick (~60 s) with a CRITICAL each cycle.
#: 15 min: a failing lane usually needs an operator fix (agent/queue/team
#: wiring), the tick is ~60 s, and the sampler poll bounds the natural
#: retry granularity — 15 min caps the alert noise at ~4/hour per
#: population while auto-retrying soon after a fix. Restart-durable (the
#: ``disk_watchdog_backoff`` row is a table).
POST_VOID_BACKOFF_S = 15 * 60

#: L3: a reclaim lane wedged ``queued``/``active`` beyond this bound may
#: never terminalize on its own (a pre-existing silence). A reclaim lane
#: completes in minutes; 6 h is unambiguous wedging, not slowness.
LANE_STALL_S = 6 * 3600

#: The typed kind token grammar — FULL MATCH on the FINAL NON-EMPTY
#: line, NO lstrip. Byte-for-byte the CLI detector's anchor grammar
#: (scripts/maintenance/disk_inflight_detector.py::extract_kind_token —
#: the detector runs ALONE from a pinned blob and stays import-free, so
#: the grammar is replicated there and the parity is pinned by
#: test_cli_mirror_grammar_agrees); the anchor lives ONCE per module,
#: here, for the in-process side.
_KIND_TOKEN_RE = re.compile(r"kind=([a-z][a-z-]*)")

#: The CONTROL-PLANE trailer a dispatch may carry AFTER its typed token
#: line: ``send_message(load_skill=...)`` appends
#: ``\n<meta>{"load_skill": ...}</meta>`` to the message it dispatches
#: (daemon/tools/instance.py), so a load_skill dispatch can NEVER end on
#: its token line. Only a WHOLE ``<meta>…</meta>`` trailer at the TAIL is
#: stripped — prose inside the body is never touched, and the token must
#: still be the final non-empty line of WHAT REMAINS, standing ALONE
#: there (anchored; a mid-line or backticked token does NOT match).
_TRAILING_META_RE = re.compile(r"(?s)(?:\s*<meta>.*?</meta>)+\s*$")

#: Host-facts source (shared with the sh fence) — single source of truth.
def _host_facts_path() -> Path:
    env = os.environ.get("DISK_SWEEP_FENCE_HOST_FACTS")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "scripts" / "maintenance" / "disk_sweep_host_facts"
    # repo-root relative
    here = Path(__file__).resolve()
    # daemon/services/disk_watchdog/fences.py -> repo root
    repo_root = here.parents[3]
    return repo_root / "scripts" / "maintenance" / "disk_sweep_host_facts"


def _resolve_host_key() -> str:
    env = os.environ.get("DISK_SWEEP_FENCE_HOST")
    if env:
        return env
    # Pure-Python resolution (no subprocess): os.uname().nodename / socket,
    # reduced to the short form (strip the domain) to match `hostname -s`.
    try:
        node = os.uname().nodename
        if node:
            return node.split(".")[0]
    except Exception:  # noqa: BLE001
        # uname unavailable on some platforms → fall back to socket.gethostname(); an unresolved key still fails closed downstream
        pass
    try:
        node = socket.gethostname()
        if node:
            return node.split(".")[0]
    except Exception:  # noqa: BLE001
        return ""
    return ""


#: The control characters a host-facts record may NEVER carry. TAB is the
#: only allowed control character (it is a separator); the single trailing
#: CR of a CRLF line is stripped BEFORE this check, so a SECOND CR is
#: rejected here. DEL, NEL, U+2028 and U+2029 are rejected as well - they
#: are not C0 controls, but they are never part of a path.
_FACTS_CTRL_RE = re.compile("[\x00-\x08\x0b-\x1f\x7f\u0085\u2028\u2029]")

#: The glob metacharacters a host-facts record may NEVER carry: a wildcard
#: in a host key or a protected path would NARROW the protected set (the
#: shell parser disables pathname expansion, so the two parsers would
#: otherwise disagree about the very same file).
_FACTS_GLOB_CHARS: tuple[str, ...] = ("*", "?", "[")

#: The ASCII tokeniser: a host-facts record is split on SPACE/TAB ONLY.
#: ``str.split()`` (the default) ALSO splits on the UNICODE whitespace
#: (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000), while the shell fence
#: tokenises on IFS (SP/TAB) - so the daemon side used to NARROW a record
#: the shell side read literally (one-directional: the protected set the
#: daemon resolved was NOT the one the fence enforced). Both parsers now
#: use the SAME ASCII rule, so a Unicode whitespace byte is PART of the
#: token it appears in, never a separator.
_FACTS_TOKEN_RE = re.compile(r"[ \t]+")


def _facts_lines(text: str) -> list[str]:
    """Split a host-facts file into records.

    The file is split on ``"\\n"`` ONLY - ``str.splitlines()`` also splits
    on \\x0b, \\x0c, \\u2028 ... and a record must never be split by a
    control byte. AT MOST ONE trailing CR is stripped (CRLF) - NEVER
    ``rstrip`` and NEVER ``splitlines``: a record that ends in a literal
    "r" must KEEP it (the shell parser used to strip it, which silently
    truncated every such record).
    """
    out = []
    for raw in text.split("\n"):
        if raw.endswith("\r"):
            raw = raw[:-1]
        out.append(raw)
    return out


def _parse_host_facts(host_key: str) -> tuple[tuple[str, ...], str]:
    """Return (protected_tuple, status) where status in {ok, unresolved, empty, malformed}.

    The RECORD RULES are identical to the shell fence's
    (``scripts/maintenance/disk_sweep_fence.sh``) - the two parsers read the
    SAME file and MUST agree, record for record:

    * the file is split on ``"\\n"`` ONLY; AT MOST ONE trailing CR is
      stripped (CRLF). A bare-CR line (a CR and nothing else) is BLANK;
    * a record is tokenised on ASCII SPACE/TAB ONLY. A UNICODE whitespace
      byte (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000) is PART of the
      token it appears in, NEVER a separator - the shell fence scopes IFS
      to SP/TAB for the same reason, so the two parsers can never disagree
      about where a record's tokens end;
    * a NUL byte anywhere in the file makes it MALFORMED (the shell `read`
      drops a NUL silently, so the shell side checks the file as a whole);
    * the source must be a REGULAR READABLE FILE - a directory (or a
      missing file) is MALFORMED, never an empty protected set;
    * a control character (any C0 control except TAB, plus DEL, NEL,
      U+2028 and U+2029) or a glob metacharacter (``*``, ``?``, ``[``)
      anywhere in a record makes the file MALFORMED - a record that
      cannot be evaluated literally must never narrow the protected set;
    * host keys are SPACE separated - ONE KEY PER TOKEN. A comma is NOT a
      separator: ``nea,mac`` is ONE (unknown) key => malformed;
    * the host keys are validated against the WHOLE file, so a host key
      declared AFTER the record that references it (a FORWARD reference)
      is accepted: the key IS declared in the file.
    """
    path = _host_facts_path()
    if not path.is_file():
        return (), "malformed"
    try:
        # newline="" - NO universal-newline translation. The default text
        # mode rewrites "\r\n" AND a lone "\r" into "\n", which would hide
        # the very bytes this parser has to see (a bare CR, a second CR).
        with path.open("r", newline="") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError):
        # a facts file that cannot be read or decoded is malformed - never
        # a silently empty protected set.
        return (), "malformed"
    host_records = []
    protected_records = []
    root_records = []
    malformed = False
    for raw in _facts_lines(text):
        # CONTROL CHARACTERS: rejected BEFORE the trim, so a trailing
        # control byte can never be silently trimmed away.
        if _FACTS_CTRL_RE.search(raw):
            malformed = True
            continue
        # trim SP/TAB only - every other whitespace byte is a control
        # character and was already rejected.
        line = raw.strip(" \t")
        if not line:
            continue
        if line.startswith("#"):
            continue
        # reject inline comments (fail-closed)
        if "#" in line:
            malformed = True
            continue
        # reject glob metacharacters (fail-closed)
        if any(ch in line for ch in _FACTS_GLOB_CHARS):
            malformed = True
            continue
        parts = [t for t in _FACTS_TOKEN_RE.split(line) if t]
        if parts[0] == "host":
            if len(parts) < 2:
                malformed = True
                continue
            host_records.append(parts[1:])
        elif parts[0] in ("protected", "root"):
            # keys = leading tokens up to first /-prefixed token; path = remainder
            kw = parts[0]
            toks = parts[1:]
            keys = []
            path_tokens = []
            in_path = False
            for t in toks:
                if not in_path and t.startswith("/"):
                    in_path = True
                if in_path:
                    path_tokens.append(t)
                else:
                    keys.append(t)
            if not keys or not path_tokens:
                malformed = True
                continue
            path_val = " ".join(path_tokens)
            if kw == "protected":
                protected_records.append((keys, path_val))
            else:
                # the root records are not part of the daemon-side protected
                # set, but their host keys are validated all the same (the
                # shell parser validates both kinds).
                root_records.append((keys, path_val))
        else:
            malformed = True
    if malformed:
        return (), "malformed"
    # Validate that every host key referenced in protected/root records is
    # declared - against the WHOLE file, so a FORWARD reference (a key
    # declared later in the file) is accepted.
    for records in (protected_records, root_records):
        for keys, _pth in records:
            for k in keys:
                if not any(k == hr[0] or k in hr[1:] for hr in host_records):
                    return (), "malformed"
    # resolve canonical host
    canonical = None
    for hr in host_records:
        primary = hr[0]
        aliases = hr[1:]
        if host_key == primary or host_key in aliases:
            canonical = primary
            break
    if canonical is None:
        return (), "unresolved"
    # collect protected paths
    protected = []
    for hosts, pth in protected_records:
        applies = False
        for h in hosts:
            prim = h
            for hr in host_records:
                if h == hr[0] or h in hr[1:]:
                    prim = hr[0]
                    break
            if prim == canonical:
                applies = True
                break
        if applies:
            protected.append(pth)
    if not protected:
        return (), "empty"
    return tuple(protected), "ok"


def resolve_host_facts(host_key: str | None = None) -> tuple[bool, str]:
    """Re-resolve host facts at call time (fresh). Returns (unresolved_bool, status)."""
    hk = host_key if host_key is not None else _resolve_host_key()
    _, status = _parse_host_facts(hk)
    return (status != "ok"), status


_HOST_KEY = _resolve_host_key()
_HOST_PROTECTED, HOST_FACTS_STATUS = _parse_host_facts(_HOST_KEY)
HOST_FACTS_UNRESOLVED = HOST_FACTS_STATUS != "ok"

# Import-time snapshot (stale until restart); destructive gate re-resolves via resolve_host_facts() (M4).
#: The never-reclaimable set + fence text — CARRIED VERBATIM in every commission (the class-admissibility contract the agent must honor).
if HOST_FACTS_UNRESOLVED:
    NEVER_RECLAIMABLE: tuple[str, ...] = ()
else:
    NEVER_RECLAIMABLE: tuple[str, ...] = _HOST_PROTECTED

RECENCY_FLOOR_H = 48
CLASS_RULINGS_DATE = "2026-12-05"

if HOST_FACTS_UNRESOLVED:
    _never_line = "PROTECTED SET UNRESOLVED - reclamation forbidden"
else:
    _never_line = "; ".join(NEVER_RECLAIMABLE)

FENCE_TEXT = (
    "CLASS ADMISSIBILITY (binding fence — carry verbatim):\n"
    "- NEVER reclaimable (never delete, never compress, never move): "
    + _never_line
    + ".\n"
    f"- Recency floor: files newer than {RECENCY_FLOOR_H}h are OUT of "
    "scope for any reclaim decision.\n"
    f"- Emperor per-class rulings {CLASS_RULINGS_DATE} stand: each class "
    "is reclaimed only per its own ruling; no blanket sweep.\n"
    "- Registration fence: any reclaimed artifact must be registered "
    "(board/ledger) BEFORE deletion; unregisterable artifacts are "
    "left in place.\n"
    "- A same-filesystem move is NOT a reclaim: this volume is a single "
    "filesystem, so moving a file into an archive frees ZERO bytes. An "
    "admissible artifact (per-class ruling + registration fence + 48h "
    "recency floor) is DELETED; anything not obviously garbage, or any "
    "class whose own ruling says archive, is LEFT IN PLACE and REPORTED - "
    "never moved.\n"
)


#: The dispatch MODES (design §2): the single switch for which fences
#: apply. ``auto`` = the cap-level evaluator tick, ``timer`` = the hourly
#: row's request, ``auto-critical`` = the metric event at >= 95%,
#: ``manual`` = the operator/front-door run-now.
DISPATCH_MODES: tuple[str, ...] = ("auto", "auto-critical", "timer", "manual")


def _naive_utc(dt):
    """Drop a tz to naive UTC (the package's TZ posture) for comparisons.

    A tz-aware stamp is converted to UTC before its tzinfo is dropped;
    a naive stamp is assumed already UTC.
    """
    from datetime import timezone

    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _newest_anchor_view(
    row_view: dict | None, ledger_view: dict | None
) -> dict | None:
    """The NEWER of the two rule-6 anchor views (leader ruling 3).

    ``dispatched_at``/``created_at`` are naive-UTC ISO TEXT, so a parsed
    datetime comparison decides; an unparseable stamp on one side never
    silently wins the window (the caller's parse then fails closed).
    When both are present and equal, the anchor ROW wins (it is the
    dispatch-moment reservation this service wrote).
    """
    from datetime import datetime

    if row_view is None:
        return ledger_view
    if ledger_view is None:
        return row_view
    try:
        row_dt = _naive_utc(
            datetime.fromisoformat(str(row_view.get("dispatched_at", "")))
        )
        ledger_dt = _naive_utc(
            datetime.fromisoformat(str(ledger_view.get("dispatched_at", "")))
        )
    except (TypeError, ValueError):
        # An unparseable stamp cannot be proven older: let the anchor-row
        # path keep its existing fail-closed parse handling.
        return row_view
    return ledger_view if ledger_dt > row_dt else row_view


@dataclass(frozen=True)
class FenceDecision:
    """The fences' verdict for one dispatch request.

    ``mode`` echoes the dispatch mode the decision was made under;
    ``anchor_source`` names the effective rule-6 anchor source
    ("anchor-row" | "dispatch-ledger" | "" when no anchor applied);
    ``void_streak_cap_engaged`` is TRUE when the M2 consecutive-void
    cap produced (or contributed to) the refusal — the caller's signal
    to raise the ONE critical notice.
    """

    admissible: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)
    census: dict = field(default_factory=dict)
    next_allowed_at: str | None = None
    mode: str = "auto"
    anchor_source: str = ""
    void_streak_cap_engaged: bool = False

    @property
    def reason_text(self) -> str:
        return "; ".join(self.reasons) if self.reasons else ""


def extract_kind_token(text: str | None) -> str | None:
    """Extract the typed kind token from a commission (or None).

    The token is recognised ONLY in the FINAL NON-EMPTY line of the
    commission. Trailing whitespace, trailing blank lines and a trailing
    control-plane ``<meta>…</meta>`` line (appended by
    ``send_message(load_skill=...)`` AFTER the token — the transport's
    own trailer, never part of the commission prose) are stripped first;
    the final line must match ``^kind=[a-z][a-z-]*$`` EXACTLY (full
    match — nothing before or after it on that line). A ``kind=``
    mention anywhere else does NOT count — in particular a MID-SENTENCE
    or BACKTICKED token (``Final line: `kind=disk-cleanup`.``) is NOT a
    token. NO lstrip: a line with leading whitespace is NOT a token
    line. Lowercase letters and hyphens only.
    """
    if not text:
        return None
    stripped = _TRAILING_META_RE.sub("", text.rstrip())
    # str.splitlines() is KEPT here on purpose: this is the kind-token
    # grammar, NOT the host-facts record grammar. The token is defined as
    # the final NON-EMPTY LINE of the commission, and a control byte
    # (VT/FF/NEL/U+2028) IS a line separator in that grammar - so a
    # commission whose final line is "kind=<token>" + a control byte still
    # carries its token. The host-facts parser (::_parse_host_facts) uses
    # the opposite rule ("\n" ONLY) and the two are separate contracts.
    lines = stripped.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return None
    final = lines[-1].rstrip()
    match = _KIND_TOKEN_RE.fullmatch(final)
    if match:
        return match.group(1)
    return None


@dataclass(frozen=True)
class CensusClassification:
    """The rule-3 census verdict over ONE read's carriers.

    ``counts``       — kind → live dispatch count (the fence's input).
    ``kind_by_carrier`` — carrier_id → the kind that carrier CARRIES (its
                        own parse, or the inherited kind for a job row
                        whose own text carries no bare token).
    ``inherited_from``  — carrier_id → the child-dispatch carrier that
                        supplied an inherited kind (a job row whose OWN
                        text carries no bare token but whose child
                        dispatch does — the anomaly 6c7690f6 shape).
    """

    counts: dict[str, int]
    kind_by_carrier: dict[str, str]
    inherited_from: dict[str, str]


def _carried_kind_hint(carrier: Any) -> str | None:
    """The CARRIED-FORWARD lane kind carried by a carrier (or None).

    The hint is ACCEPTED ONLY IF it IS a bare kind token per the FROZEN
    grammar — ``_KIND_TOKEN_RE.fullmatch("kind=" + hint)`` must match,
    which is exactly that grammar's captured group (``^[a-z][a-z-]*$``:
    NO lstrip, NO whitespace, NO prefix).  The hint is used UNMODIFIED.

    Everything else is REJECTED (None): a ``kind=<x>``-prefixed form, an
    upper-case or otherwise invalid token, a value carrying ANY
    whitespace, a non-string, an empty value.  A rejected hint leaves the
    lane UNNAMED — the pre-fix behaviour and the SAFE direction: a lane
    the census cannot name is the very defect the carried-forward kind
    exists to close, while a lane named by a key the frozen grammar
    could not have produced would suppress NOTHING (a census key IS the
    suppression key) and would be a second, looser vocabulary beside the
    frozen one.

    Read with ``getattr`` so a carrier built BEFORE the field existed
    classifies EXACTLY as before — the hint is simply absent and never
    raises.
    """
    hint = getattr(carrier, "kind_hint", None)
    if not isinstance(hint, str):
        return None
    if not _KIND_TOKEN_RE.fullmatch("kind=" + hint):
        return None
    return hint


def classify_census_carriers(carriers: list[Any]) -> CensusClassification:
    """Pair the two dispatch ledgers and count the typed kinds.

    Pure (no engine, no I/O) so the pairing rules are unit-testable
    without a database:

    1. A ``message_queue`` row that MIRRORS a job row's own dispatch
       (same instance_id + identical text) is THE SAME DISPATCH recorded
       in both ledgers — dropped, never counted twice.
    2. A child dispatch (``source = internal_agent:<parent>``) belongs to
       the dispatch family of the live job row whose ``instance_id`` the
       source names. A child carrying a typed kind makes the job row a
       lane of that kind (the load_skill dispatch shape: the child's text
       ends ``kind=<token>`` + the ``<meta>`` trailer).
    3. A child is counted SEPARATELY only when its kind is a DIFFERENT
       kind from the LANE's — the job row's own token, or the kind its
       first kinded child supplies (rule 2) — one lane, one count per
       kind.
    4. A message_queue row with no live job-row parent (a direct
       send_message dispatch) counts on its own.
    5. The CARRIED-FORWARD kind (``kind_hint`` on the lane's carrier) is
       the LOWEST-precedence fallback for the LANE kind — consulted only
       when the lane's own token (1) and its live kinded child (2) both
       came up empty. It is accepted ONLY as a bare kind token per the
       SAME frozen grammar (a census key IS the suppression key): a hint
       the frozen grammar could not have produced leaves the lane
       UNNAMED. It NAMES the lane: it never introduces a new lane, never
       creates an extra count, and never touches ``inherited_from`` (the
       consumed child it came from is not a carrier, so there is no
       carrier id to point at).
    """
    job_carriers = [
        c for c in carriers or []
        if getattr(c, "source_table", "job_queue_items") == "job_queue_items"
    ]
    mq_carriers = [
        c for c in carriers or []
        if getattr(c, "source_table", "") == "message_queue"
    ]

    def _text(carrier: Any) -> str:
        return getattr(carrier, "message", None) or ""

    # (1) de-duplicate the mirrored dispatch
    job_dispatch_keys = {
        (getattr(c, "instance_id", None), _text(c)) for c in job_carriers
    }
    mq_carriers = [
        m for m in mq_carriers
        if (getattr(m, "instance_id", None), _text(m)) not in job_dispatch_keys
    ]

    children_by_parent: dict[Any, list[Any]] = {}
    for m in mq_carriers:
        parent = getattr(m, "parent_instance_id", None)
        if parent:
            children_by_parent.setdefault(parent, []).append(m)

    kind_by_carrier: dict[str, str] = {}
    inherited_from: dict[str, str] = {}
    consumed: set[str] = set()

    def _carrier_id(carrier: Any) -> str:
        return str(getattr(carrier, "carrier_id", "") or id(carrier))

    for job in job_carriers:
        job_id = _carrier_id(job)
        own_kind = extract_kind_token(_text(job)) or ""
        # The LANE kind: the job row's own token, or — when the row's own
        # text carries none — the kind its FIRST kinded child supplies
        # (rule 2).  Every later child whose kind equals the lane kind is
        # the same lane pass and is consumed (rule 3: comparison is against
        # the lane kind, NEVER against the possibly-empty original own).
        lane_kind = own_kind
        if own_kind:
            kind_by_carrier[job_id] = own_kind
        for child in children_by_parent.get(getattr(job, "instance_id", None), ()):
            child_id = _carrier_id(child)
            child_kind = extract_kind_token(_text(child)) or ""
            if not child_kind:
                continue
            kind_by_carrier[child_id] = child_kind
            if not lane_kind:
                # (2) the lane's kind arrives on its child dispatch
                kind_by_carrier[job_id] = child_kind
                inherited_from[job_id] = child_id
                lane_kind = child_kind
                consumed.add(child_id)
            elif child_kind == lane_kind:
                # (3) same kind — one lane, one count
                consumed.add(child_id)
        # children of OTHER kinds stay counted separately (they are a
        # genuinely different destructive pass of this lane)
        # (5) the CARRIED-FORWARD kind — the LOWEST precedence.  A lane
        # whose own message carries no token and whose kinded child was
        # CONSUMED (terminal) before the census ran can be named by
        # NEITHER rule 1 nor rule 2: the census would count the live lane
        # as NOTHING.  The storage read resolves the lane's kind from its
        # consumed children and carries it forward on the lane's carrier
        # (``kind_hint``) — a BARE kind token per the SAME frozen grammar
        # (the helper refuses anything the grammar could not produce, and
        # a refused hint leaves the lane UNNAMED).  It is read with
        # getattr, so a carrier built before the field existed classifies
        # EXACTLY as before (never raises).
        if not lane_kind:
            carried = _carried_kind_hint(job)
            if carried:
                kind_by_carrier[job_id] = carried
                lane_kind = carried
                # ``inherited_from`` is DELIBERATELY untouched: the
                # carried kind came from a CONSUMED child, which is NOT a
                # carrier — there is no carrier id to point at.  The lane
                # is counted ONCE by the job counting loop below; the
                # carried kind never introduces a new lane nor an extra
                # count.

    for m in mq_carriers:
        m_id = _carrier_id(m)
        if m_id in consumed:
            continue
        kind = extract_kind_token(_text(m)) or ""
        if kind:
            kind_by_carrier[m_id] = kind

    counts: dict[str, int] = {}
    for job in job_carriers:
        kind = kind_by_carrier.get(_carrier_id(job))
        if kind:
            counts[kind] = counts.get(kind, 0) + 1
    for m in mq_carriers:
        if _carrier_id(m) in consumed:
            continue
        kind = kind_by_carrier.get(_carrier_id(m))
        if kind:
            counts[kind] = counts.get(kind, 0) + 1
    return CensusClassification(
        counts=counts, kind_by_carrier=kind_by_carrier,
        inherited_from=inherited_from,
    )


class Fences:
    """Rule 6 (anchor window) + rule 3 (typed census) for one service."""

    def __init__(
        self,
        engine: Any,
        config: WatchdogConfig,
        *,
        population: str | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._engine = engine
        self._config = config
        self._population = population
        self._clock = clock

    # ── population ──────────────────────────────────────────────────────

    def population(self) -> str:
        """The rule-6 population: ``host:{mount}`` by default (the
        fenced unit is the FILESYSTEM — one lane per mount per 24 h;
        a different mount is a different population)."""
        if self._population:
            return self._population
        return f"host:{self._config.mount}"

    # ── rule 6 — the anchor window ──────────────────────────────────────

    def check_lane_window(
        self, kind: str, population: str | None = None
    ) -> tuple[bool, str | None, dict]:
        """Rule 6 read: is a lane for ``population`` admissible now?

        The anchor ROW is KIND-AGNOSTIC by ruling (fix-round 1): the
        24 h window is population-only — a lane of ANY kind dispatched
        for this population inside the window bars the next lane (rule 6
        is "AT MOST ONE reclaim lane per 24 h per population"). ``kind``
        stays in the signature for the refusal text and the anchor view;
        the row itself still carries its kind as the record.

        The dispatch LEDGER source is KIND-FILTERED to ``kind``
        (deliberate asymmetry, design §6): ``storage.latest_reclaim_lane_anchor``
        returns the newest TERMINAL job whose commission ends
        ``kind=<kind>`` inside the window. The EFFECTIVE anchor is the
        NEWEST of the two by dispatch time (leader ruling 3); the view's
        ``anchor_source`` names which one won.

        Returns ``(admissible, next_allowed_at_iso, anchor_view)``.
        ``admissible=False`` means a lane was dispatched for this
        population inside the 24 h window — barred outright (the
        caller still ALERTS, rule 5). A read failure of EITHER source
        is BARRED (fail-closed) with the error in the view.
        """
        pop = population or self.population()
        anchor = None
        try:
            anchor = storage.latest_anchor(self._engine, pop)
            ledger = storage.latest_reclaim_lane_anchor(
                self._engine, pop, kind=kind, window_s=LANE_WINDOW_S
            )
        except Exception as exc:  # noqa: BLE001 — an unreadable anchor
            # table (or ledger) is a FAIL-CLOSED fence error, not an
            # admissibility signal
            logger.warning(
                "[disk-watchdog] rule-6 anchor read failed (%s: %s) — "
                "treating as BARRED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return False, None, {
                "error": f"anchor read failed: {type(exc).__name__}: {exc}"
            }

        row_view: dict | None = None
        if anchor is not None:
            row_view = {
                "kind": anchor.kind,
                "lane_ref": anchor.lane_ref,
                "dispatched_at": anchor.dispatched_at,
                "population": anchor.population,
                "anchor_source": "anchor-row",
            }
        ledger_view: dict | None = None
        if ledger is not None:
            ledger_message = getattr(ledger, "message", None) or ""
            ledger_view = {
                "kind": (
                    getattr(ledger, "kind", None)
                    or extract_kind_token(ledger_message)
                    or kind
                ),
                "lane_ref": getattr(ledger, "job_id", "") or "",
                "dispatched_at": getattr(ledger, "created_at", "") or "",
                "population": pop,
                "anchor_source": "dispatch-ledger",
            }

        effective = _newest_anchor_view(row_view, ledger_view)
        if effective is None:
            return True, None, {}
        try:
            from datetime import datetime, timedelta

            dispatched = _naive_utc(datetime.fromisoformat(str(effective["dispatched_at"])))
            next_allowed = (dispatched + timedelta(seconds=LANE_WINDOW_S)).isoformat()
            now = datetime.fromisoformat(storage.now_iso())
            if (now - dispatched).total_seconds() < LANE_WINDOW_S:
                return False, next_allowed, effective
            expired = dict(effective)
            expired.pop("population", None)
            expired["expired"] = True
            return True, None, expired
        except Exception as exc:  # noqa: BLE001 — an unparseable stamp
            # cannot be proven outside the window ⇒ fail-closed
            logger.warning(
                "[disk-watchdog] rule-6 anchor stamp unparseable (%s: %s) "
                "— treating as BARRED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return False, None, {
                "error": f"anchor stamp unparseable: {type(exc).__name__}",
                "lane_ref": getattr(anchor, "lane_ref", ""),
                "anchor_source": effective.get("anchor_source", ""),
            }

    def record_anchor(
        self, kind: str, lane_ref: str, population: str | None = None
    ) -> int | None:
        """Insert the rule-6 anchor BOUND TO THE DISPATCH MOMENT.

        Fix-round 2 (C1): actuation calls this BEFORE the enqueue await
        with an EMPTY ``lane_ref`` — the row is the window RESERVATION,
        so no concurrent tick can see a clear window while the dispatch
        coroutine is suspended. After the awaited enqueue the same row
        is stamped with the real reference via ``update_anchor``; a
        failed enqueue voids it.

        Returns the anchor row id (or None).
        """
        from daemon.models.disk_watchdog import DiskWatchdogLaneAnchor

        pop = population or self.population()
        row = DiskWatchdogLaneAnchor(
            kind=kind,
            population=pop,
            dispatched_at=storage.now_iso(),
            lane_ref=str(lane_ref),
        )
        return storage.insert_anchor(self._engine, row)

    def stamp_anchor(self, anchor_id: int, lane_ref: str) -> None:
        """ND-2: stamp the REAL lane reference onto a reservation whose
        dispatch LANDED while its caller was cancelled (the outcome
        settle). Same write as ``update_anchor``; named for the settle.
        """
        self.update_anchor(anchor_id, lane_ref)

    def update_anchor(self, anchor_id: int, lane_ref: str) -> None:
        """Stamp the REAL lane reference onto a reserved anchor (C1)."""
        storage.update_anchor_lane_ref(self._engine, anchor_id, lane_ref)

    def void_anchor(self, anchor_id: int) -> None:
        """Delete a just-minted anchor after a FAILED dispatch — no
        live anchor survives a failed dispatch (rule 6)."""
        try:
            storage.void_anchor(self._engine, anchor_id)
        except Exception:  # noqa: BLE001 — the void never masks the failure
            logger.warning(
                "[disk-watchdog] void_anchor(%s) failed — a stale anchor "
                "row may survive; inspect disk_watchdog_lane_anchor",
                anchor_id,
                exc_info=True,
            )

    # ── rule 3 — the typed in-flight census (K4(a) in-process) ─────────

    def census_live_by_kind(
        self, *, live_probe: Callable[[], list[Any]] | None = None
    ) -> tuple[dict[str, int], str | None]:
        """The cross-project in-flight census BY TYPED kind token.

        Reads the dispatch ledger IN-PROCESS (the daemon's own
        repositories + pool — K4(a) term 1; ``live_probe`` is the
        test seam that swaps the storage read). Parses each live
        carrier's OWN commission FINAL NON-EMPTY LINE with the frozen
        grammar (NO lstrip — see ``extract_kind_token``), attributes the
        child dispatches (``message_queue``) to the live job rows their
        ``source`` names, and de-duplicates a dispatch that appears in
        both ledgers.

        Returns ``(counts_by_kind, error)`` — ``error`` non-None means
        the census is **UNKNOWN** (the read failed): UNKNOWN is NEVER
        "none" and the caller REFUSES to dispatch.
        """
        try:
            carriers = live_probe() if live_probe is not None else (
                storage.census_live_kind_rows(self._engine)
            )
        except Exception as exc:  # noqa: BLE001 — UNKNOWN, never "none"
            logger.warning(
                "[disk-watchdog] K4(a) in-process census read failed "
                "(%s: %s) — census UNKNOWN: dispatch REFUSED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return {}, f"census read failed: {type(exc).__name__}: {exc}"

        try:
            classification = classify_census_carriers(carriers)
            return classification.counts, None
        except Exception as exc:  # noqa: BLE001 — an unreadable census
            # (even mid-parse) is UNKNOWN — never "none" (fail-closed)
            logger.warning(
                "[disk-watchdog] census parse failed (%s: %s) — census "
                "UNKNOWN: dispatch REFUSED (fail-closed)",
                type(exc).__name__,
                exc,
            )
            return {}, f"census parse failed: {type(exc).__name__}: {exc}"

    def check_census(
        self,
        kind: str,
        *,
        live_probe: Callable[[], list[Any]] | None = None,
    ) -> tuple[bool, dict]:
        """Rule 3 read, KIND-FILTERED: is ``kind`` clear of in-flight lanes?

        * census UNKNOWN (read failed) ⇒ ``(False, {"census": "unknown",
          "measurement": "degraded", error})`` — REFUSE and SAY SO
          (silence is never "none"; the degraded state is LOUD: a blind
          census must never read as a clean empty count).
        * a live SAME-kind lane (cross-project) ⇒ ``(False, {...})`` —
          suppressed. A DIFFERENT kind does NOT suppress (a live
          ``worktree-reclaim`` lane does not bar ``disk-cleanup``).
        """
        counts, error = self.census_live_by_kind(live_probe=live_probe)
        if error is not None:
            return False, {
                "census": "unknown",
                "measurement": "degraded",
                "error": error,
            }
        same_kind = counts.get(kind, 0)
        view = {
            "census": counts,
            "measurement": "ok",
            "same_kind_live": same_kind,
        }
        if same_kind > 0:
            return False, view
        return True, view

    # ── the composite pre-dispatch check ────────────────────────────────

    def _rule6_reason(
        self, kind: str, *, mode: str = "auto"
    ) -> tuple[bool, tuple[str, ...], dict]:
        """The rule-6 read → (ok, reasons, anchor_view).

        ``kind`` is the REQUESTED kind — the barring anchor ROW may be of
        a DIFFERENT kind (the 24 h window is population-only, kind-
        agnostic); the refusal text names the anchor's ACTUAL kind and
        its SOURCE (anchor-row vs dispatch-ledger).

        MODE-GATED (design §5): rule 6 is BYPASSED for ``manual`` (the
        Emperor's trigger matrix: manual always bypasses) and for
        ``auto-critical`` (the metric event at >= 95% runs right away).
        The window is still READ so the view (and ``anchor_source``)
        stays honest; only the refusal is skipped.

        EXCEPTION: an UNREADABLE anchor ledger is a fail-closed posture
        (design §3: "unreadable anchor … still refuse"), not the
        positive rule-6 gate — it refuses in EVERY mode.
        """
        window_ok, _next_allowed, anchor_view = self.check_lane_window(kind)
        if anchor_view.get("error"):
            return False, (
                "rule 6 (24h/population): anchor ledger unreadable — "
                "fail-closed refuse",
            ), anchor_view
        if mode in ("manual", "auto-critical"):
            return True, (), anchor_view
        if window_ok:
            return True, (), anchor_view
        return False, (
            f"rule 6 (ONE lane per 24h per population): a "
            f"{anchor_view.get('kind', 'reclaim')} lane was already "
            f"dispatched for {self.population()} at "
            f"{anchor_view.get('dispatched_at', 'unknown')} via "
            f"{anchor_view.get('anchor_source', 'anchor-row')} "
            f"(lane_ref={anchor_view.get('lane_ref', 'unknown')}) — "
            "second lane barred outright (ANY kind — the 24h window "
            "is population-only)",
        ), anchor_view

    def _rule3_reason(
        self, kind: str, *, live_probe=None
    ) -> tuple[bool, tuple[str, ...], dict]:
        """The rule-3 read → (ok, reasons, census_view)."""
        census_ok, census_view = self.check_census(kind, live_probe=live_probe)
        if census_ok:
            return True, (), census_view
        if census_view.get("census") == "unknown":
            return False, (
                "rule 3 (in-flight census): census UNKNOWN (not "
                "'none') — refusing to dispatch: "
                + str(census_view.get("error", "unreadable")),
            ), census_view
        return False, (
            f"rule 3 (in-flight census): {census_view.get('same_kind_live', 0)} "
            f"live same-kind ({kind}) lane(s) cross-project — "
            "same-kind in-flight suppresses",
        ), census_view

    def _backoff_reason(self, *, mode: str = "auto") -> str | None:
        """K2: refuse a retry while the post-void backoff is live.

        The row PERSISTS across restart by construction (a table). An
        unreadable backoff NEVER bars forever (fail-open on the read is
        fine here: rule 6 still governs success lanes; a lost backoff
        only re-admits the storm, never a wrong dispatch).

        MODE-GATED (leader ruling 2): the backoff is unchanged for every
        automatic mode and SKIPPED for ``manual`` (the operator escape
        hatch). ``disk_watchdog_status`` still SHOWS the backoff state.
        """
        if mode == "manual":
            return None
        try:
            until = storage.backoff_until(self._engine, self.population())
        except Exception:  # noqa: BLE001 — a read failure never bars forever
            logger.warning(
                "[disk-watchdog] backoff read failed — proceeding",
                exc_info=True,
            )
            return None
        if not until:
            return None
        from datetime import datetime

        try:
            until_ts = datetime.fromisoformat(str(until)).timestamp()
        except (TypeError, ValueError):
            return None
        if float(self._clock()) < until_ts:
            return (
                "post-void backoff: a retry for this population is "
                f"refused until {until} (a failed lane must not "
                "re-dispatch every tick)"
            )
        return None

    def _spacing_reason(self, mode: str) -> str | None:
        """R2: the anti-runaway spacing gate (design §4/§5).

        Reads the lane state for this population and returns
        ``lane_state.gate_reason`` while the next automatic dispatch is
        still in the future. MODE-GATED: skipped for ``manual``; applied
        for ``auto``, ``auto-critical`` and ``timer``.

        A read failure NEVER bars (log + None) — the same posture as the
        backoff read: rule 6 still governs success lanes, and a lost
        deadline only re-admits a lane, never a wrong dispatch.
        """
        if mode == "manual":
            return None
        try:
            from . import lane_state

            state = lane_state.read_state(self._engine, self.population())
            return lane_state.gate_reason(state)
        except Exception:  # noqa: BLE001 — a read failure never bars forever
            logger.warning(
                "[disk-watchdog] lane-state read failed — proceeding",
                exc_info=True,
            )
            return None

    def _void_streak_cap_reason(self, *, mode: str = "auto") -> str | None:
        """M2: the consecutive-void cap — dispatch STOPPED on a streak.

        Fires when the LAST settled lane was a ``self-check-stop`` AND
        the consecutive non-productive streak has reached
        ``config.void_streak_cap`` (default 3): three consecutive lanes
        hard-stopped at their own STEP-0 self-check — a fourth would
        hard-stop the same way, so the AUTOMATIC dispatch is refused
        with the typed reason and the caller raises ONE critical notice.

        The cap is NOT time-based: it lifts ONLY when a productive lane
        resets the streak (``record_outcome``). MODE-GATED: skipped for
        ``manual`` — the operator's explicit escape is the path that can
        run the productive lane that lifts the cap (capping manual would
        make an engaged cap unrecoverable). ``auto`` / ``auto-critical``
        / ``timer`` all carry it.

        A read failure of the lane state NEVER bars (log + None — the
        existing posture).
        """
        if mode == "manual":
            return None
        cap = int(getattr(self._config, "void_streak_cap", 3) or 0)
        if cap <= 0:
            return None  # a non-positive cap disables the gate
        try:
            from . import lane_state

            state = lane_state.read_state(self._engine, self.population())
        except Exception:  # noqa: BLE001 — a read failure never bars forever
            logger.warning(
                "[disk-watchdog] lane-state read failed (void-streak cap) "
                "— proceeding",
                exc_info=True,
            )
            return None
        if state is None:
            return None
        # M2 + FIX-1b: the cap covers ALL non-productive outcomes
        # (no-op / failed / unknown / self-check-stop / removed-nothing).
        # A productive lane resets the streak and lifts the cap.
        _NON_PRODUCTIVE = {
            "no-op",
            "failed",
            "unknown",
            "self-check-stop",
            "removed-nothing",
        }
        last_outcome = str(state.last_outcome or "")
        if last_outcome not in _NON_PRODUCTIVE:
            return None
        streak = int(state.consecutive_noop_lanes or 0)
        if streak < cap:
            return None
        return (
            "consecutive-void cap: "
            f"{streak} consecutive {last_outcome} lanes for "
            f"{self.population()} — dispatch STOPPED (operator "
            "attention required; a productive lane lifts the cap)"
        )

    def pre_dispatch(
        self,
        kind: str,
        *,
        mode: str = "auto",
        live_probe: Callable[[], list[Any]] | None = None,
    ) -> FenceDecision:
        """The mode-aware composite fence (design §2/§5).

        Gate order (first refusal wins, but ALL reasons are collected so
        the alert says everything at once):

        1. the post-void backoff (skipped for ``manual``),
        2. the anti-runaway spacing (skipped for ``manual``),
        2b. the M2 consecutive-void cap (skipped for ``manual``) —
            AFTER the spacing gate and BEFORE rule 6: when the last
            settled lane was a ``self-check-stop`` and the streak has
            reached ``config.void_streak_cap``, the dispatch is STOPPED
            (a productive lane lifts the cap),
        3. rule 6 (skipped for ``manual`` and ``auto-critical``),
        4. rule 3 (applies in EVERY mode — the one-lane census binds).

        An unknown ``mode`` refuses fail-closed. All checks are read-only
        here — the anchor is written by actuation at the dispatch moment
        only. ``live_probe`` is the census test seam (None = the real
        in-process ledger read). ``void_streak_cap_engaged`` carries the
        cap's engagement so the caller raises the ONE critical notice.
        """
        if mode not in DISPATCH_MODES:
            return FenceDecision(
                admissible=False,
                reasons=(f"unknown dispatch mode {mode} (fail-closed refuse)",),
                mode=str(mode),
            )
        backoff_reason = self._backoff_reason(mode=mode)
        spacing_reason = self._spacing_reason(mode)
        cap_reason = self._void_streak_cap_reason(mode=mode)
        r6_ok, r6_reasons, anchor_view = self._rule6_reason(kind, mode=mode)
        r3_ok, r3_reasons, census_view = self._rule3_reason(
            kind, live_probe=live_probe
        )
        reasons = (
            ((backoff_reason,) if backoff_reason else ())
            + ((spacing_reason,) if spacing_reason else ())
            + ((cap_reason,) if cap_reason else ())
            + tuple(r6_reasons)
            + tuple(r3_reasons)
        )
        return FenceDecision(
            admissible=not reasons,
            reasons=reasons,
            census=census_view,
            mode=mode,
            anchor_source=str(anchor_view.get("anchor_source", "") or ""),
            void_streak_cap_engaged=bool(cap_reason),
        )
