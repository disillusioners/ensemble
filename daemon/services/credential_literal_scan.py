"""credential-literal scan classifier — the engine behind the tree-wide
"no credential in a password position" regression gate for the public repo.

THE MODULE MOVE (M8 — the classifier module API). The classifier used to
live IN the pytest gate (``tests/unit/test_credential_literal_scan.py``);
it now lives HERE — ONE truth, which the gate imports and the pack runs.
Every tree-level function takes ``repo_root: Path`` as a PARAMETER: the
location-derived module-level ``REPO_ROOT`` constant of the old test
module is RETIRED, so a consumer (daemon code, the giter pre-merge leg, a
lane script) can scan a checkout other than this module's own. The pinned
known-credential digest below SHIPS IN CODE — DISCLOSED per M8: it is a
SHA-256 of the leaked credential, NOT the secret; a digest cannot be
reversed into the value.

THE TWO ENUMERATIONS. ``scan_tree(repo_root)`` merges TWO SOURCE-TAGGED
streams and classifies both with the SAME per-file rules:

  * ``tracked_files(repo_root)`` — the TRACKED stream, enumerated with
    ``git ls-files`` (NOT a filesystem walk) so an untracked scratch file
    can never influence it; there is NO exclusion list — the sweep
    decision is redact-everywhere.
  * ``ephemeral_files(repo_root)`` — the EPHEMERAL stream, a fresh rglob
    under ``repo_root/.ephemeral/`` on EVERY call (the ephemeral tree
    mutates while a lane runs). Entries are SOURCE-TAGGED
    (``SourceTagged(rel, "ephemeral")``) and counted in SEPARATE census
    counters (``TreeScan.ephemeral_files`` / ``TreeScan.ephemeral_text_files``);
    the ``>1000`` non-vacuity assertion stays on the TRACKED set. A
    missing ``.ephemeral/`` root yields an empty stream (vacuous by
    construction, e.g. on a stage tree).

CACHE: ``tree_scan(repo_root)`` caches the TRACKED half per ``repo_root``
for the session; the EPHEMERAL half is re-enumerated and re-scanned on
every call — the cache must not go stale on the ephemeral set.
``scan_tree(repo_root)`` itself is always FRESH.

THE TOKEN: the dev-side credential literal this repo used to commit. It is
assembled from PARTS in this source on purpose::

    TOKEN = "ensemble_" + "dev"

so the detector's own file never carries a contiguous token hit, and a
repo-wide sweep can never flag the gate itself. (The token is BOTH the dev
password literal AND the dev DATABASE name — that is exactly why a lexical
grep is useless here: a naive scan of the tracked tree yields ~1.6k hits
that are ALL legitimate database / role names.)

THE SCOPE: the TRACKED tree PLUS the ephemeral tree. The tracked file set
is enumerated with ``git ls-files`` (NOT a filesystem walk) so an
untracked scratch file can never influence the TRACKED stream, and there
is NO exclusion list — the sweep decision is redact-everywhere. The
ephemeral tree is the SECOND enumeration (``ephemeral_files``: an rglob
under ``repo_root/.ephemeral/``, source-tagged, scanned FRESH on every
call) merged into the same per-file classification with its own census
counters — an ignored directory is no longer invisible to the sweep
(design §6.1/§6.2).

THE DETECTION IS POSITIONAL, NOT LEXICAL. Every occurrence is classified by
the GOVERNING NAME that carries it:

  PASSWORD  — the value sits in a CREDENTIAL position. THIS IS A FAILURE.
               Recognised shapes:
                 * a credential-ish governing name (password / passwd / pwd /
                   secret / token / credential / key) — e.g.
                   ``os.environ.get("VAR", TOKEN)``, ``os.environ["VAR"] =
                   TOKEN``, ``VAR=TOKEN``, ``export VAR=TOKEN``,
                   ``"password": TOKEN``, ``password=TOKEN``,
                   ``${VAR:-TOKEN}``;
                 * the userinfo PASSWORD component of a URI
                   (``scheme://user:TOKEN@host``);
                 * (S1) a DSN-defaults tail ``host:port/DB/USER/TOKEN``;
                 * (S2) a user/password PAIR ``user/TOKEN`` (also the
                   backtick-quoted ``(`user`/`TOKEN`)`` form);
                 * (S3) a CREDENTIAL-HEADED value — the value appears within
                   ~60 chars after a ``credential|creds|secret|auth`` head
                   word and is not in a database-name role.
  DB-NAME   — the governing name is db-ish (db / database / dsn / maint /
               scratch / schema) or the token is a database identifier. NOT a
               failure: ``POSTGRES_DB=TOKEN``, ``db=TOKEN``,
               ``"db":"TOKEN"``, the deny/allow-lists of live database
               names, ``host:port/TOKEN`` (the DSN path segment).
  PROSE     — descriptive text that does not state a password value. NOT a
               failure.

TWO FALSE-POSITIVE GUARDS (a false positive breaks the pack suite, so they
are load-bearing, not decoration):

  (F1) FILE-PATH: the token immediately followed by a sqlite file extension
       (``data/postgres/TOKEN.db``) is part of a FILE NAME derived from the
       dev database name — NOT a credential.
  (F2) BARE ``TOKEN@host``: with NO scheme and NO colon separator this is a
       NAME position (database@host), not a password. A userinfo COLON to
       the LEFT of the token (``user:TOKEN@host``, scheme-less) makes the
       token a PASSWORD — that colon is what separates the user from the
       password — and so does a FULL userinfo
       (``scheme://user:TOKEN@host``).

THE GATE MUST BE ABLE TO RED. A negative control is mandatory: a synthetic
offender is built in a tmp dir and the detector must report it. Positive
controls exercise the S1 / S2 / S3 shapes independently, the scheme-less
``user:TOKEN@host`` shape, and the PINNED-DIGEST check's S1 / S2 harvest;
negative controls prove F1 / F2 stay GREEN.

PINNED KNOWN-CREDENTIAL CHECK (a second, independent gate). A live dev
credential (29 chars, high entropy) was committed in cleartext in this
repo. Its VALUE is deliberately NOT stored here — the gate pins only its
SHA-256, which cannot be reversed into the secret. The check harvests
every value that sits in a PASSWORD position and FAILS if any candidate's
SHA-256 equals a pinned digest. The digest list is a list so a future
sweep can extend it.

WHAT "A PASSWORD POSITION" MEANS FOR THE DIGEST CHECK — the honest
statement (the extractor is NOT the detector's ``classify()`` verbatim,
and the docstring used to claim it was). The candidates come from the
SAME POSITIONAL RULES the main detector applies, and the PINNED net is
contracted to catch a pinned credential in these NINE shapes (see
PINNED_NET_SHAPES):

  * plain-assignment            — ``PG_TEST_PASSWORD = "VALUE"``
  * dict-key                    — ``{"password": "VALUE"}``
  * url-query-param             — ``?password=VALUE&mode=x``
  * bare-kwarg                  — ``connect(host="h", password=VALUE)``
  * env-style                   — ``POSTGRES_PASSWORD=VALUE``
  * env-var-read                — ``os.environ.get("PG_TEST_PASSWORD", "VALUE")``
  * scheme-full-dsn             — ``postgresql://ensemble:VALUE@host/...``
  * scheme-less-dsn             — ``ensemble:VALUE@host/...``
  * keyword-elsewhere-dsn-on-other-lines — a credential keyword on one
    line, DSN userinfo slots on others

The candidate positions:
  * a CREDENTIAL-GOVERNED slot (the env-get / env-set / shell-default /
    assign / named-colon / dict-key shapes, with a credential-ish name);
  * a URI USERINFO password slot (``scheme://user:VALUE@host``) and the
    scheme-less ``user:VALUE@host`` slot;
  * a CREDENTIAL-HEADED prose slot (``password `VALUE```);
  * the (S1) DSN-DEFAULTS TAIL (``host:port/DB/USER/VALUE``) and the (S2)
    USER/PASSWORD PAIR (``user/VALUE``, also the backtick-quoted form).

ADMISSION: a DSN-userinfo slot is admitted on its SHAPE at both the file
and the line layer — never on a credential word (the slot carries no
credential word by construction).

VARIANTS: a credential-governed value is ALSO hashed with its URL
separators (& #) cut and its edge punctuation trimmed, so a value buried
in ``?password=VALUE&mode=x`` or ``password=VALUE)`` is still caught.

KNOWN LIMIT: a value containing ``@``, ``/`` or ``:`` INSIDE a URI
userinfo is truncated at the first such character — the main net's
malformed-userinfo rule is the only cover for that class; disclosed, not
fixed here.

The digest check harvests EVERY occurrence of a shape on a line (the main
detector looks at the FIRST occurrence of each shape), so its candidate
set is a strict SUPERSET of the main detector's password positions —
never a subset — for every shape except the KNOWN LIMIT above. A
candidate is only ever REPORTED when its SHA-256 equals a pinned digest,
so the extra candidates cannot invent a finding.

FENCE DISCIPLINE: read-only over the tree it runs from (git ls-files + file
reads; no writes, no env reads of the live shell, no DB, no network). The
gate reads NO live secret source — the pinned digest is what makes it
self-contained and hermetic.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

__all__ = [
    "PINNED_CREDENTIAL_SHA256",
    "PINNED_NET_SHAPES",
    "TOKEN",
    "TOKEN_RE",
    "SourceTagged",
    "TreeScan",
    "Occurrence",
    "Verdict",
    "LineFacts",
    "classify",
    "line_facts",
    "find_occurrences",
    "scan_text",
    "tracked_files",
    "ephemeral_files",
    "scan_tree",
    "tree_scan",
    "password_candidates",
    "digest_of",
    "find_pinned_credential_hits",
    "scan_tree_for_pinned_credentials",
]

# ── the token, built from PARTS on purpose ─────────────────────────────────
# This module's own source never contains the contiguous token literal, so
# the detector cannot flag itself and any repo-wide census stays honest.
TOKEN = "ensemble_" + "dev"
TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(TOKEN) + r"(?![A-Za-z0-9_])")

# ── the PINNED known-credential digests ────────────────────────────────────
# SHA-256 of the leaked live dev credential that was committed in cleartext
# in this repo (found 2026-12-04); the VALUE is deliberately not stored here
# — a digest is not the secret and cannot be reversed into it. If a future
# sweep finds another leaked credential, add its digest to this same list.
PINNED_CREDENTIAL_SHA256 = (
    "8f4de5d2f2a08aa23572e840ad42caa28ed7750f905cbbc63f8a5311d7acb063",
)

# ── the NINE password-position shapes the PINNED net is contracted to
# catch. The gate PINS this list: the handoff enumerates these names and
# this control fails if any one of them stops being harvested through the
# real scan_tree() path. ``{v}`` is the credential VALUE slot.
PINNED_NET_SHAPES: tuple[tuple[str, str], ...] = (
    ("plain-assignment",       'PG_TEST_PASSWORD = "{v}"\n'),
    ("dict-key",               'cfg = {"password": "{v}"}\n'),
    ("url-query-param",        'url = "https://db.example.com/login?password={v}&mode=x"\n'),
    ("bare-kwarg",             'connect(host="h", password={v})\n'),
    ("env-style",              'POSTGRES_PASSWORD={v}\n'),
    ("env-var-read",           'pw = os.environ.get("PG_TEST_PASSWORD", "{v}")\n'),
    ("scheme-full-dsn",        'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'),
    ("scheme-less-dsn",        'ENGINE_URL = "ensemble:{v}@localhost:5432/ensemble_test"\n'),
    ("keyword-elsewhere-dsn-on-other-lines",
     'password = "placeholder-not-a-credential"\n'
     'ENGINE_URL = "postgresql://ensemble:{v}@localhost:5432/ensemble_test"\n'
     'REPLICA_URL = "ensemble:{v}@replica:5432/ensemble_test"\n'),
)

# ── vocabulary ─────────────────────────────────────────────────────────────
# A governing NAME is credential-ish when one of its parts is a credential
# word (or a part ENDS with one — ``PGPASSWORD`` is a password holder).
CREDENTIAL_WORDS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "secret",
        "token",
        "credential",
        "creds",
        "key",
        "keys",
        "apikey",
        "passphrase",
    }
)
# A governing NAME is db-ish when one of its parts names a database.
DB_WORDS = frozenset(
    {
        "db",
        "dbs",
        "database",
        "databases",
        "dbname",
        "dsn",
        "maint",
        "maintenance",
        "scratch",
        "schema",
        "schemas",
    }
)
# The S1 / S2 rule needs to know which segment is a ROLE / USER name.
KNOWN_USER_NAMES = (
    "ensemble",
    "ensemble_app",
    "ensemble_admin",
    "postgres",
    "root",
    "u",
    "user",
    "app",
    "admin",
)
_USER_ALT = "|".join(KNOWN_USER_NAMES)
# Sibling database names — when one of these shares the line with the token,
# the token is a database name (the deny / allow lists of live DB names).
SIBLING_DB_NAMES = (
    "ensemble_prod",
    "ensemble_prod_test",
    "ensemble_test",
    "ensemble_demo",
    "ensemble_live",
    "ensemble_sandbox",
    "ensemble_cpv2_test",
    "ensemble_test_only",
    TOKEN + "_app",
    TOKEN + "_scratch",
    TOKEN + "_test_only",
)

# ── the positional shapes ─────────────────────────────────────────────────
# (S2) a user/password PAIR: ``user/TOKEN`` and the backtick-quoted form.
RE_USER_PAIR = re.compile(
    r"(?<![A-Za-z0-9_])`?(?:" + _USER_ALT + r")`?(?:/|`/|/`)"
    + re.escape(TOKEN)
    + r"(?![A-Za-z0-9_])"
)
# (S1) a DSN-defaults TAIL: ``host:port/DB/USER/TOKEN``.
RE_DSN_TAIL = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)/(?:" + _USER_ALT + r")/"
    + re.escape(TOKEN)
    + r"(?![A-Za-z0-9_])"
)
# (S3) a CREDENTIAL-HEADED value: the head word introduces the value.
RE_CRED_HEAD = re.compile(r"(?i)\b(?:credential|creds|secret|auth)(?:s|es)?\b")
# (F1) the token is part of a sqlite FILE NAME.
RE_SQLITE_SUFFIX = re.compile(r"\.(?:db|sqlite|sqlite3)(?![A-Za-z0-9_])")
# The DSN PATH tail: ``host:port/TOKEN`` — the token is the DATABASE
# segment of a DSN, not a password.
RE_DSN_PATH = re.compile(r":[^/\s]*/$")
# (F2) a bare ``TOKEN@host`` — a NAME position when there is no scheme.
RE_AT_TAIL = re.compile(r"\s*@")
# A URI scheme marker anywhere to the left of the token.
RE_SCHEME = re.compile(r"://")
# A userinfo COLON separator immediately to the left of the token — the
# ``user:TOKEN@host`` shape (the password slot of a scheme-less userinfo).
RE_USERINFO_COLON = re.compile(r":\s*$")
# A URI scheme run that reaches the token without whitespace.
RE_SCHEME_RUN = re.compile(r"://[^\s]*$")
# A URI userinfo PASSWORD component: ``scheme://user:`` immediately left.
RE_URI_USERINFO = re.compile(r"://[^\s/@]*:[^\s/@]*$")

# ── the GOVERNING-NAME shapes (a value slot and the name that owns it) ────
RE_ENV_GET = re.compile(
    r"(?:os\.environ\.get|os\.getenv|getenv)\(\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*,"
)
RE_ENV_SET = re.compile(r"os\.environ\[\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\]\s*=")
RE_SHELL_DEFAULT = re.compile(r"\$\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::-|-|:=)")
RE_ASSIGN = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)")
RE_DICT_KEY = re.compile(r"['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*:\s*")
RE_NAMED_COLON = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*:\s+")
# The gap between a governing name and its value may only hold quoting and
# punctuation — anything else means the "governor" is not actually governing
# this value (e.g. ``engine: 127.0.0.1:5432/TOKEN``).
RE_GOVERNOR_GAP = re.compile(r"^[\s\"'()\[\]{}!=<>:;,+*/-]*$")


# ===========================================================================
# the pure detector — text in, verdicts out
# ===========================================================================
@dataclass(frozen=True)
class Occurrence:
    """One token occurrence in one file."""

    path: str
    line: int
    col: int
    text: str

    def where(self) -> str:
        return f"{self.path}:{self.line}:{self.col}: {self.text}"


@dataclass(frozen=True)
class Verdict:
    """One classified occurrence."""

    occ: Occurrence
    kind: str  # "PASSWORD" | "DB-NAME" | "PROSE"
    reason: str

    @property
    def is_failure(self) -> bool:
        return self.kind == "PASSWORD"

    def where(self) -> str:
        return f"{self.occ.path}:{self.occ.line}: {self.occ.text}  [{self.kind}: {self.reason}]"


def _name_parts(name: str) -> list[str]:
    return [p for p in re.split(r"[^a-z0-9]+", name.lower()) if p]


def is_credential_name(name: str) -> bool:
    """True when ``name`` governs a CREDENTIAL value."""
    for part in _name_parts(name):
        if part in CREDENTIAL_WORDS:
            return True
        for word in CREDENTIAL_WORDS:
            if len(part) > len(word) and part.endswith(word):
                return True
    return False


def is_db_name(name: str) -> bool:
    """True when ``name`` governs a DATABASE value."""
    return any(part in DB_WORDS for part in _name_parts(name))


LEFT_WINDOW = 300


@dataclass(frozen=True)
class LineFacts:
    """Per-line facts computed ONCE (they do not depend on the token span)."""

    line: str
    s1: re.Match | None
    s2: re.Match | None
    sibling: bool


def line_facts(line: str) -> LineFacts:
    s1 = RE_DSN_TAIL.search(line)
    s2 = RE_USER_PAIR.search(line)
    sibling = any(sib != TOKEN and sib in line for sib in SIBLING_DB_NAMES)
    return LineFacts(line=line, s1=s1, s2=s2, sibling=sibling)


def _governor(left: str) -> str | None:
    """The governing NAME that owns the value slot the token sits in.

    Returns the name, or None when the token is not in a named value slot.
    """
    best: tuple[int, str] | None = None
    for pattern in (RE_ENV_GET, RE_ENV_SET, RE_SHELL_DEFAULT, RE_ASSIGN, RE_DICT_KEY,
                    RE_NAMED_COLON):
        for match in pattern.finditer(left):
            name = match.group(1)
            if name is None:
                continue
            gap = left[match.end():]
            if not RE_GOVERNOR_GAP.match(gap):
                continue
            if best is None or match.end() > best[0]:
                best = (match.end(), name)
    return best[1] if best else None


RE_STANDALONE_ELEMENT = re.compile(
    r"^['\"`]" + re.escape(TOKEN) + r"['\"`],?$"
)
RE_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def classify(
    line: str,
    start: int,
    end: int,
    facts: LineFacts | None = None,
    context: str = "",
    *,
    shapes: tuple[tuple[str, str], ...] = PINNED_NET_SHAPES,
) -> tuple[str, str]:
    """Classify ONE token occurrence → (kind, reason).

    Pure: the line and the token span in, the verdict out.

    The keyword-only ``shapes`` carries the PINNED net's contracted shape
    templates (M8 — the classifier ships the net's contract as its
    default; the parity leg asserts the default IS the pinned table). The
    classifier itself is positional and does not consume the templates.
    """
    facts = facts or line_facts(line)
    left = line[max(0, start - LEFT_WINDOW):start]
    right = line[end:]

    # (F1) the token is part of a sqlite FILE NAME derived from the DB name.
    if RE_SQLITE_SUFFIX.match(right):
        return "DB-NAME", "file-name (sqlite path named after the database)"

    # URI userinfo PASSWORD component: scheme://user:TOKEN@host
    if RE_URI_USERINFO.search(left):
        return "PASSWORD", "uri-userinfo (the password component of scheme://user:TOKEN@host)"

    # A malformed userinfo (the separator was mistyped) still puts the
    # literal in the password slot: scheme://user@TOKEN@host:port
    if RE_AT_TAIL.match(right) and RE_SCHEME_RUN.search(left):
        return "PASSWORD", "uri-userinfo (malformed userinfo — the literal sits in the password slot)"

    # The DSN PATH tail ``host:port/TOKEN`` — the token is the DATABASE
    # segment of the DSN (the password slot of a DSN lives in the userinfo,
    # which the rules above already cover).
    if RE_DSN_PATH.search(left):
        return "DB-NAME", "dsn-path (host:port/TOKEN — the token is the database segment)"

    # (F2) a bare TOKEN@host is a NAME position ONLY when there is NO
    #      scheme AND NO colon separator to the left of the token. A
    #      scheme-less `user:TOKEN@host` carries a userinfo colon — the
    #      literal sits in the PASSWORD slot and is reported.
    if RE_AT_TAIL.match(right):
        if RE_USERINFO_COLON.search(left):
            return "PASSWORD", (
                "userinfo-password (a userinfo colon precedes the literal — "
                "the password slot of a scheme-less user:TOKEN@host)"
            )
        if not RE_SCHEME.search(left):
            return "DB-NAME", "name-at-host (no scheme, no colon separator — a name, not a password)"
        # A scheme IS present and the URI rules above did not match: the
        # shape is malformed, but the literal is NOT a name — fall through
        # to the remaining rules.

    # (S1) DSN-defaults tail: host:port/DB/USER/TOKEN
    dsn = facts.s1
    if dsn is not None and dsn.start() <= start and dsn.end() >= end:
        db_segment = dsn.group(1)
        if db_segment not in KNOWN_USER_NAMES and ":" not in db_segment:
            return "PASSWORD", "dsn-tail (host:port/DB/USER/TOKEN — the literal is the password slot)"

    # (S2) user/password pair: user/TOKEN
    pair = facts.s2
    if pair is not None and pair.start() <= start and pair.end() >= end:
        return "PASSWORD", "user-pair (user/TOKEN — the literal is the password slot)"

    # The governing name that owns the value slot.
    governor = _governor(left)
    if governor:
        if is_credential_name(governor):
            return "PASSWORD", f"credential-governor ({governor}=VALUE)"
        if is_db_name(governor):
            return "DB-NAME", f"db-governor ({governor}=VALUE)"

    # A standalone list element inside a database-name COLLECTION (the
    # live-database deny / allow lists) is a database identifier.
    if context and RE_STANDALONE_ELEMENT.match(line.strip()):
        if any(is_db_name(ident) for ident in RE_IDENTIFIER.findall(context)):
            return "DB-NAME", "db-collection (a bare database-name list element)"

    # A sibling database name on the same line ⇒ a database-name position.
    if facts.sibling:
        return "DB-NAME", "db-sibling (the line also names another live database)"

    # (S3) a credential HEAD word introduces the value.
    window = left[-60:]
    head = RE_CRED_HEAD.search(window)
    if head:
        return "PASSWORD", f"credential-headed ({head.group(0).lower()} introduces the value)"

    return "PROSE", "descriptive text (no credential position)"


def find_occurrences(path: str, text: str) -> list[Occurrence]:
    """Every token occurrence in ``text``, with file:line:col."""
    found: list[Occurrence] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in TOKEN_RE.finditer(line):
            found.append(
                Occurrence(
                    path=path,
                    line=lineno,
                    col=match.start() + 1,
                    text=line.strip()[:160],
                )
            )
    return found


def scan_text(path: str, text: str) -> list[Verdict]:
    """Classify every token occurrence in ``text``."""
    verdicts: list[Verdict] = []
    lines = text.splitlines()
    for lineno, line in enumerate(lines, start=1):
        if TOKEN not in line:
            continue
        facts = line_facts(line)
        context = "\n".join(lines[max(0, lineno - 9):lineno - 1])
        for match in TOKEN_RE.finditer(line):
            kind, reason = classify(line, match.start(), match.end(), facts, context)
            verdicts.append(
                Verdict(
                    occ=Occurrence(
                        path=path,
                        line=lineno,
                        col=match.start() + 1,
                        text=line.strip()[:160],
                    ),
                    kind=kind,
                    reason=reason,
                )
            )
    return verdicts


# ===========================================================================
# the tree walk — the TRACKED enumeration (git ls-files, never a filesystem
# walk) + the EPHEMERAL second enumeration (repo_root/.ephemeral rglob),
# merged as SOURCE-TAGGED streams with SEPARATE census counters
# ===========================================================================
@dataclass(frozen=True)
class TreeScan:
    """The census of what a verdict actually measured.

    ``tracked_files`` / ``text_files`` / ``binary_files`` census the
    TRACKED stream only; the EPHEMERAL stream keeps its OWN counters
    (``ephemeral_files`` / ``ephemeral_text_files``) so the ``>1000``
    non-vacuity assertion stays on the tracked set.
    """

    tracked_files: int
    text_files: int
    binary_files: int
    occurrences: int
    verdicts: list[Verdict]
    pinned_hits: list[tuple[str, int, str, str]]
    ephemeral_files: int = 0
    ephemeral_text_files: int = 0

    @property
    def failures(self) -> list[Verdict]:
        return [v for v in self.verdicts if v.is_failure]

    @property
    def db_name_hits(self) -> list[Verdict]:
        return [v for v in self.verdicts if v.kind == "DB-NAME"]

    @property
    def prose_hits(self) -> list[Verdict]:
        return [v for v in self.verdicts if v.kind == "PROSE"]


def tracked_files(repo_root: Path) -> list[str]:
    """The TRACKED file set, from ``git ls-files`` (not a filesystem walk).

    ``repo_root`` is a PARAMETER (M8): the module carries no root constant,
    so a consumer can enumerate a checkout other than this module's own.
    """
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in proc.stdout.split("\0") if name]


def ephemeral_files(repo_root: Path) -> list[str]:
    """The EPHEMERAL file set — the merged SECOND enumeration (design §6.2).

    An rglob under ``repo_root/.ephemeral/``; entries are repo-root-relative
    posix paths (the ``.ephemeral/`` prefix kept, matching the tracked
    stream's shape) and are SOURCE-TAGGED ``"ephemeral"`` where the two
    streams merge (``scan_tree``). Scanned FRESH on every call — the
    ephemeral tree mutates while a lane runs, so this enumeration is never
    cached. A missing ``.ephemeral/`` root yields an EMPTY set (the stage
    tree, for one, has none — the stream is vacuous there by construction).
    """
    root = Path(repo_root) / ".ephemeral"
    # F13/N3: a SYMLINKED `.ephemeral` root is NOT scanned — `is_dir()`
    # follows the link and rglob would enumerate the TARGET's contents
    # (a tree outside the checkout the caller did not ask about).  The
    # enumeration stays inside the checkout's own mirror.
    if root.is_symlink() or not root.is_dir():
        return []
    out: list[str] = []
    for p in root.rglob("*"):
        # F13/N3: symlinked ENTRIES are skipped too — a link inside the
        # mirror could point anywhere (including out of the tree).
        if p.is_symlink():
            continue
        if p.is_file():
            out.append(p.relative_to(repo_root).as_posix())
    return sorted(out)


class SourceTagged(NamedTuple):
    """One enumerated file and the enumeration stream it came from.

    ``source`` is ``"tracked"`` (git ls-files) or ``"ephemeral"`` (the
    rglob under ``repo_root/.ephemeral/``). The tag drives the SEPARATE
    census counters — the ``>1000`` non-vacuity assertion stays on the
    tracked set.
    """

    rel: str
    source: str


@dataclass(frozen=True)
class _StreamCensus:
    """The census + findings of ONE source-tagged enumeration stream."""

    files: int
    text_files: int
    binary_files: int
    verdicts: tuple[Verdict, ...]
    pinned_hits: tuple[tuple[str, int, str, str], ...]


def _scan_stream(repo_root: Path, entries: list[SourceTagged]) -> _StreamCensus:
    """The per-file classification over ONE source-tagged stream.

    The existing per-file behaviour, unchanged: read the file, skip it as
    binary on a decode/OSError, classify its token occurrences, and
    harvest its password-position candidates for the pinned-digest check.
    """
    verdicts: list[Verdict] = []
    pinned_hits: list[tuple[str, int, str, str]] = []
    text_files = 0
    binary_files = 0
    pinned = {d.lower() for d in PINNED_CREDENTIAL_SHA256}
    for entry in entries:
        rel = entry.rel
        path = repo_root / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            binary_files += 1
            continue
        text_files += 1
        if TOKEN in text:
            verdicts.extend(scan_text(rel, text))
        for value, lineno, reason in password_candidates(text):
            digest = digest_of(value)
            if digest in pinned:
                # the VALUE is deliberately NOT retained — only its digest
                pinned_hits.append((rel, lineno, reason, digest))
    return _StreamCensus(
        files=len(entries),
        text_files=text_files,
        binary_files=binary_files,
        verdicts=tuple(verdicts),
        pinned_hits=tuple(pinned_hits),
    )


def _merge_streams(tracked: _StreamCensus, ephemeral: _StreamCensus | None) -> TreeScan:
    """Merge the two stream censuses into one TreeScan (separate counters).

    I4 — the tracked leg passes ``None`` (no ephemeral stream) so the
    pre-merge credential gate stays under the 300 s house cap; the
    ephemeral counters read 0 in that case.
    """
    if ephemeral is None:
        verdicts = list(tracked.verdicts)
        return TreeScan(
            tracked_files=tracked.files,
            text_files=tracked.text_files,
            binary_files=tracked.binary_files,
            occurrences=len(verdicts),
            verdicts=verdicts,
            pinned_hits=list(tracked.pinned_hits),
            ephemeral_files=0,
            ephemeral_text_files=0,
        )
    verdicts = [*tracked.verdicts, *ephemeral.verdicts]
    return TreeScan(
        tracked_files=tracked.files,
        text_files=tracked.text_files,
        binary_files=tracked.binary_files,
        occurrences=len(verdicts),
        verdicts=verdicts,
        pinned_hits=[*tracked.pinned_hits, *ephemeral.pinned_hits],
        ephemeral_files=ephemeral.files,
        ephemeral_text_files=ephemeral.text_files,
    )


def scan_tracked_tree(repo_root: Path) -> TreeScan:
    """I4 — the TRACKED-files leg (the pre-merge credential gate).

    Scans ONLY the TRACKED enumeration (``git ls-files``) — the
    ``.ephemeral/`` enumeration (the second leg) is NOT walked, so the
    pre-merge gate stays under the 300 s house cap even when the
    ``.ephemeral/`` mirror grows past 16k files.  The ephemeral stream is
    the SECOND leg — its own registered pack (the census) and is measured
    separately.
    """
    tracked = _scan_stream(
        repo_root,
        [SourceTagged(rel, "tracked") for rel in tracked_files(repo_root)],
    )
    return _merge_streams(tracked, None)


def scan_tree(repo_root: Path) -> TreeScan:
    """Walk the tree ONCE, FRESH: the TRACKED enumeration (git ls-files)
    and the EPHEMERAL second enumeration (an rglob under
    ``repo_root/.ephemeral/``) merged as SOURCE-TAGGED streams; classify
    every token occurrence AND harvest every password-position candidate
    for the pinned-digest check. Nothing is cached here — the ephemeral
    tree mutates while a lane runs, so every call re-walks both streams.
    """
    tracked = _scan_stream(
        repo_root,
        [SourceTagged(rel, "tracked") for rel in tracked_files(repo_root)],
    )
    ephemeral = _scan_stream(
        repo_root,
        [SourceTagged(rel, "ephemeral") for rel in ephemeral_files(repo_root)],
    )
    return _merge_streams(tracked, ephemeral)


_TREE_SCAN_CACHE: dict[Path, _StreamCensus] = {}


def tree_scan(repo_root: Path) -> TreeScan:
    """The session-cached TRACKED half + the FRESH ephemeral half, merged.

    The TRACKED half is cached per ``repo_root`` (one enumeration + one
    classification per test session — the gate walks ~18k tracked files);
    the EPHEMERAL half is re-enumerated and re-scanned on EVERY call (the
    cache must not go stale on the ephemeral set). The census counters
    stay SEPARATE (``ephemeral_files`` / ``ephemeral_text_files``).
    """
    repo_root = Path(repo_root)
    tracked_half = _TREE_SCAN_CACHE.get(repo_root)
    if tracked_half is None:
        tracked_half = _scan_stream(
            repo_root,
            [SourceTagged(rel, "tracked") for rel in tracked_files(repo_root)],
        )
        _TREE_SCAN_CACHE[repo_root] = tracked_half
    ephemeral_half = _scan_stream(
        repo_root,
        [SourceTagged(rel, "ephemeral") for rel in ephemeral_files(repo_root)],
    )
    return _merge_streams(tracked_half, ephemeral_half)




# ===========================================================================
# the PINNED known-credential check — hash the CANDIDATES, not the values
# ===========================================================================
RE_CRED_VALUE_HEAD = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(?:"
    r"[A-Za-z_][A-Za-z0-9_]*(?:password|passwd|pwd|secret|token|credential|creds|apikey|passphrase|key)"
    r"|password|passwd|pwd|secret|token|credential|creds|apikey|passphrase|key"
    r")"
)
RE_QUOTED_VALUE = re.compile(r"""["'`]([^"'`\s]{1,200})["'`]""")
# ONE combined regex for every password-position SHAPE. The named groups
# carry the governing name and the value slot.
CRED_NAME_RX = (
    r"(?i:[A-Za-z0-9_]*(?:password|passwd|pwd|secret|token|credential|creds"
    r"|key|apikey|passphrase)[A-Za-z0-9_]*)"
)
RE_SLOT = re.compile(
    r"""(?x)
      ://[^\s:/@]+:(?P<uri>[^\s:/@'"]+)
    | (?:os\.environ\.get|os\.getenv|getenv)\(
        \s*['"]?(?P<ename>""" + CRED_NAME_RX + r""")['"]?\s*,\s*['"]?
        (?P<evalue>[^'"\s]{1,200})
    | \$\{\s*(?P<sname>""" + CRED_NAME_RX + r""")\s*(?::-|-|:=)\s*
        (?P<svalue>[^'"\s}]{1,200})
    | (?<![A-Za-z0-9_])(?P<name>""" + CRED_NAME_RX + r""")\s*(?::=|=)\s*['"]?
        (?P<value>[^'"\s]{1,200})
    | (?<![A-Za-z0-9_])(?P<cname>""" + CRED_NAME_RX + r""")\s*:\s+['"]?
        (?P<cvalue>[^'"\s]{1,200})
    | (?P<qname>['"]""" + CRED_NAME_RX + r"""['"])\s*:\s*['"]?
        (?P<qvalue>[^'"\s]{1,200})
    """
)
# ── the (S1)/(S2) POSITIONAL shapes in the VALUE space ───────────────────
# The main detector recognises the two POSITIONAL password shapes with the
# TOKEN-specific regexes RE_DSN_TAIL / RE_USER_PAIR. The pinned-digest
# check has to recognise the SAME shapes for an ARBITRARY value (the
# pinned credential is not the token), so the shapes are expressed over a
# VALUE SLOT here — the password slot is the LAST segment.
#
# (S1) the DSN-defaults TAIL: ``host:port/DB/USER/VALUE``.
RE_VALUE_DSN_TAIL = re.compile(
    r"(?<![A-Za-z0-9_])(?P<db>[A-Za-z_][A-Za-z0-9_]*)/(?:" + _USER_ALT + r")/"
    r"(?P<pw>[^\s'\"`@/]+)"
)
# (S2) the user/password PAIR: ``user/VALUE`` (and the backtick-quoted
# ``(`user`/`VALUE`)`` form).
RE_VALUE_USER_PAIR = re.compile(
    r"(?<![A-Za-z0-9_])`?(?:" + _USER_ALT + r")`?(?:/|`/|/`)"
    r"(?P<pw>[^\s'\"`@/]+)"
)
# (S4) a SCHEME-LESS userinfo password slot: ``user:VALUE@host`` — the
# main detector's (F2) rule (a userinfo COLON left of the value, then
# ``@``). The user segment is GENERIC (the main detector does not restrict
# it to KNOWN_USER_NAMES); the lookbehind excludes ``/`` so a scheme-full
# DSN's userinfo is harvested once by `uri-userinfo`, not twice.
RE_VALUE_USERINFO = re.compile(
    r"(?<![A-Za-z0-9_./-])(?P<user>[A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*"
    r"(?P<pw>[^\s:/@'\"`]+)@"
)
# Cheap per-line pre-filter for the candidate extractor (a line with none of
# these cannot carry a credential-shaped value).
HEAD_WORDS = (
    "credential",
    "creds",
    "secret",
    "auth",
    "password",
    "passwd",
    "pwd",
    "token",
    "apikey",
    "passphrase",
)
CRED_KEYWORDS = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "token",
    "credential",
    "creds",
    "apikey",
    "passphrase",
    "key",
    "auth",
)


def _clean_value(raw: str) -> str:
    """The VALUE a candidate slot carries (quotes stripped, unquoted values
    cut at the first whitespace — the value is what the credential IS)."""
    raw = raw.strip()
    if not raw:
        return ""
    if raw[0] in "\"'":
        quote = raw[0]
        end = raw.find(quote, 1)
        if end > 0:
            return raw[1:end]
    parts = raw.split()
    return parts[0] if parts else ""


# The edge punctuation a harvested value may carry when the shape is
# embedded in prose or in a call (``user/VALUE)`` — the credential itself
# never ends with punctuation, but the SHAPE around it may.
VALUE_EDGE_PUNCTUATION = ".,;:!?)]}>"


def _trim_value_edges(value: str) -> str:
    """The value without the edge punctuation its shape may carry."""
    return value.strip(VALUE_EDGE_PUNCTUATION)


def _value_variants(value: str) -> list[str]:
    """The value AND the bare forms a shape may bury it in: URL
    separators (& #) cut, then edge punctuation trimmed. NEVER removes the
    raw value — a variant is an ADDITIONAL candidate (superset-safe)."""
    out: list[str] = []
    seen: set[str] = set()
    def add(v: str) -> None:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    raw = value
    add(raw)
    # cut at URL separators
    cut = raw
    for sep in ("&", "#"):
        if sep in cut:
            cut = cut.split(sep, 1)[0]
    if cut != raw:
        add(cut)
    trimmed_cut = _trim_value_edges(cut)
    if trimmed_cut and trimmed_cut != cut:
        add(trimmed_cut)
    trimmed_raw = _trim_value_edges(raw)
    if trimmed_raw and trimmed_raw != raw and trimmed_raw not in seen:
        add(trimmed_raw)
    return out


def _has_user_slash(text: str) -> bool:
    """True when the text carries a known ROLE/USER name next to a slash.

    That is the SHAPE signature of the (S1)/(S2) positional shapes — the
    two password slots that carry NO credential word, so the per-file and
    per-line pre-filters must admit them on the shape alone. The
    backtick-quoted (S2) form (``(`user`/`VALUE`)``) puts a backtick
    between the name and the slash, so both spellings are probed.
    """
    return any(
        (name + "/" in text) or (name + "`/" in text)
        for name in KNOWN_USER_NAMES
    )


def file_may_carry_a_credential(text: str) -> bool:
    """A cheap per-FILE pre-filter (one lowercase + a few substring probes).

    A file with none of these keywords cannot hold a credential-shaped
    value, so the per-line scan is skipped for it entirely — UNLESS it
    carries one of the (S1)/(S2) POSITIONAL shapes, which hold no
    credential word at all.

    A DSN-userinfo slot is a credential position BY CONSTRUCTION and is
    admitted on its SHAPE at both the file and the line layer — never on a
    credential word.
    """
    low = text.lower()
    if any(needle in low for needle in CRED_KEYWORDS):
        return True
    if "/" in low and _has_user_slash(low):
        return True
    # admission by SHAPE: a DSN-userinfo slot
    if "://" in low and "@" in low:
        return True
    if "@" in low and RE_VALUE_USERINFO.search(text):
        return True
    return False


def line_may_carry_a_credential(low_line: str) -> bool:
    """A cheap per-LINE pre-filter (the line is already lowercased).

    A DSN-userinfo slot is a credential position BY CONSTRUCTION and is
    admitted on its SHAPE at both the file and the line layer — never on a
    credential word.
    """
    if any(needle in low_line for needle in CRED_KEYWORDS):
        return True
    # The (S1)/(S2) shapes carry no credential word — they are admitted on
    # their SHAPE signature (a known user name next to a slash).
    if "/" in low_line and _has_user_slash(low_line):
        return True
    # admission by SHAPE: a DSN-userinfo slot
    if "://" in low_line and "@" in low_line:
        return True
    # scheme-less userinfo: regex only runs when "@" is present
    if "@" in low_line and RE_VALUE_USERINFO.search(low_line):
        return True
    return False


def line_candidates(line: str, low_line: str, lineno: int) -> list[tuple[str, int, str]]:
    """Every value in ``line`` that sits in a PASSWORD position.

    ONE combined regex finds every candidate SHAPE; the value is harvested
    only when the governing name is credential-ish (or the slot is a URI
    userinfo / a credential-headed prose slot).
    """
    candidates: list[tuple[str, int, str]] = []

    for match in RE_SLOT.finditer(line):
        # (a) URI userinfo password component.
        if match.group("uri") is not None:
            value = _clean_value(match.group("uri"))
            if value:
                candidates.append((value, lineno, "uri-userinfo"))
            continue

        # (b) A credential-governed value slot.
        for name_group, value_group, shape in (
            ("ename", "evalue", "env-default"),
            ("sname", "svalue", "shell-default"),
            ("name", "value", "assign"),
            ("cname", "cvalue", "named-colon"),
            ("qname", "qvalue", "dict-key"),
        ):
            name = match.group(name_group)
            if name is None:
                continue
            if not is_credential_name(name.strip("'\"")):
                continue
            value = _clean_value(match.group(value_group))
            if not value:
                continue
            for v in _value_variants(value):
                candidates.append((v, lineno, f"{shape} ({name.strip(chr(39)+chr(34))})"))
            break

    # (c) A credential HEAD word introducing a value (the prose shape:
    #     "password `VALUE`" / "the credential (`user`/`VALUE`)"). Only the
    #     values inside the head word's window are harvested.
    head_at = -1
    head_word = ""
    for word in HEAD_WORDS:
        idx = low_line.find(word)
        if idx >= 0 and (head_at < 0 or idx < head_at):
            head_at = idx
            head_word = word
    if head_at >= 0 and ("\"" in line or "'" in line or "`" in line):
        window = line[head_at + len(head_word):]
        for quoted in RE_QUOTED_VALUE.finditer(window):
            candidates.append((quoted.group(1), lineno, "credential-headed prose"))

    # (e) A SCHEME-LESS userinfo password slot: ``user:VALUE@host``.
    for match in RE_VALUE_USERINFO.finditer(line):
        value = _clean_value(match.group("pw"))
        if not value:
            continue
        for v in _value_variants(value):
            candidates.append((v, lineno, "userinfo-password (scheme-less user:VALUE@host — the password slot)"))

    # (d) The two POSITIONAL password shapes, in the VALUE space: the
    #     (S1) DSN-defaults tail (`host:port/DB/USER/VALUE`) and the (S2)
    #     user/password pair (`user/VALUE`). These are the shapes the main
    #     detector classifies as PASSWORD positions (RE_DSN_TAIL /
    #     RE_USER_PAIR there) — the digest check used to harvest NOTHING
    #     from them, so a credential re-committed in either shape was never
    #     hashed and the gate stayed GREEN.
    for shape_rx, shape in (
        (RE_VALUE_DSN_TAIL, "dsn-tail"),
        (RE_VALUE_USER_PAIR, "user-pair"),
    ):
        for match in shape_rx.finditer(line):
            if shape == "dsn-tail":
                db_segment = match.group("db")
                # the SAME guard the main detector applies to the (S1) shape
                if db_segment in KNOWN_USER_NAMES or ":" in db_segment:
                    continue
            value = _clean_value(match.group("pw"))
            if not value:
                continue
            candidates.append((value, lineno, f"{shape} (positional password slot)"))
            trimmed = _trim_value_edges(value)
            if trimmed and trimmed != value:
                candidates.append((trimmed, lineno, f"{shape} (positional password slot)"))

    return candidates


def password_candidates(text: str) -> list[tuple[str, int, str]]:
    """Every value that sits in a PASSWORD position → (value, lineno, reason).

    This is the extractor the PINNED-DIGEST check uses. It applies the
    SAME positional rules as the main detector — a credential-governed
    slot, a URI userinfo password slot (scheme-full and scheme-less), a
    credential-headed prose slot, and the (S1) DSN-defaults tail / (S2)
    user-password pair positional shapes — and harvests a candidate only
    when the value occupies one of them. The PINNED net is contracted to
    catch a pinned credential in the NINE shapes named in
    PINNED_NET_SHAPES: plain-assignment, dict-key, url-query-param,
    bare-kwarg, env-style, env-var-read, scheme-full-dsn, scheme-less-dsn,
    keyword-elsewhere-dsn-on-other-lines.

    Admission: a DSN-userinfo slot is admitted on its SHAPE at both the
    file and the line layer — never on a credential word.

    Variants: a credential-governed value is ALSO hashed with its URL
    separators (& #) cut and its edge punctuation trimmed.

    Known limit: a value containing ``@``, ``/`` or ``:`` inside a URI
    userinfo is truncated at the first such character.

    It is a strict SUPERSET of the main detector's password positions: it
    harvests EVERY occurrence of the (S1)/(S2) shapes on a line, where
    the main detector looks at the FIRST occurrence of each shape. (The
    detector's own rule order — the (F1) sqlite path, the (F2)
    name-at-host guard, the db-collection and db-sibling positions —
    decides NAME positions, and a NAME position is never harvested here.)
    """
    if not file_may_carry_a_credential(text):
        return []
    candidates: list[tuple[str, int, str]] = []
    # The lowercased copy is split ONCE per file (one allocation per file,
    # not one per line) and zipped with the original lines — the case of the
    # VALUE is preserved because the extraction runs on the original line.
    orig_lines = text.splitlines()
    low_lines = text.lower().splitlines()
    for lineno, (line, low_line) in enumerate(zip(orig_lines, low_lines), start=1):
        if not line_may_carry_a_credential(low_line):
            continue
        candidates.extend(line_candidates(line, low_line, lineno))
    # de-duplicate, keeping the first reason
    seen: set[tuple[str, int]] = set()
    unique: list[tuple[str, int, str]] = []
    for value, lineno, reason in candidates:
        if not value or value == "...":
            continue
        key = (value, lineno)
        if key in seen:
            continue
        seen.add(key)
        unique.append((value, lineno, reason))
    return unique


def digest_of(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def find_pinned_credential_hits(
    text: str, digests: tuple[str, ...] = PINNED_CREDENTIAL_SHA256
) -> list[tuple[str, int, str, str]]:
    """→ (value, lineno, reason, digest) for every candidate on the pin list."""
    pinned = {d.lower() for d in digests}
    hits: list[tuple[str, int, str, str]] = []
    for value, lineno, reason in password_candidates(text):
        digest = digest_of(value)
        if digest in pinned:
            hits.append((value, lineno, reason, digest))
    return hits


def scan_tree_for_pinned_credentials(repo_root: Path) -> list[tuple[str, int, str, str]]:
    """The tree-wide pinned-digest check → (path, lineno, reason, digest).

    The credential VALUE is never returned (nor printed): only the digest
    that matched the pin. BOTH enumerations are in scope — a pinned
    credential in the ephemeral tree is caught (design §6.2).
    """
    return list(tree_scan(repo_root).pinned_hits)


def scan_tracked_tree_for_pinned_credentials(repo_root: Path) -> list[tuple[str, int, str, str]]:
    """I4 — the tracked-only pinned-digest check (the pre-merge gate)."""
    return list(scan_tracked_tree(repo_root).pinned_hits)


# ===========================================================================
