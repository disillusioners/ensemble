"""Database tools for external database connection management and querying.

This module is the **tool-layer** integration point of the Database Tool
Category feature. It connects Phase 1 (:class:`DbConnectionRepository`,
the CRUD registry) and Phase 2 (:class:`ConnectionPoolManager`, the
singleton asyncpg pool owner) into agent-usable LangChain tools
registered under the ``"db"`` category.

Architecture boundaries (do not cross):

* **Encryption / decryption boundary** — the tool layer encrypts the
  password at registration time (N1) and the pool manager decrypts at
  pool-creation time. The repository stores opaque strings only.
* **Factory boundary** — :func:`create_db_tools` receives the shared
  repository and pool manager as parameters (C3, D5). It does **not**
  instantiate its own ``CredentialManager``, ``DbConnectionRepository``,
  or ``ConnectionPoolManager``. This prevents pool proliferation across
  instances.
* **SELECT-only enforcement** — :func:`_validate_select_only` is a
  defense-in-depth guard, not a security boundary. ONE literal-aware
  scan (:func:`_scan_sql`) blanks string-literal and comment content
  before every check, so keywords inside string values (e.g. ``WHERE
  msg LIKE '%INTO%'``) do not produce false positives AND a ``--``
  inside a literal cannot open a phantom comment that hides the rest
  of the statement. The scan fails CLOSED on an unterminated literal
  or block comment.
* **Error sanitization** — every tool catches exceptions and returns an
  error string instead of raising (N9). The pool manager's
  ``_sanitize_error`` strips credentials from any messages that bubble
  out of asyncpg. N9's class-name-only rule has ONE deliberate
  exception: the table/function denylist refusal and the fail-closed
  scan refusal (``query refused: ...``) name the refused object or the
  cause, because their messages carry no user-supplied SQL text and the
  agent must know what it may not read (or why the query was
  unparsable).

Tool functions created by this module:

* ``db_conn_add`` — Register a named connection (encrypts the password).
* ``db_conn_delete`` — Remove a connection and dispose its pool.
* ``db_conn_list`` — List all connections without secrets.
* ``db_conn_test`` — Test a connection via ``SELECT 1``.
* ``db_postgres_dml_select`` — Run a read query with a SELECT guard.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import IntegrityError

from daemon.services.db_sql_utils import (
    DEFAULT_MAX_ROWS,
    DEFAULT_QUERY_TIMEOUT,
)

from ._schema_registry import tool
from ._tool_registry import register_tool_category

if TYPE_CHECKING:
    from daemon.manager import InstanceManager
    from daemon.repositories.db_connection.repository import DbConnectionRepository
    from daemon.services.db_pool_manager import ConnectionPoolManager
    from daemon.sources.credentials import CredentialManager


logger = logging.getLogger(__name__)


CATEGORY_NAME = "Database"
CATEGORY_DOC = """\
Manage external database connections and run queries.

**Connection Management:**
- `db_conn_add` — Register a named database connection
- `db_conn_delete` — Remove a connection and dispose its pool
- `db_conn_list` — List all saved connections
- `db_conn_test` — Test that a connection works

**Query Execution:**
- `db_postgres_dml_select` — Run a SELECT query (read-only)
"""


# Forbidden SQL keywords (defense-in-depth, not a security boundary).
# ``INTO`` is included to block ``SELECT ... INTO`` which creates a table
# (C1). The remaining keywords are DML/DDL/admin operations that an
# agent-facing read tool must never execute.
#
# ``REPLACE`` is dual-natured and is NOT scanned by the generic loop below:
# the ``REPLACE INTO`` *statement* (MySQL/SQLite DML) is forbidden, but
# ``replace(string, from, to)`` is a standard read-only scalar function —
# a valid ``SELECT replace(name, 'a', 'b') FROM t`` must not be rejected.
# _REPLACE_STATEMENT_RE below matches only the statement form.
_FORBIDDEN_KEYWORDS: frozenset[str] = frozenset({
    "INSERT", "INTO", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE",
    "TRUNCATE", "GRANT", "REVOKE", "MERGE", "REPLACE", "CALL",
    "EXEC", "EXECUTE", "VACUUM", "REINDEX", "REFRESH",
})

# Statement-form ``REPLACE``: the keyword NOT immediately followed by the
# open paren of a function call. ``REPLACE INTO t ...`` and a bare trailing
# ``REPLACE`` still match; ``replace(x, 'a', 'b')`` (optionally with
# whitespace before the paren) does not. A bare ``REPLACE (`` is not valid
# statement syntax, so allowing it through is safe — the trust boundary is
# the database account, not this guard.
_REPLACE_STATEMENT_RE = re.compile(r"\bREPLACE\b(?!\s*\()", re.IGNORECASE)


# Pre-compiled regexes for the SELECT-only guard. Imported from
# :mod:`daemon.services.db_sql_utils` (single source of truth shared
# with :mod:`daemon.services.db_pool_manager`).


class DenylistedTableError(ValueError):
    """A query references a denylisted table or indirect-read SQL function.

    Subclass of :class:`ValueError` so every existing ``except
    ValueError`` call site of :func:`_validate_select_only` keeps
    catching it and returns its structured error string unchanged.
    """


# Table-level denylist for the shared SELECT guard. These relations are
# NOT reachable through the agent-facing SQL read surface. The sanctioned
# read path for infrastructure data is the separate ``infra`` tool
# category (repository-backed), which does not go through this guard.
DENYLISTED_TABLES: frozenset[str] = frozenset({"infra_assets"})

# SQL read functions that can read a table indirectly (the table name is
# passed as a STRING argument, so the table-token scan above cannot see
# it). The name list is documentation of the known members; the scan
# below matches each family STEM plus a ``\w*`` suffix, so an unknown
# future member is refused too (fail closed).
DENYLISTED_SQL_READ_FUNCTIONS: frozenset[str] = frozenset({
    # XML-export family (query_to_xml* runs an arbitrary query string).
    "query_to_xml",
    "query_to_xmlschema",
    "query_to_xml_and_xmlschema",
    "table_to_xml",
    "table_to_xmlschema",
    "table_to_xml_and_xmlschema",
    # dblink family (a remote query string is executed server-side).
    "dblink",
    "dblink_exec",
    "dblink_connect",
    "dblink_connect_u",
    "dblink_disconnect",
    "dblink_open",
    "dblink_fetch",
    "dblink_close",
    "dblink_get_result",
    "dblink_get_connections",
    "dblink_cancel_query",
    "dblink_error_message",
    "dblink_get_notify",
    "dblink_get_pkey",
    "dblink_build_sql_insert",
    "dblink_build_sql_delete",
    "dblink_build_sql_update",
})

# Family stems scanned with a ``\w*`` suffix. Every name in
# ``DENYLISTED_SQL_READ_FUNCTIONS`` begins with one of these stems.
# The scan is ``\b({stem})\w*\b``: a WORD-BOUNDARY stem plus any word
# suffix. So ``dblink_exec`` IS refused (a listed family member), and an
# unknown future ``dblink_some_member`` is refused too (fail closed) --
# but ``my_dblink_helper`` is NOT refused: the ``dblink`` inside it has
# no word boundary before it (``_`` is a word character). Consequence
# (accepted, fail closed): a COLUMN literally named ``dblink_url`` is
# refused too — a false refusal is preferable to missing an indirect
# read.
_DENYLISTED_FUNCTION_STEMS: tuple[str, ...] = (
    "dblink",
    "query_to_xml",
    "table_to_xml",
)

# Explicit, named exemption list for the table denylist. EMPTY by default
# = fail closed: every caller enforces the denylist.
#
# Census (2026-12-22, commission wi-25d0d3c5): NO legitimate agent-facing
# reader of ``infra_assets`` exists through the SQL surface — no
# tools_note / skill / runbook / skill-bank mention. The sanctioned infra
# read path is the separate ``infra`` category (repository-backed).
# File census of the ``infra_assets`` token: 28 files at the cut base
# ``dbd3b64a9``, 33 at the tip (the +5 are this lane's own guard, pins,
# pack and planning docs) — of those, ZERO are agent-facing SQL readers.
# Add an agent id here ONLY together with a comment naming the documented
# reader (tool note / skill / runbook) that needs it.
TABLE_DENYLIST_EXEMPT_AGENTS: frozenset[str] = frozenset()


class SQLScanError(ValueError):
    """The SQL scan could not classify the text: it ended inside a string
    literal or a block comment.

    Fail CLOSED: an unterminated literal/comment means the guard cannot
    know which text is code and which is data, so it refuses instead of
    guessing. Subclass of :class:`ValueError` so every existing
    ``except ValueError`` call site keeps catching it.
    """


# Scan states of :func:`_scan_sql` (the one literal-aware pass).
_NORMAL = "normal"
_IN_LITERAL = "in_literal"
_IN_LINE_COMMENT = "in_line_comment"
_IN_BLOCK_COMMENT = "in_block_comment"


def _scan_sql(query: str) -> str:
    """Scan SQL text ONCE, literal-aware, and blank the non-code content.

    Replaces the former sequence of three literal-BLIND regex passes
    (comments first, then string literals). That order was a proved
    bypass: a ``--`` INSIDE a literal opened a "comment" that erased the
    rest of the line, INCLUDING a real table reference, while PostgreSQL
    lexes the RAW query correctly (``SELECT '--' AS c, attributes FROM
    infra_assets`` was allowed and returned the credential table).

    The scanner walks the text once, tracking one state:

    * ``NORMAL``: ``'`` → emit ``'``, enter ``IN_LITERAL``; ``--`` → emit
      ``--``, enter ``IN_LINE_COMMENT``; ``/*`` → emit ``/*``, enter
      ``IN_BLOCK_COMMENT``; ``"`` / ``[`` / ``]`` → emit one SPACE
      (identifier quoting is a boundary, not content); anything else →
      emit as-is.
    * ``IN_LITERAL``: ``''`` → emit ``''`` (escaped quote, stay);
      ``'`` → emit ``'``, back to ``NORMAL``; anything else → emit ONE
      SPACE (literal CONTENT is blanked, the quotes are kept).
    * ``IN_LINE_COMMENT``: ``\\n`` → emit ``\\n``, back to ``NORMAL``;
      anything else → ONE SPACE.
    * ``IN_BLOCK_COMMENT``: ``*/`` → emit ``*/``, back to ``NORMAL``;
      anything else → ONE SPACE.

    The result is then case-folded (lower) and whitespace runs are
    collapsed to one space, so word-boundary matching has stable
    boundaries.

    Args:
        query: The raw SQL text.

    Returns:
        The scanned, folded text: code visible, literal/comment content
        blanked, boundaries stable.

    Raises:
        SQLScanError: If the scan ends ``IN_LITERAL`` (unterminated
            string literal) or ``IN_BLOCK_COMMENT`` (unterminated block
            comment). A line comment needs no terminator (end of text
            closes it). Never allows on an unfinished scan.
    """
    out: list[str] = []
    state = _NORMAL
    i = 0
    n = len(query)
    while i < n:
        ch = query[i]
        nxt = query[i + 1] if i + 1 < n else ""

        if state == _NORMAL:
            if ch == "'":
                out.append("'")
                state = _IN_LITERAL
                i += 1
            elif ch == "-" and nxt == "-":
                out.append("--")
                state = _IN_LINE_COMMENT
                i += 2
            elif ch == "/" and nxt == "*":
                out.append("/*")
                state = _IN_BLOCK_COMMENT
                i += 2
            elif ch in ('"', "[", "]"):
                out.append(" ")
                i += 1
            else:
                out.append(ch)
                i += 1
        elif state == _IN_LITERAL:
            if ch == "'" and nxt == "'":
                out.append("''")
                i += 2
            elif ch == "'":
                out.append("'")
                state = _NORMAL
                i += 1
            else:
                out.append(" ")
                i += 1
        elif state == _IN_LINE_COMMENT:
            if ch == "\n":
                out.append("\n")
                state = _NORMAL
            else:
                out.append(" ")
            i += 1
        else:  # _IN_BLOCK_COMMENT
            if ch == "*" and nxt == "/":
                out.append("*/")
                state = _NORMAL
                i += 2
            else:
                out.append(" ")
                i += 1

    if state == _IN_LITERAL:
        raise SQLScanError(
            "unterminated string literal: the query ended inside a "
            "single-quoted literal"
        )
    if state == _IN_BLOCK_COMMENT:
        raise SQLScanError(
            "unterminated block comment: the query ended inside a /* */ "
            "comment"
        )

    return re.sub(r"\s+", " ", "".join(out).lower())


def _normalize_for_identifier_scan(query: str) -> str:
    """Normalize SQL text for the identifier-level denylist scan.

    The denylist scan's own view of the query: the shared literal-aware
    :func:`_scan_sql` output. Kept as a named seam so the pins can
    counter-mutate the normalizer independently of the guard's checks
    1–6 (which call :func:`_scan_sql` directly).

    Args:
        query: The raw SQL text.

    Returns:
        The scanned text for word-boundary matching.

    Raises:
        SQLScanError: If the scan cannot classify the text (unterminated
            literal / block comment) — fail closed.
    """
    return _scan_sql(query)


def _validate_select_only(
    query: str, *, enforce_table_denylist: bool = True
) -> None:
    """Validate that a SQL query is SELECT-only.

    Defense-in-depth guard. Not a complete SQL parser — it cannot catch
    every possible DML/DDL construct (e.g. exotic Postgres extensions
    or PL/pgSQL blocks). The trust boundary is the user account the
    connection authenticates as, not this guard.

    Checks (in order):

    1. Scan the query ONCE with :func:`_scan_sql` (literal-aware): string
       literal CONTENT and comment CONTENT are blanked, the quoting and
       delimiter characters are kept. This is what makes both the
       keyword checks and the denylist scan literal-safe: a ``--``
       inside a literal cannot open a phantom comment (the former
       regex order stripped comments BEFORE literals, a proved bypass),
       and a semicolon or keyword inside a string value is invisible
       (N4: ``WHERE msg LIKE '%INTO%'``). The scan FAILS CLOSED
       (:class:`SQLScanError`) on an unterminated literal or block
       comment.
    2. Strip trailing semicolons / surrounding whitespace.
    3. First keyword must be ``SELECT`` or ``WITH`` (for CTEs).
    4. Reject any remaining semicolons in the scanned text — this
       blocks multi-statement queries such as ``SELECT 1; SELECT 2`` or
       ``SELECT 1; DROP TABLE x``. Because literal content is blanked,
       a semicolon inside a string value (``WHERE x = ';'``) is not
       treated as a statement separator, while a semicolon AFTER a
       closed literal is visible.
    5. Scan the SAME text for forbidden DML/DDL keywords using
       word-boundary, case-insensitive matching. The dual-natured
       ``REPLACE`` is matched only in its statement form (``REPLACE
       INTO``) — the read-only ``replace(s, from, to)`` scalar function
       is allowed.
    6. Table-level denylist (when ``enforce_table_denylist``): refuse
       any identifier-boundary reference to a table in
       :data:`DENYLISTED_TABLES` or to an indirect-read SQL function
       family (:data:`DENYLISTED_SQL_READ_FUNCTIONS`), raising
       :class:`DenylistedTableError` naming the table/function. This
       check is NAME-BASED: it cannot see through a VIEW over the table
       (a view is a different identifier) and it does not resolve
       schemas or aliases.

    Args:
        query: The SQL query text to validate.
        enforce_table_denylist: Apply check 6. Defaults to ``True`` so a
            caller that passes nothing is refused (fail closed). Only
            agent ids in :data:`TABLE_DENYLIST_EXEMPT_AGENTS` skip it.

    Raises:
        SQLScanError: (a ``ValueError``) If the query ends inside a
            string literal or block comment — the guard refuses rather
            than guessing which text is data.
        ValueError: If the query is empty, does not start with
            ``SELECT``/``WITH``, contains multiple statements, or
            contains a forbidden keyword.
        DenylistedTableError: (a ``ValueError``) If the query references
            a denylisted table or indirect-read SQL function.
    """
    if not query or not query.strip():
        raise ValueError("Query cannot be empty")

    # 1: ONE literal-aware scan. Raises SQLScanError (fail closed) on an
    # unterminated literal / block comment. The comment markers it emits
    # delimit what was blanked; a marker is whitespace to PostgreSQL, so
    # replacing each marker with ONE SPACE is boundary-faithful and keeps
    # ``SELECT 1; -- note`` (trailing semicolon + comment) tolerated.
    scanned = re.sub(r"--|/\*|\*/", " ", _scan_sql(query))

    # 2: Strip trailing semicolons and surrounding whitespace.
    cleaned = scanned.strip().rstrip(";").strip()

    if not cleaned:
        raise ValueError("Query is empty after stripping comments")

    # 3: First non-whitespace token must be SELECT or WITH.
    first_word = cleaned.split()[0].upper()
    if first_word not in ("SELECT", "WITH"):
        raise ValueError(
            f"Only SELECT queries are allowed. "
            f"Query starts with '{first_word}'."
        )

    # 4: Block multi-statement queries (defense-in-depth). Runs on the
    # scanned text: a semicolon inside a string literal was blanked, but
    # a semicolon AFTER a closed literal (``SELECT '--' ; DROP TABLE x``)
    # is visible.
    if ";" in cleaned:
        raise ValueError(
            "Multiple statements are not allowed. "
            "Submit one statement at a time."
        )

    # 5: Word-boundary scan for forbidden keywords on the SAME text.
    for keyword in _FORBIDDEN_KEYWORDS:
        if keyword == "REPLACE":
            # Special-cased: statement form only (see _REPLACE_STATEMENT_RE
            # above) so the read-only ``replace(s, from, to)`` scalar
            # function in a SELECT is not falsely rejected.
            if _REPLACE_STATEMENT_RE.search(cleaned):
                raise ValueError(
                    "Forbidden keyword 'REPLACE' detected. "
                    "Only SELECT queries are allowed."
                )
            continue
        if re.search(rf"\b{keyword}\b", cleaned, re.IGNORECASE):
            raise ValueError(
                f"Forbidden keyword '{keyword}' detected. "
                f"Only SELECT queries are allowed."
            )

    # 6: Table-level denylist (identifier scan on normalized text).
    # Runs AFTER the keyword checks so a DML/DDL query keeps its
    # existing error message; this step only narrows what a SELECT may
    # read. NAME-BASED (see docstring): a VIEW over the table is a
    # different identifier and is not caught here.
    if enforce_table_denylist:
        normalized = _normalize_for_identifier_scan(query)
        for table in DENYLISTED_TABLES:
            if re.search(rf"\b{re.escape(table)}\b", normalized):
                raise DenylistedTableError(
                    f"table '{table}' is denylisted for this agent"
                )
        for stem in _DENYLISTED_FUNCTION_STEMS:
            match = re.search(rf"\b({stem})\w*\b", normalized)
            if match:
                raise DenylistedTableError(
                    f"SQL function '{match.group(0)}' is denylisted for this "
                    f"agent: it can read a denylisted table indirectly"
                )


def _format_conn_row(row: dict[str, Any]) -> str:
    """Format a single public-dict connection row as a markdown table row.

    Args:
        row: The output of ``DbConnectionConfig.to_public_dict()``.

    Returns:
        A ``| col1 | col2 | ... |`` line.
    """
    cells = [
        str(row.get("connection_name", "")),
        str(row.get("db_type", "")),
        str(row.get("host", "")),
        "" if row.get("port") is None else str(row.get("port")),
        str(row.get("database") or ""),
        str(row.get("username") or ""),
        "yes" if row.get("has_password") else "no",
        str(row.get("ssl_mode", "")),
    ]
    return "| " + " | ".join(cells) + " |"


def create_db_tools(
    manager: "InstanceManager",
    current_instance_id: str,
    repository: "DbConnectionRepository",
    pool_manager: "ConnectionPoolManager",
    agent_id: str = "",
) -> list:
    """Create database tools with injected shared services.

    The factory receives the shared ``DbConnectionRepository`` and
    :class:`ConnectionPoolManager` from the :class:`InstanceManager`
    (C3, D5). It does **not** instantiate its own
    ``CredentialManager``, ``DbConnectionRepository``, or
    ``ConnectionPoolManager`` — those are constructed once at the
    manager level and passed in. This prevents pool proliferation
    across instances (C3) and keeps the Fernet key handle shared.

    The factory also pulls :class:`CredentialManager` from the manager
    (``manager.credential_manager``) for the ``db_conn_add`` tool's
    N1 encryption step. The pool manager already holds a private
    reference to the same credential manager for pool creation.

    Args:
        manager: The :class:`InstanceManager` instance. Used for its
            ``credential_manager`` property (N1/D8: injected from
            ``app.state``).
        current_instance_id: The current instance ID. Accepted for
            parity with other factories but unused by these tools
            (the pool manager and repository are process-level).
        repository: Shared :class:`DbConnectionRepository` from
            ``manager.db_connection_repository``.
        pool_manager: Shared :class:`ConnectionPoolManager` from
            ``manager.db_pool_manager``.
        agent_id: Caller agent id. Used ONLY to consult
            :data:`TABLE_DENYLIST_EXEMPT_AGENTS` (empty by default =
            fail closed, every caller enforces the table denylist).
            Keyword-compatible with existing callers/tests.

    Returns:
        A list of 5 tool functions:
        ``[db_conn_add, db_conn_delete, db_conn_list, db_conn_test,
        db_postgres_dml_select]``.
    """
    # N1: pull the shared credential manager from the manager for
    # in-tool encryption. The pool manager holds a private reference
    # to the same object for decryption, so they are guaranteed to
    # use the same Fernet key.
    credential_manager: "CredentialManager" = manager.credential_manager

    @register_tool_category("db")
    @tool
    async def db_conn_add(
        connection_name: str,
        db_type: str,
        host: str,
        port: int | None = None,
        database: str | None = None,
        username: str | None = None,
        password: str | None = None,
        ssl_mode: str = "prefer",
    ) -> str:
        """Register a named database connection. Passwords are encrypted at the tool layer. Use tool_help("db_conn_add") for details."""
        try:
            # F1: refuse to register a connection with a password when
            # Fernet encryption is not configured. Storing plaintext
            # credentials defeats the whole point of the encrypted column.
            credentials: str | None = None
            if password:
                if not credential_manager.is_encryption_available():
                    return (
                        "ERROR: Credential encryption is not configured. "
                        "Set SYSTEM_ENCRYPTION_KEY and install the cryptography "
                        "package before registering connections with passwords. "
                        "(The deprecated SOURCE_CREDENTIAL_KEY is still honored as a fallback.)"
                    )
                # N1: Encrypt the password HERE in the tool before it ever
                # touches the repository. The repository receives an opaque
                # encrypted string and never sees the plaintext.
                credentials = credential_manager.encrypt({"password": password})

            # Normalize db_type to the canonical "postgres" value accepted
            # by the pool manager. Handles common aliases.
            _DB_TYPE_ALIASES: dict[str, str] = {
                "postgresql": "postgres",
                "postgre": "postgres",
                "pg": "postgres",
            }
            db_type = _DB_TYPE_ALIASES.get(db_type, db_type)

            config = repository.create(
                connection_name=connection_name,
                db_type=db_type,
                host=host,
                port=port,
                database=database,
                username=username,
                credentials=credentials,
                ssl_mode=ssl_mode,
            )

            # Confirmation message NEVER includes the password. The
            # ``has_password`` flag tells the caller whether a credential
            # was registered without leaking its value.
            return (
                f"Created db connection: name={config.connection_name}, "
                f"db_type={config.db_type}, host={config.host}, "
                f"has_password={config.credentials is not None}."
            )
        except IntegrityError:
            # F2: the SQLAlchemy IntegrityError message includes the bound
            # parameters, which would expose the plaintext password in the
            # tool output. Replace it with a fixed, safe message.
            logger.warning("db_conn_add duplicate connection_name '%s'", connection_name)
            return f"ERROR: A db connection named '{connection_name}' already exists."
        except Exception as exc:
            # N9: catch all exceptions and return an error string. The
            # plaintext password must not appear in any error message —
            # asyncpg / SQLAlchemy error text generally does not include
            # tool input, but the explicit omission is documented in the
            # constraint. Use only the exception class name — bound
            # parameters can leak credentials via str(exc). The full
            # exception is logged (for operators) with the connection
            # name so the trail stays in the daemon logs, never in the
            # agent-visible return value.
            logger.warning(
                "db_conn_add failed for '%s': %s", connection_name, exc
            )
            return (
                f"ERROR: Failed to add db connection '{connection_name}' "
                f"({type(exc).__name__})."
            )

    db_conn_add._full_doc_ = """Register a named database connection.

The password (if supplied) is encrypted at the tool layer via the
shared CredentialManager before the row is persisted. The repository
stores an opaque encrypted string and never sees the plaintext.

Args:
    connection_name: Unique name for the connection (e.g.
        "analytics_warehouse"). Re-using an existing name raises.
    db_type: Database driver type. Currently only "postgres" is
        supported by the pool manager.
    host: Database host.
    port: Optional database port (default 5432 for postgres).
    database: Optional database / schema name.
    username: Optional database username.
    password: Optional database password. Encrypted before storage.
    ssl_mode: SSL mode string. Defaults to "prefer".

Returns:
    Confirmation string with connection metadata. The password is
    NEVER included in the response.
"""

    @register_tool_category("db")
    @tool
    async def db_conn_delete(connection_name: str) -> str:
        """Delete a connection and dispose its pool. Use tool_help("db_conn_delete") for details."""
        try:
            deleted = repository.delete(connection_name)
            # Dispose the pool even if the repository delete returned
            # False (no row): if a pool somehow lingers for a stale
            # config row, dispose is idempotent and safe.
            await pool_manager.dispose(connection_name)
            if not deleted:
                return (
                    f"No db connection named '{connection_name}' to delete. "
                    f"Pool dispose attempted (no-op if not present)."
                )
            return f"Deleted db connection: {connection_name} (pool disposed)."
        except Exception as exc:
            # N9: log the full exception for operators, but return only
            # the class name to the agent. ``str(exc)`` is unsafe here
            # because asyncpg / SQLAlchemy error text can occasionally
            # echo connection parameters that include a password.
            logger.warning(
                "db_conn_delete failed for '%s': %s", connection_name, exc
            )
            return (
                f"ERROR: Failed to delete db connection '{connection_name}' "
                f"({type(exc).__name__})."
            )

    db_conn_delete._full_doc_ = """Delete a named database connection and dispose its pool.

The repository row is removed first, then the connection pool (if
any) is closed via ``pool_manager.dispose``. ``dispose`` is
idempotent — calling it on an unknown name is a no-op.

Args:
    connection_name: The unique name of the connection to remove.

Returns:
    Confirmation string. If no row existed, the message says so
    and reports that the pool dispose was a no-op.
"""

    @register_tool_category("db")
    @tool
    async def db_conn_list() -> str:
        """List all saved database connections. Secrets are omitted. Use tool_help("db_conn_list") for details."""
        try:
            rows = repository.list_public()
            if not rows:
                return "No db connections registered. Use db_conn_add to create one."

            # Render as a markdown-style table. Columns: name, type,
            # host, port, database, username, has_password, ssl_mode.
            header = (
                "| connection_name | db_type | host | port | database | "
                "username | has_password | ssl_mode |"
            )
            divider = "|---|---|---|---|---|---|---|---|"
            lines = [
                f"Registered db connections ({len(rows)}):",
                "",
                header,
                divider,
            ]
            for row in rows:
                lines.append(_format_conn_row(row))
            return "\n".join(lines)
        except Exception as exc:
            # N9: log the full exception for operators; return only the
            # class name to the agent. The list path is read-only, so
            # credential leakage is unlikely, but the convention is
            # applied uniformly across the 5 tools.
            logger.warning("db_conn_list failed: %s", exc)
            return (
                f"ERROR: Failed to list db connections "
                f"({type(exc).__name__})."
            )

    db_conn_list._full_doc_ = """List all registered database connections.

The result is rendered as a markdown table. The ``credentials`` field
is never included — only the boolean ``has_password`` flag is shown
to indicate whether a password is set.

Returns:
    A markdown table with one row per connection. If no connections
    are registered, returns a guidance message.
"""

    @register_tool_category("db")
    @tool
    async def db_conn_test(connection_name: str) -> str:
        """Test a database connection. Use tool_help("db_conn_test") for details."""
        try:
            # test_connection is non-throwing — it always returns a dict.
            # The pool manager sanitizes the message before returning it
            # (defense-in-depth against credential leaks from asyncpg /
            # libpq error text).
            result = await pool_manager.test_connection(connection_name)
            success = result.get("success", False)
            message = result.get("message", "no message returned")
            if success:
                return f"OK: {message}"
            return f"FAIL: {message}"
        except Exception as exc:
            # N9: catch any unexpected exception (e.g. ValueError for
            # unknown connection name) and return an error string. The
            # pool manager's own message for the unknown-name case is
            # "Connection '...' not found", so this branch should be
            # rare in practice. Log the full exception for operators;
            # return only the class name to the agent.
            logger.warning(
                "db_conn_test failed for '%s': %s", connection_name, exc
            )
            return (
                f"ERROR: Failed to test db connection '{connection_name}' "
                f"({type(exc).__name__})."
            )

    db_conn_test._full_doc_ = """Test a database connection by running ``SELECT 1``.

The pool manager runs the probe and returns a structured
``{success, message}`` dict. The tool renders the message as either
``OK: ...`` or ``FAIL: ...`` and the message has been sanitized to
strip any credentials that may have leaked from asyncpg / libpq.

Args:
    connection_name: The name of the connection to test.

Returns:
    A status string starting with ``OK:`` or ``FAIL:``. Never raises.
"""

    @register_tool_category("db")
    @tool
    async def db_postgres_dml_select(
        connection_name: str,
        query: str,
        timeout: int = DEFAULT_QUERY_TIMEOUT,
        max_rows: int = DEFAULT_MAX_ROWS,
    ) -> str:
        """Run a read-only SELECT query against a PostgreSQL connection. Use tool_help("db_postgres_dml_select") for details."""
        try:
            # SELECT-only guard runs BEFORE any network I/O so that a
            # forbidden query never reaches the database. The table
            # denylist is enforced unless this agent is explicitly
            # exempt (TABLE_DENYLIST_EXEMPT_AGENTS is empty by default).
            _validate_select_only(
                query,
                enforce_table_denylist=(
                    agent_id not in TABLE_DENYLIST_EXEMPT_AGENTS
                ),
            )
        except (DenylistedTableError, SQLScanError) as exc:
            # F6 front-door exception to N9: this refusal NAMES the
            # object it refused (denylist) or the cause (an unparsable
            # query). N9 returns the exception class name only because
            # error text can echo credentials or bound parameters; here
            # the message carries no user-supplied SQL text at all (the
            # table name is a static denylist constant, the function name
            # is matched from the fixed stem family, the scan cause is a
            # fixed phrase), and a bare class name leaves the agent
            # unable to tell WHAT it may not read or WHY the query could
            # not be parsed. ``logger.warning`` keeps the operator trail.
            logger.warning(
                "db_postgres_dml_select guard rejected query on '%s': %s",
                connection_name,
                exc,
            )
            return f"query refused: {exc}"
        except ValueError as exc:
            # N9: every other guard refusal (forbidden keyword,
            # multi-statement) keeps the class-name-only shape. The
            # scan's fail-closed cause and the denylist object were
            # already handled above.
            logger.warning(
                "db_postgres_dml_select guard rejected query on '%s': %s",
                connection_name,
                exc,
            )
            return f"ERROR: {type(exc).__name__} (see daemon log for details)."

        try:
            result = await pool_manager.execute_select(
                connection_name=connection_name,
                query=query,
                timeout=timeout,
                max_rows=max_rows,
            )
        except Exception as exc:
            # N9: any exception from the pool manager (unknown name,
            # non-postgres db_type, pool creation failure, query
            # timeout, server error) is caught here and rendered as
            # an error string. The pool manager's message is already
            # sanitized, but we add a prefix so the agent knows the
            # tool layer observed the failure. Log the full exception
            # for operators; return only the class name to the agent.
            logger.warning(
                "db_postgres_dml_select failed on '%s': %s",
                connection_name,
                exc,
            )
            return (
                f"ERROR: Query failed on '{connection_name}' "
                f"({type(exc).__name__})."
            )

        columns: list[str] = result.get("columns", []) or []
        rows: list[dict[str, Any]] = result.get("rows", []) or []
        row_count: int = int(result.get("row_count", len(rows)))
        truncated: bool = bool(result.get("truncated", False))

        # Empty result set — still a success, but the table format
        # below would be a divider row on its own. Return a friendlier
        # message instead.
        if row_count == 0:
            return (
                f"Query executed successfully on '{connection_name}'. "
                f"No rows returned."
            )

        # Markdown table: column widths are sized to the longer of
        # the header text or the longest cell value in that column.
        # ``str(...)`` is used so non-string values (int, decimal,
        # datetime) coerce cleanly. None renders as the empty string
        # to avoid the literal "None" leaking into agent output.
        widths: list[int] = [len(col) for col in columns]
        str_rows: list[list[str]] = []
        for row in rows:
            cells = ["" if row.get(col) is None else str(row.get(col)) for col in columns]
            str_rows.append(cells)
            for i, cell in enumerate(cells):
                if len(cell) > widths[i]:
                    widths[i] = len(cell)

        def _render(cells: list[str]) -> str:
            return "| " + " | ".join(c.ljust(widths[i]) for i, c in enumerate(cells)) + " |"

        header_line = _render(columns)
        divider = "| " + " | ".join("-" * w for w in widths) + " |"
        body_lines = [_render(cells) for cells in str_rows]

        lines = [
            f"Query executed successfully on '{connection_name}'.",
            "",
            header_line,
            divider,
            *body_lines,
        ]

        if truncated:
            # ``row_count`` here is the number of rows in the truncated
            # result. ``max_rows + 1`` is what the pool manager fetched
            # before slicing, but a more useful hint is the configured
            # cap. The wording mirrors the plan's example output.
            lines.append("")
            lines.append(
                f"Rows: {row_count} (TRUNCATED — use the max_rows parameter to "
                f"increase the limit above the current {max_rows})."
            )
        else:
            lines.append("")
            lines.append(f"Rows: {row_count}")

        return "\n".join(lines)

    db_postgres_dml_select._full_doc_ = """Run a read-only SELECT query against a registered PostgreSQL connection.

The query is first passed through a SELECT-only guard that strips
comments and string literals, then checks for forbidden DML/DDL
keywords, then refuses any reference to a denylisted table (or to an
SQL function that could read one indirectly). Allowed queries are
dispatched through the shared :class:`ConnectionPoolManager` which
fetches rows as dicts and truncates to ``max_rows``.

Args:
    connection_name: Name of a connection registered via ``db_conn_add``.
    query: A SQL query. Must start with ``SELECT`` or ``WITH`` (CTE).
        DML/DDL keywords (``INSERT``, ``UPDATE``, ``DELETE``, ``DROP``,
        ``CREATE``, ``SELECT ... INTO``, etc.) are rejected before the
        query is sent to the database, as are denylisted tables and
        indirect-read functions.
    timeout: Maximum wall-clock seconds to wait for the query
        (default 30).
    max_rows: Maximum number of rows to return (default 1000). The
        underlying fetch is bounded to ``max_rows + 1`` rows so the
        truncation flag is reliable.

Returns:
    A markdown table of the result set, prefixed with a status line
    and followed by a row-count summary. Returns an ``ERROR: ...``
    string if the query is rejected by the guard, the connection is
    unknown / not postgres, the pool cannot be created, or the
    server reports an error. Never raises.
"""

    return [
        db_conn_add,
        db_conn_delete,
        db_conn_list,
        db_conn_test,
        db_postgres_dml_select,
    ]
