from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import joinedload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.list_sort import SortKey, SortSpec
from app.enums.appointment import AppointmentStatus
from app.core.timezone import CLINIC_TZ
from app.models.appointment import Appointment
from app.models.patient import Patient
from app.models.user import User
from app.repositories.base import BaseRepository


# Allowlisted sort keys for GET /appointments. scheduled_at ascending stays the default.
APPOINTMENT_SORT = SortSpec(
    keys={
        "scheduled_at": SortKey([Appointment.scheduled_at], "asc"),
        "created": SortKey([Appointment.created_at], "desc"),
        "modified": SortKey([Appointment.updated_at], "desc"),
        "status": SortKey([cast(Appointment.status, String)], "asc"),
        "patient": SortKey([func.lower(Patient.full_name)], "asc", needs="patient"),
        "therapist": SortKey([func.lower(User.first_name), func.lower(User.last_name)], "asc", needs="therapist"),
    },
    default="scheduled_at",
    tie_break=Appointment.id,
)


class AppointmentRepository(BaseRepository[Appointment]):
    """Repository for clinic-scoped appointment persistence operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Create an appointment repository bound to the active session."""

        super().__init__(session, Appointment)

    async def count_appointments(self, *, clinic_id: UUID, scheduled_date: date | None = None,
                                 start_date: date | None = None, end_date: date | None = None,
                                 patient_id: UUID | None = None, therapist_id: UUID | None = None,
                                 status: AppointmentStatus | None = None) -> int:
        statement = select(func.count()).select_from(Appointment).where(Appointment.deleted_at.is_(None))
        if scheduled_date is not None:
            start_dt = datetime.combine(scheduled_date, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            end_dt = datetime.combine(scheduled_date + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at >= start_dt, Appointment.scheduled_at < end_dt)
        if start_date is not None:
            start_dt = datetime.combine(start_date, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at >= start_dt)
        if end_date is not None:
            end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at < end_dt)
        if patient_id is not None: statement = statement.where(Appointment.patient_id == patient_id)
        if therapist_id is not None: statement = statement.where(Appointment.therapist_id == therapist_id)
        if status is not None: statement = statement.where(Appointment.status == status)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def get_by_id(
        self, id: UUID, *, include_deleted: bool = False, **kwargs
    ) -> Appointment | None:
        statement = select(Appointment).options(
            joinedload(Appointment.patient),
            joinedload(Appointment.therapist)
        ).where(Appointment.id == id)
        if not include_deleted:
            statement = statement.where(Appointment.deleted_at.is_(None))
        
        for key, value in kwargs.items():
            statement = statement.where(getattr(Appointment, key) == value)
            
        result = await self.session.scalars(statement)
        return result.first()

    async def list_appointments(
        self,
        *,
        clinic_id: UUID | None = None,
        scheduled_date: date | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        patient_id: UUID | None = None,
        therapist_id: UUID | None = None,
        status: AppointmentStatus | None = None,
        offset: int = 0,
        limit: int = 100,
        descending: bool = False,
        sort: str | None = None,
        order: str | None = None,
    ) -> list[Appointment]:
        """Return clinic-scoped appointments with optional date, patient, therapist, and status filters.

        Oldest first by default; `descending` gives newest first (past lists).
        `sort` picks another allowlisted key (APPOINTMENT_SORT) and `order` its direction.
        """

        effective_limit = min(limit, 500)
        statement = select(Appointment).options(
            joinedload(Appointment.patient),
            joinedload(Appointment.therapist)
        ).where(Appointment.deleted_at.is_(None))

        if scheduled_date is not None:
            start_dt = datetime.combine(scheduled_date, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            end_dt = datetime.combine(scheduled_date + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at >= start_dt, Appointment.scheduled_at < end_dt)
        if start_date is not None:
            start_dt = datetime.combine(start_date, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at >= start_dt)
        if end_date is not None:
            end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(Appointment.scheduled_at < end_dt)

        if patient_id is not None:
            statement = statement.where(Appointment.patient_id == patient_id)

        if therapist_id is not None:
            statement = statement.where(Appointment.therapist_id == therapist_id)

        if status is not None:
            statement = statement.where(Appointment.status == status)

        direction = order or ("desc" if descending else None)
        clauses = APPOINTMENT_SORT.order_by(sort, direction)
        needs = APPOINTMENT_SORT.needs(sort)
        if needs == "patient":
            statement = statement.join(Patient, Patient.id == Appointment.patient_id)
        elif needs == "therapist":
            statement = statement.join(User, User.id == Appointment.therapist_id)
        statement = self._apply_clinic_scope(statement, clinic_id).order_by(
            *clauses
        ).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def soft_cancel(
        self, db_obj: Appointment, deleted_by: UUID | None = None
    ) -> Appointment:
        """Cancel and soft-delete an appointment, recording its deleting user."""

        db_obj.status = AppointmentStatus.CANCELLED
        await self.delete(db_obj, deleted_by=deleted_by)
        await self.session.refresh(db_obj)
        return db_obj
