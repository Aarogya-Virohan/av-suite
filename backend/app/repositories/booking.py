from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.booking import AppointmentRequestStatus
from app.models.booking import AppointmentRequest
from app.repositories.base import BaseRepository
from app.utils.phone import looks_like_phone_query, phone_match


class AppointmentRequestRepository(BaseRepository[AppointmentRequest]):
    """Repository for clinic-scoped AppointmentRequest operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, AppointmentRequest)

    def _filtered(
        self,
        statement: Select,
        clinic_id: UUID | None,
        status: AppointmentRequestStatus | None,
        search: str | None,
    ) -> Select:
        """The clinic's requests, narrowed by status and search."""

        if status is not None:
            statement = statement.where(AppointmentRequest.status == status)

        term = (search or "").strip()
        if term:
            conditions = [
                AppointmentRequest.name.icontains(term, autoescape=True),
                AppointmentRequest.phone.icontains(term, autoescape=True),
            ]
            if looks_like_phone_query(term):
                conditions.append(phone_match(AppointmentRequest.phone, term))
            statement = statement.where(or_(*conditions))

        return self._apply_clinic_scope(statement, clinic_id)

    async def count_requests(
        self,
        *,
        clinic_id: UUID | None = None,
        status: AppointmentRequestStatus | None = None,
        search: str | None = None,
    ) -> int:
        """How many requests match, over all pages."""

        statement = select(func.count()).select_from(AppointmentRequest)
        return int(await self.session.scalar(self._filtered(statement, clinic_id, status, search)) or 0)

    async def list_requests(
        self,
        *,
        clinic_id: UUID | None = None,
        status: AppointmentRequestStatus | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AppointmentRequest]:
        """List appointment requests with optional status filter, search, and clinic scoping."""

        effective_limit = min(limit, 500)

        # One queue: waiting requests first, newest on top.
        statement = self._filtered(select(AppointmentRequest), clinic_id, status, search).order_by(
            (AppointmentRequest.status != AppointmentRequestStatus.PENDING),
            AppointmentRequest.created_at.desc(),
            AppointmentRequest.id,
        ).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def get_for_update(self, clinic_id: UUID, request_id: UUID) -> AppointmentRequest | None:
        """The request, locked until the transaction ends."""

        statement = (
            select(AppointmentRequest)
            .where(AppointmentRequest.id == request_id, AppointmentRequest.clinic_id == clinic_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self.session.scalars(statement)).one_or_none()

    async def update_request_by_id(
        self,
        *,
        clinic_id: UUID,
        request_id: UUID,
        update_data: dict[str, object],
    ) -> AppointmentRequest | None:
        """Update an appointment request by ID inside clinic scope."""

        request_obj = await self.get_by_id(request_id, clinic_id=clinic_id)
        if request_obj is None:
            return None

        updated = await self.update(request_obj, update_data)
        await self.session.commit()
        await self.session.refresh(updated)
        return updated

    async def delete_request(self, request_obj: AppointmentRequest) -> None:
        """Delete an appointment request using repository deletion strategy."""

        await self.delete(request_obj)
        await self.session.commit()
