from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from app.core.list_sort import SortKey, SortSpec
from app.models.audit import AuditLog
from app.repositories.base import BaseRepository


# Allowlisted sort keys for GET /audit (newest first by default).
AUDIT_SORT = SortSpec(
    keys={
        "created": SortKey([AuditLog.created_at], "desc"),
        "action": SortKey([AuditLog.action], "asc"),
        "entity": SortKey([AuditLog.entity_type], "asc"),
    },
    default="created",
    tie_break=AuditLog.id,
)


class AuditLogRepository(BaseRepository[AuditLog]):
    """Repository for clinic-scoped AuditLog operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, AuditLog)

    async def list_logs(
        self,
        *,
        clinic_id: UUID | None = None,
        entity_type: str | None = None,
        action: str | None = None,
        user_id: UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        offset: int = 0,
        limit: int = 100,
        condition: ColumnElement[bool] | None = None,
    ) -> list[AuditLog]:
        """List audit log entries with entity_type, action, user_id, and date range filters."""

        effective_limit = min(limit, 500)
        statement = select(AuditLog)

        if entity_type:
            statement = statement.where(AuditLog.entity_type == entity_type)

        if action:
            statement = statement.where(AuditLog.action == action)

        if user_id is not None:
            statement = statement.where(AuditLog.user_id == user_id)

        if start_date is not None:
            statement = statement.where(AuditLog.created_at >= start_date)

        if end_date is not None:
            statement = statement.where(AuditLog.created_at <= end_date)

        if condition is not None:
            statement = statement.where(condition)

        statement = self._apply_clinic_scope(statement, clinic_id).order_by(AuditLog.created_at.desc()).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def get_log_by_id(self, clinic_id: UUID, log_id: UUID) -> AuditLog | None:
        """Return a single audit log by ID in clinic scope."""

        return await self.get_by_id(log_id, clinic_id=clinic_id)

    async def list_logs_paginated(
        self,
        *,
        clinic_id: UUID | None = None,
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
        """List audit logs with total count and optional text search."""

        clauses = AUDIT_SORT.order_by(sort, order)
        effective_limit = min(limit, 500)
        statement = select(AuditLog)

        if entity_type:
            statement = statement.where(AuditLog.entity_type == entity_type)

        if action:
            statement = statement.where(AuditLog.action == action)

        if user_id is not None:
            statement = statement.where(AuditLog.user_id == user_id)

        if start_date is not None:
            statement = statement.where(AuditLog.created_at >= start_date)

        if end_date is not None:
            statement = statement.where(AuditLog.created_at <= end_date)

        term = search.strip() if search else ""
        if term:
            # autoescape: "%" and "_" are looked for as typed, they match nothing else.
            statement = statement.where(
                or_(
                    AuditLog.action.icontains(term, autoescape=True),
                    AuditLog.entity_type.icontains(term, autoescape=True),
                    cast(AuditLog.user_id, String).icontains(term, autoescape=True),
                    cast(AuditLog.entity_id, String).icontains(term, autoescape=True),
                    cast(AuditLog.details, String).icontains(term, autoescape=True),
                )
            )

        if condition is not None:
            statement = statement.where(condition)

        statement = self._apply_clinic_scope(statement, clinic_id)

        count_statement = select(func.count()).select_from(statement.subquery())
        total_result = await self.session.execute(count_statement)
        total = total_result.scalar() or 0

        statement = statement.order_by(*clauses).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all()), total
