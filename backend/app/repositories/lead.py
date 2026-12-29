from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.list_sort import SortKey, SortSpec, check_range, india_day_end, india_day_start
from app.enums.lead import LeadStage
from app.models.lead import Lead
from app.models.user import User
from app.repositories.base import BaseRepository
from app.utils.phone import looks_like_phone_query, phone_match

# Allowlisted sort keys for GET /leads. "stage" follows the pipeline order
# (new, contacted, qualified, converted, lost), the order of the enum.
LEAD_SORT = SortSpec(
    keys={
        "created": SortKey([Lead.created_at], "desc"),
        "modified": SortKey([Lead.updated_at], "desc"),
        "name": SortKey([func.lower(Lead.name)], "asc"),
        "stage": SortKey([Lead.stage], "asc"),
        "source": SortKey([cast(Lead.source, String)], "asc", nullable=True),
        "assignee": SortKey([func.lower(User.first_name), func.lower(User.last_name)], "asc", nullable=True, needs="assignee"),
    },
    default="created",
    tie_break=Lead.id,
)


class LeadRepository(BaseRepository[Lead]):
    """Repository for clinic-scoped Lead operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Lead)

    async def get_for_update(self, id: UUID, *, clinic_id: UUID) -> Lead | None:
        """The lead with its row locked until the transaction ends, read fresh.

        Two people working on one lead at the same moment go one after the
        other, and the second one sees what the first one saved.
        """

        statement = self._apply_id_filter(select(Lead), id)
        statement = self._apply_clinic_scope(statement, clinic_id)
        statement = self._apply_soft_delete_filter(statement)
        statement = statement.with_for_update().execution_options(populate_existing=True)
        return (await self.session.scalars(statement)).one_or_none()

    @staticmethod
    def _filtered(statement, *, stage, assigned_to, source, search, start_date, end_date, join_assignee):
        """The filters shared by the list and its count, so the total always matches the rows."""

        if join_assignee:
            statement = statement.outerjoin(User, User.id == Lead.assigned_to)
        if stage is not None:
            statement = statement.where(Lead.stage == stage)
        if assigned_to is not None:
            statement = statement.where(Lead.assigned_to == assigned_to)
        if source is not None:
            statement = statement.where(Lead.source == source)
        if search:
            # autoescape: a typed % or _ is a character, not "anything".
            term = search.strip()
            conditions = [
                column.icontains(term, autoescape=True) for column in (Lead.name, Lead.phone, Lead.email)
            ]
            if looks_like_phone_query(search):
                conditions.append(phone_match(Lead.phone, search))
            statement = statement.where(or_(*conditions))
        # Created date range, India days.
        if start_date is not None:
            statement = statement.where(Lead.created_at >= india_day_start(start_date))
        if end_date is not None:
            statement = statement.where(Lead.created_at < india_day_end(end_date))
        return statement

    async def count_leads(self, *, clinic_id: UUID, stage: LeadStage | None = None,
                          assigned_to: UUID | None = None, source: str | None = None,
                          search: str | None = None, start_date: date | None = None,
                          end_date: date | None = None) -> int:
        check_range(start_date, end_date)
        statement = self._filtered(
            select(func.count()).select_from(Lead), stage=stage, assigned_to=assigned_to, source=source,
            search=search, start_date=start_date, end_date=end_date, join_assignee=False,
        )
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
        start_date: date | None = None,
        end_date: date | None = None,
        sort: str | None = None,
        order: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Lead]:
        """List leads with stage, assignee, source, created-date and search filters.

        Newest first unless `sort` / `order` say otherwise (LEAD_SORT); id tie-break.
        """

        check_range(start_date, end_date)
        clauses = LEAD_SORT.order_by(sort, order)
        effective_limit = min(limit, 500)
        statement = self._filtered(
            select(Lead), stage=stage, assigned_to=assigned_to, source=source, search=search,
            start_date=start_date, end_date=end_date, join_assignee=LEAD_SORT.needs(sort) == "assignee",
        )
        statement = self._apply_soft_delete_filter(statement)
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(*clauses)
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

