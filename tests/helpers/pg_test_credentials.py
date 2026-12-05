"""The canonical PostgreSQL TEST credential helper (the repo-wide contract).

ONE helper for every PostgreSQL test lane in this repo.  The password is
read from the ENVIRONMENT (``PG_TEST_PASSWORD``) and there is NO
committed default: a scratch-database password used to be committed in
several test helpers, which turned a local test credential into a
tracked secret.  No credential VALUE changed — only the committed COPY
of it is gone.

THE CONTRACT (other lanes code against exactly this surface):

* :data:`PG_TEST_PASSWORD_ENV` — the env var name (``PG_TEST_PASSWORD``).
* :func:`pg_test_password` — the password, or ``RuntimeError`` when the
  env var is unset/empty.
* :func:`pg_test_dsn` — a DSN built from the ``PG_TEST_*`` env vars.
* :func:`redact_pg_dsn` — a DSN with its password component masked, for
  every message that has to PRINT a DSN (a skip reason, a warning, a
  log line): the operator's real password must never reach CI output.

THE ERROR MESSAGE is a single string, shared with the shell twin
(``tests/helpers/pg_test_credentials.sh``) — the two MUST stay
byte-identical, so the shell helper can be sourced by a pack that never
runs Python:

    PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs
    (export the password for PG_TEST_USER; the SQLite legs run without it)

A missing password is a CONFIG refusal, never a silent fallback: the
message is raised, never swallowed into a skip.

IMPORT SHAPES (the two proven cross-tree mechanisms — do NOT invent a
third):

* under ``tests/**``::

      from tests.helpers.pg_test_credentials import pg_test_password

  every ``tests/`` subdir is a package, so the repo root lands on
  ``sys.path`` under pytest;
* under ``test/**`` (and standalone scripts): put the REPO ROOT on
  ``sys.path`` FIRST, then the same import.
"""

from __future__ import annotations

import os
from urllib.parse import quote

#: The env var that carries the PostgreSQL test password.
PG_TEST_PASSWORD_ENV = "PG_TEST_PASSWORD"

#: The env var names the DSN is built from (the rest of the ``PG_TEST_*``
#: family — same names the lanes already used).
PG_TEST_HOST_ENV = "PG_TEST_HOST"
PG_TEST_PORT_ENV = "PG_TEST_PORT"
PG_TEST_USER_ENV = "PG_TEST_USER"
PG_TEST_DB_ENV = "PG_TEST_DB"

#: The defaults — the LOCAL test server's coordinates (the
#: ``docker-compose.test.yml`` scratch database).
PG_TEST_HOST_DEFAULT = "localhost"
PG_TEST_PORT_DEFAULT = "5432"
PG_TEST_USER_DEFAULT = "ensemble"
PG_TEST_DB_DEFAULT = "ensemble_test"

#: THE error message — one string, at every site, Python AND shell.
#: Keep it byte-identical to ``tests/helpers/pg_test_credentials.sh``.
PG_TEST_PASSWORD_MISSING_MESSAGE = (
    "PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs "
    "(export the password for PG_TEST_USER; the SQLite legs run without it)"
)

#: The masked form a PASSWORD component is rendered as when a DSN has to
#: be printed (a skip reason, a log line, a warning).  The sweep's
#: convention: the placeholder names the env var that supplies the value,
#: so the message stays diagnostic without carrying the secret.
PG_TEST_PASSWORD_MASK = "<PG_TEST_PASSWORD>"


def pg_test_password() -> str:
    """Return the PG test password from the environment.

    Raises ``RuntimeError`` when the environment variable is unset or
    empty — the canonical message (see
    :data:`PG_TEST_PASSWORD_MISSING_MESSAGE`).  There is NO fallback
    value: a committed default is what this helper exists to remove.
    """
    password = os.environ.get(PG_TEST_PASSWORD_ENV)
    if not password:
        raise RuntimeError(PG_TEST_PASSWORD_MISSING_MESSAGE)
    return password


def pg_test_dsn(
    db: str | None = None, *, driver: str = "postgresql+psycopg"
) -> str:
    """Build a DSN from the PG_TEST_* env vars; the password comes from
    :func:`pg_test_password`.

    Args:
        db: the database name.  ``None`` (the default) resolves
            ``PG_TEST_DB`` from the environment, then the local scratch
            default.
        driver: the URL scheme — ``postgresql+psycopg`` (SQLAlchemy) by
            default; the plain ``postgresql`` scheme is what asyncpg and
            psycopg speak.

    Raises:
        RuntimeError: when ``PG_TEST_PASSWORD`` is unset/empty (the
            canonical message).
    """
    host = os.environ.get(PG_TEST_HOST_ENV) or PG_TEST_HOST_DEFAULT
    port = os.environ.get(PG_TEST_PORT_ENV) or PG_TEST_PORT_DEFAULT
    user = os.environ.get(PG_TEST_USER_ENV) or PG_TEST_USER_DEFAULT
    database = db or os.environ.get(PG_TEST_DB_ENV) or PG_TEST_DB_DEFAULT
    # The userinfo is URL-quoted: a password containing ``@`` or ``:``
    # would otherwise corrupt the DSN.
    return (
        f"{driver}://{quote(user, safe='')}:{quote(pg_test_password(), safe='')}"
        f"@{host}:{port}/{database}"
    )


def redact_pg_dsn(dsn: str) -> str:
    """Return the DSN with its PASSWORD component masked.

    A DSN carries the operator's REAL password once the committed
    default is gone — and a skip reason, a warning or a log line is
    EXACTLY what lands in CI output and in transcripts.  So a DSN is
    never printed verbatim: the password component is replaced by
    :data:`PG_TEST_PASSWORD_MASK`, while the scheme, the user, the
    host, the port and the database stay — they are what makes the
    message diagnostic.

    A DSN without a password component is returned unchanged.
    """
    scheme, sep, rest = dsn.partition("://")
    if not sep:
        return dsn
    userinfo, at, hostpart = rest.rpartition("@")
    if not at:
        return dsn
    user, colon, _password = userinfo.partition(":")
    if not colon:
        return dsn
    return f"{scheme}://{user}:{PG_TEST_PASSWORD_MASK}@{hostpart}"


__all__ = [
    "PG_TEST_DB_DEFAULT",
    "PG_TEST_DB_ENV",
    "PG_TEST_HOST_DEFAULT",
    "PG_TEST_HOST_ENV",
    "PG_TEST_PASSWORD_ENV",
    "PG_TEST_PASSWORD_MASK",
    "PG_TEST_PASSWORD_MISSING_MESSAGE",
    "PG_TEST_PORT_DEFAULT",
    "PG_TEST_PORT_ENV",
    "PG_TEST_USER_DEFAULT",
    "PG_TEST_USER_ENV",
    "pg_test_dsn",
    "pg_test_password",
    "redact_pg_dsn",
]
