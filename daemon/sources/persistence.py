"""
Database operations for source configs, instance mappings, and deduplication.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


# ==================== Source Config Operations ====================


def save_source_config(
    conn: sqlite3.Connection,
    source_id: str,
    source_type: str,
    name: str,
    config: dict,
    credentials: str | None = None,
    enabled: bool = True,
) -> None:
    """Save or update a source configuration."""
    config_json = json.dumps(config)
    cursor = conn.execute(
        """
        INSERT INTO source_configs (source_id, source_type, name, config, credentials, enabled, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(source_id) DO UPDATE SET
            source_type = excluded.source_type,
            name = excluded.name,
            config = excluded.config,
            credentials = excluded.credentials,
            enabled = excluded.enabled,
            updated_at = CURRENT_TIMESTAMP
        """,
        (source_id, source_type, name, config_json, credentials, enabled),
    )
    conn.commit()
    logger.info(f"Saved source config: source_id={source_id}, name={name}")


def get_source_config(conn: sqlite3.Connection, source_id: str) -> dict | None:
    """Get a source configuration by source_id."""
    cursor = conn.execute(
        """
        SELECT source_id, source_type, name, config, credentials, enabled, 
               status, error_message, created_at, updated_at
        FROM source_configs 
        WHERE source_id = ?
        """,
        (source_id,),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    
    return _row_to_dict(cursor, row)


def list_source_configs(conn: sqlite3.Connection) -> list[dict]:
    """List all source configurations."""
    cursor = conn.execute(
        """
        SELECT source_id, source_type, name, config, credentials, enabled,
               status, error_message, created_at, updated_at
        FROM source_configs 
        ORDER BY created_at DESC
        """
    )
    return [_row_to_dict(cursor, row) for row in cursor.fetchall()]


def update_source_status(
    conn: sqlite3.Connection,
    source_id: str,
    status: str,
    error_message: str | None = None,
) -> None:
    """Update the status of a source configuration."""
    cursor = conn.execute(
        """
        UPDATE source_configs 
        SET status = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
        WHERE source_id = ?
        """,
        (status, error_message, source_id),
    )
    conn.commit()
    if cursor.rowcount > 0:
        logger.info(f"Updated source status: source_id={source_id}, status={status}")
    else:
        logger.warning(f"Source not found for status update: source_id={source_id}")


def _classify_source_row(
    conn: sqlite3.Connection, source_id: str
) -> tuple[bool, bool]:
    """``(found, is_system)`` for one ``source_configs`` row.

    Bridge for the ONE canonical row-class classifier
    (``daemon.services.schedule_row_class.is_system_row`` — a row is
    SYSTEM iff ``system_owned`` is true OR ``config["system_key"]`` is
    non-empty, EITHER suffices): the raw sqlite row is adapted onto the
    classifier's row shape; this is NOT a second classifier. The import is
    function-local — this module sits beside the source registry in
    ``daemon/sources/__init__``, where a module-scope services import is a
    structural cycle risk (see the note in
    ``daemon/repositories/source/repository.py``).

    The legacy schema may pre-date the ``system_owned`` column (the test
    schema does): a missing column reads as the unprotected default. An
    existing row whose ``config`` cannot be parsed is reported SYSTEM —
    fail-closed, the same direction as the GC's fail-MISS age leg (never
    delete on an unprovable row class).
    """
    from types import SimpleNamespace

    from daemon.services.schedule_row_class import is_system_row

    cursor = conn.execute(
        "SELECT * FROM source_configs WHERE source_id = ?", (source_id,)
    )
    row = cursor.fetchone()
    if row is None:
        return False, False
    values = {
        description[0]: value
        for description, value in zip(cursor.description, tuple(row))
    }
    flag_raw = values.get("system_owned")
    try:
        flag = bool(int(flag_raw)) if flag_raw is not None else False
    except (TypeError, ValueError):
        flag = False
    config_raw = values.get("config")
    try:
        config = json.loads(config_raw) if config_raw else {}
    except (TypeError, ValueError):
        config = None
    if not isinstance(config, dict):
        return True, True
    probe = SimpleNamespace(system_owned=flag, config=config)
    return True, is_system_row(probe)


def delete_source_config(conn: sqlite3.Connection, source_id: str) -> bool:
    """Delete a source configuration and all associated mappings.

    Returns True if deleted, False if not found OR refused — a
    SYSTEM-OWNED row (component 1.3(b): ``system_owned`` true OR a
    non-empty ``config["system_key"]``) is NEVER deletable here, legacy
    path included. The boolean contract cannot carry the refusal reason,
    so a refusal is logged loudly. An existing row whose config cannot be
    parsed is refused too (fail-closed).
    """
    # ── THE SYSTEM-ROW EXEMPTION (component 1.3(b), 2026-12-15) ──────────
    # Asserted BEFORE the mapping cascade: a protected row loses nothing.
    # The only live production caller (``daemon/routers/sources.py:603``)
    # already refuses ALL scheduler rows upstream
    # (``_reject_scheduler_lifecycle``); this guard closes the raw
    # primitive so a future caller cannot bypass the row-class exemption.
    found, is_system = _classify_source_row(conn, source_id)
    if found and is_system:
        logger.warning(
            "source_configs row delete REFUSED — system-owned schedule row "
            "(component 1.3(b)): source_id=%s (the system-row exemption "
            "applies to EVERY row-delete path, this legacy helper included)",
            source_id,
        )
        return False

    # First delete all mappings for this source (cascade)
    conn.execute(
        "DELETE FROM instance_mappings WHERE source_id = ?",
        (source_id,),
    )
    
    # Then delete the source config
    cursor = conn.execute(
        "DELETE FROM source_configs WHERE source_id = ?",
        (source_id,),
    )
    conn.commit()
    if cursor.rowcount > 0:
        logger.info(f"Deleted source config and associated mappings: source_id={source_id}")
        return True
    logger.warning(f"Source config not found for deletion: source_id={source_id}")
    return False


# ==================== Instance Mapping Operations ====================


def save_instance_mapping(
    conn: sqlite3.Connection,
    mapping_id: str,
    source_id: str,
    external_user_id: str,
    agent_instance_id: str,
    agent_dir: str,
    metadata: dict | None = None,
) -> None:
    """Save or update an instance mapping."""
    metadata_json = json.dumps(metadata) if metadata else None
    cursor = conn.execute(
        """
        INSERT INTO instance_mappings 
        (mapping_id, source_id, external_user_id, agent_instance_id, agent_dir, mapping_metadata, last_message_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(mapping_id) DO UPDATE SET
            source_id = excluded.source_id,
            external_user_id = excluded.external_user_id,
            agent_instance_id = excluded.agent_instance_id,
            agent_dir = excluded.agent_dir,
            mapping_metadata = excluded.mapping_metadata,
            last_message_at = CURRENT_TIMESTAMP
        """,
        (mapping_id, source_id, external_user_id, agent_instance_id, agent_dir, metadata_json),
    )
    conn.commit()
    logger.info(
        f"Saved instance mapping: mapping_id={mapping_id}, "
        f"source_id={source_id}, external_user_id={external_user_id}"
    )


def get_instance_mapping(
    conn: sqlite3.Connection,
    source_id: str,
    external_user_id: str,
) -> dict | None:
    """Get an instance mapping by source_id and external_user_id."""
    cursor = conn.execute(
        """
        SELECT mapping_id, source_id, external_user_id, agent_instance_id, agent_dir,
               mapping_metadata, last_message_at, created_at
        FROM instance_mappings 
        WHERE source_id = ? AND external_user_id = ?
        """,
        (source_id, external_user_id),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    
    return _row_to_dict(cursor, row)


def get_instance_mapping_by_instance(
    conn: sqlite3.Connection,
    agent_instance_id: str,
) -> dict | None:
    """Get an instance mapping by agent_instance_id."""
    cursor = conn.execute(
        """
        SELECT mapping_id, source_id, external_user_id, agent_instance_id, agent_dir,
               mapping_metadata, last_message_at, created_at
        FROM instance_mappings 
        WHERE agent_instance_id = ?
        """,
        (agent_instance_id,),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    
    return _row_to_dict(cursor, row)


def update_mapping_last_message(
    conn: sqlite3.Connection,
    source_id: str,
    external_user_id: str,
) -> None:
    """Update the last_message_at timestamp for an instance mapping."""
    cursor = conn.execute(
        """
        UPDATE instance_mappings 
        SET last_message_at = CURRENT_TIMESTAMP
        WHERE source_id = ? AND external_user_id = ?
        """,
        (source_id, external_user_id),
    )
    conn.commit()
    if cursor.rowcount > 0:
        logger.debug(
            f"Updated last_message_at: source_id={source_id}, external_user_id={external_user_id}"
        )


def delete_instance_mapping(conn: sqlite3.Connection, mapping_id: str) -> bool:
    """Delete an instance mapping. Returns True if deleted, False if not found."""
    cursor = conn.execute(
        "DELETE FROM instance_mappings WHERE mapping_id = ?",
        (mapping_id,),
    )
    conn.commit()
    if cursor.rowcount > 0:
        logger.info(f"Deleted instance mapping: mapping_id={mapping_id}")
        return True
    logger.warning(f"Instance mapping not found for deletion: mapping_id={mapping_id}")
    return False


def list_instance_mappings(
    conn: sqlite3.Connection,
    source_id: str,
) -> list[dict]:
    """List all instance mappings for a source."""
    cursor = conn.execute(
        """
        SELECT mapping_id, source_id, external_user_id, agent_instance_id, agent_dir,
               mapping_metadata, last_message_at, created_at
        FROM instance_mappings 
        WHERE source_id = ?
        ORDER BY last_message_at DESC
        """,
        (source_id,),
    )
    return [_row_to_dict(cursor, row) for row in cursor.fetchall()]


# ==================== Deduplication Operations ====================


def is_duplicate_message(
    conn: sqlite3.Connection,
    source_id: str,
    external_message_id: str,
) -> bool:
    """Check if a message has already been processed and mark it as processed.
    
    Uses atomic check-and-insert with UNIQUE constraint.
    
    Note: This is an atomic operation - if INSERT succeeds, the message
    is marked as processed. If the caller fails to handle the message,
    it will be permanently dropped. Callers must handle their own errors
    before calling this if different behavior is needed.
    
    Returns:
        True if message was already processed (duplicate).
        False if this is a new message (and now marked as processed).
    """
    try:
        cursor = conn.execute(
            """
            INSERT INTO processed_external_messages (source_id, external_message_id)
            VALUES (?, ?)
            """,
            (source_id, external_message_id),
        )
        conn.commit()
        return False  # New message, not a duplicate
    except sqlite3.IntegrityError:
        # Unique constraint violation - message already exists
        conn.rollback()
        logger.debug(
            f"Duplicate message detected: source_id={source_id}, "
            f"external_message_id={external_message_id}"
        )
        return True  # Duplicate


def cleanup_processed_messages(
    conn: sqlite3.Connection,
    max_age_hours: int = 24,
) -> int:
    """Clean up processed messages older than max_age_hours. Returns count of deleted rows."""
    cutoff_time = datetime.now() - timedelta(hours=max_age_hours)
    cursor = conn.execute(
        """
        DELETE FROM processed_external_messages 
        WHERE processed_at < ?
        """,
        (cutoff_time,),
    )
    conn.commit()
    deleted_count = cursor.rowcount
    if deleted_count > 0:
        logger.info(f"Cleaned up {deleted_count} processed messages older than {max_age_hours}h")
    return deleted_count


def cleanup_inactive_mappings(
    conn: sqlite3.Connection,
    max_age_days: int = 30,
) -> int:
    """Clean up inactive instance mappings older than max_age_days. Returns count of deleted rows."""
    cutoff_time = datetime.now() - timedelta(days=max_age_days)
    cursor = conn.execute(
        """
        DELETE FROM instance_mappings 
        WHERE (last_message_at IS NULL AND created_at < ?)
           OR (last_message_at IS NOT NULL AND last_message_at < ?)
        """,
        (cutoff_time, cutoff_time),
    )
    conn.commit()
    deleted_count = cursor.rowcount
    if deleted_count > 0:
        logger.info(f"Cleaned up {deleted_count} inactive instance mappings older than {max_age_days}d")
    return deleted_count


# ==================== Helper Functions ====================


def _row_to_dict(cursor: sqlite3.Cursor, row: sqlite3.Row) -> dict[str, Any]:
    """Convert a sqlite3.Row to a dict with proper JSON parsing."""
    columns = [desc[0] for desc in cursor.description]
    result = dict(zip(columns, row))
    
    # Parse JSON fields
    if result.get("config") and isinstance(result["config"], str):
        result["config"] = json.loads(result["config"])
    if result.get("mapping_metadata") and isinstance(result["mapping_metadata"], str):
        result["mapping_metadata"] = json.loads(result["mapping_metadata"])
    if result.get("credentials") and isinstance(result["credentials"], str):
        # Decrypt credentials using CredentialManager
        from .credentials import CredentialManager
        cm = CredentialManager()
        result["credentials"] = cm.decrypt(result["credentials"])
    
    return result
