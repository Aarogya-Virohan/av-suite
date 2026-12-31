from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from app.models.audit import AuditLog
from app.repositories.audit import AuditLogRepository
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

logger = logging.getLogger(__name__)

_SENSITIVE_AUDIT_FIELDS = {
    "password", "password_hash", "token", "access_token", "refresh_token",
    "secret", "secret_key", "client_secret", "credential", "credentials",
    "api_key", "private_key",
}


def serialize_audit_value(value: Any) -> Any:
    """Convert model values into stable, JSON-safe audit values."""

    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, dict):
        return {
            str(key): serialize_audit_value(item)
            for key, item in value.items()
            if not any(secret in str(key).lower() for secret in _SENSITIVE_AUDIT_FIELDS)
        }
    if isinstance(value, (list, tuple)):
        return [serialize_audit_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "model_dump"):
        return serialize_audit_value(value.model_dump())
    return str(value)


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[Any]]:
    """Build safe [old, new] pairs for fields that actually changed."""

    changes: dict[str, list[Any]] = {}
    for field, old_value in before.items():
        lowered = field.lower()
        if any(secret in lowered for secret in _SENSITIVE_AUDIT_FIELDS):
            continue
        if field not in after:
            continue
        try:
            if old_value == after[field]:
                continue
        except (TypeError, ValueError):
            pass
        old_serialized = serialize_audit_value(old_value)
        new_serialized = serialize_audit_value(after[field])
        if old_serialized != new_serialized:
            changes[field] = [old_serialized, new_serialized]
    return changes


async def log_event_safely(session: AsyncSession, clinic_id: UUID, user_id: UUID | None,
                           action: str, entity_type: str, entity_id: UUID | None = None,
                           details: dict[str, Any] | None = None) -> None:
    """Write an audit event using the established failure-safe service pattern."""
    await AuditLogService(AuditLogRepository(session)).log_event(
        clinic_id=clinic_id, user_id=user_id, action=action,
        entity_type=entity_type, entity_id=entity_id, details=details,
    )


class AuditLogService:
    """Service providing safe audit log recording and clinic-scoped querying."""

    audit_repository: AuditLogRepository

    def __init__(self, audit_repository: AuditLogRepository) -> None:
        """Inject audit log repository."""

        self.audit_repository = audit_repository

    async def log_event(
        self,
        clinic_id: UUID,
        user_id: UUID | None,
        action: str,
        entity_type: str,
        entity_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog | None:
        """Record an audit log entry safely without causing parent transaction failure."""

        try:
            if isinstance(clinic_id, str):
                clinic_id = UUID(clinic_id)
            if isinstance(user_id, str):
                user_id = UUID(user_id)
            if isinstance(entity_id, str):
                try:
                    entity_id = UUID(entity_id)
                except ValueError:
                    pass

            log_data = {
                "clinic_id": clinic_id,
                "user_id": user_id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "details": serialize_audit_value(details) if details else {},
            }
            log_entry = await self.audit_repository.create(log_data)
            await self.audit_repository.session.commit()
            return log_entry
        except Exception as exc:
            logger.warning("Failed to record audit log event (%s on %s): %s", action, entity_type, exc)
            try:
                await self.audit_repository.session.rollback()
            except Exception:
                pass
            return None

    async def list_logs(
        self,
        clinic_id: UUID,
        *,
        entity_type: str | None = None,
        action: str | None = None,
        user_id: UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        offset: int = 0,
        limit: int = 100,
        condition: ColumnElement[bool] | None = None,
    ) -> list[AuditLog]:
        """Query audit log entries for a clinic with optional filtering."""

        return await self.audit_repository.list_logs(
            clinic_id=clinic_id,
            entity_type=entity_type,
            action=action,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            limit=limit,
            condition=condition,
        )

    async def get_log(self, clinic_id: UUID, log_id: UUID) -> AuditLog | None:
        """Fetch one clinic-scoped audit log by ID."""

        return await self.audit_repository.get_log_by_id(clinic_id, log_id)

    async def list_logs_paginated(
        self,
        clinic_id: UUID,
        *,
        entity_type: str | None = None,
        action: str | None = None,
        user_id: UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        search: str | None = None,
        sort: str | None = None,
        order: str | None = None,
        offset: int = 0,
        limit: int = 100,
        condition: ColumnElement[bool] | None = None,
    ) -> tuple[list[AuditLog], int]:
        """Query audit logs with pagination metadata and optional search."""

        return await self.audit_repository.list_logs_paginated(
            clinic_id=clinic_id,
            entity_type=entity_type,
            action=action,
            user_id=user_id,
            start_date=start_date,
            end_date=end_date,
            search=search,
            sort=sort,
            order=order,
            offset=offset,
            limit=limit,
            condition=condition,
        )
