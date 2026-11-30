from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.lead import LeadStage
from app.models.lead import Lead
from app.repositories.base import BaseRepository


class LeadRepository(BaseRepository[Lead]):
    """Repository for clinic-scoped Lead operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Lead)

    async def count_leads(self, *, clinic_id: UUID, stage: LeadStage | None = None,
                          assigned_to: UUID | None = None, source: str | None = None,
                          search: str | None = None) -> int:
        statement = select(func.count()).select_from(Lead)
        if stage is not None: statement = statement.where(Lead.stage == stage)
        if assigned_to is not None: statement = statement.where(Lead.assigned_to == assigned_to)
        if source is not None: statement = statement.where(Lead.source == source)
        if search:
            pattern = f"%{search.strip()}%"
            statement = statement.where(or_(Lead.name.ilike(pattern), Lead.phone.ilike(pattern), Lead.email.ilike(pattern)))
        statement = self._apply_soft_delete_filter(statement)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def list_leads(
        self,
        *,
        clinic_id: UUID | None = None,
        stage: LeadStage | None = None,
        assigned_to: UUID | None = None,
        source: str | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Lead]:
        """List leads with optional stage, assignee, source, search, and clinic scoping."""

        effective_limit = min(limit, 500)
        statement = select(Lead)

        if stage is not None:
            statement = statement.where(Lead.stage == stage)

        if assigned_to is not None:
            statement = statement.where(Lead.assigned_to == assigned_to)

        if source is not None:
            statement = statement.where(Lead.source == source)

        if search:
            search_pattern = f"%{search.strip()}%"
            statement = statement.where(
                or_(
                    Lead.name.ilike(search_pattern),
                    Lead.phone.ilike(search_pattern),
                    Lead.email.ilike(search_pattern),
                )
            )

        statement = self._apply_soft_delete_filter(statement)
        # Newest first, id as tie-break, so OFFSET pages never repeat or skip a lead.
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(Lead.created_at.desc(), Lead.id.desc())
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
