"""The ONE intake-side writer of husk-recovery ``loss`` rows (Seam A, A-ledger).

``record_intake_loss`` is deliberately TEXT-FREE by construction: its
signature accepts ids, a stage, an intent kind, an error class and a
small structured detail — NEVER message content. The stored ``detail``
is filtered through a key allowlist so a caller cannot smuggle a
message body into the ledger through an arbitrary key.

Best-effort posture: any exception (unconfigured sink, repository
failure, closed-vocabulary refusal) emits exactly ONE WARNING and
returns. The loud, id-bearing ERROR at the loss point belongs to the
handler (Seam A4); this writer must never turn a delivery failure into
a second failure.

The sink is injected at boot (house ``get_dependency_bus`` /
``get_retry_engine`` precedent) — this module never builds an engine
or reads ambient ``POSTGRES_*`` variables.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from daemon.repositories.husk_recovery.models import HuskRecoveryLedger

logger = logging.getLogger(__name__)

__all__ = [
    "configure_loss_repository",
    "get_loss_repository",
    "record_intake_loss",
]

#: Only these structured detail keys may reach the ledger. Anything
#: else (``content`` / ``message`` / ``text`` / ``payload`` / ``body``
#: and friends) is dropped before the row is built.
_DETAIL_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "stage",
        "intent_kind",
        "error_class",
        "external_msg_id",
        "source_id",
        "instance_id",
        "attempt",
        "idempotency_key",
        "error_fp",
    }
)

_DETAIL_VALUE_MAX_CHARS = 200

_loss_repository: Any = None


def configure_loss_repository(repository: Any) -> None:
    """Install the intake loss sink (called at boot by the owning seam."""
    global _loss_repository
    _loss_repository = repository


def get_loss_repository() -> Any:
    """Return the installed sink, or ``None`` when not configured."""
    return _loss_repository


def _safe_detail(detail: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Keep only allowlisted scalar values from a caller's detail dict."""
    safe: dict[str, Any] = {}
    for key, value in (detail or {}).items():
        if key not in _DETAIL_ALLOWED_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[key] = str(value)[:_DETAIL_VALUE_MAX_CHARS]
    return safe


def record_intake_loss(
    *,
    instance_id: str | None,
    source_id: str | None,
    external_msg_id: str | None,
    stage: str,
    intent_kind: str | None,
    error_class: str,
    detail: Optional[dict[str, Any]] = None,
) -> None:
    """Append one ``kind='loss'`` ledger row, or fail open to one WARNING.

    No message text is accepted or stored. The identity key is built
    from ids only, so the row can be joined back to the inbound event
    without carrying its payload.
    """
    repository = get_loss_repository()
    if repository is None:
        logger.warning(
            "[husk-recovery] intake loss not recorded (no sink configured): "
            "instance_id=%s source_id=%s external_msg_id=%s stage=%s "
            "intent_kind=%s error_class=%s",
            instance_id,
            source_id,
            external_msg_id,
            stage,
            intent_kind,
            error_class,
        )
        return

    try:
        row = HuskRecoveryLedger(
            kind="loss",
            actor="intake",
            instance_id=instance_id,
            source_id=source_id,
            identity_key=(
                f"inbound:{source_id}:{external_msg_id}"
                if source_id is not None and external_msg_id is not None
                else None
            ),
            intent_kind=intent_kind,
            error_class=error_class,
            action="record_intake_loss",
            outcome="loss",
            detail={
                **_safe_detail(detail),
                "stage": stage,
                "intent_kind": intent_kind,
                "error_class": error_class,
                "external_msg_id": external_msg_id,
                "source_id": source_id,
                "instance_id": instance_id,
            },
        )
        repository.append(row)
    except Exception as exc:  # noqa: BLE001 — best-effort writer, fail open
        logger.warning(
            "[husk-recovery] intake loss ledger write failed: "
            "instance_id=%s source_id=%s external_msg_id=%s stage=%s "
            "intent_kind=%s error_class=%s (%s)",
            instance_id,
            source_id,
            external_msg_id,
            stage,
            intent_kind,
            error_class,
            type(exc).__name__,
        )
        return
