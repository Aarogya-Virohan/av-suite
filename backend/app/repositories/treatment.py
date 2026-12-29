from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezone import CLINIC_TZ
from app.models.membership import Membership
from app.models.treatment import SoapAssessment, TreatmentSession
from app.models.user import User
from app.repositories.base import BaseRepository
from app.services.person_name import format_person_name


class TreatmentSessionRepository(BaseRepository[TreatmentSession]):
    """Repository for clinic-scoped TreatmentSession operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, TreatmentSession)

    def _session_filters(
        self,
        statement,
        *,
        clinic_id: UUID | None,
        patient_id: UUID | None,
        appointment_id: UUID | None,
        therapist_id: UUID | None,
        start_date: date | None,
        end_date: date | None,
    ):
        """Filters shared by the list and its count. Dates are India days
        (end inclusive), as for appointments; they were UTC days, so a session
        between 00:00 and 05:30 IST fell on the previous day (L-24)."""

        if patient_id is not None:
            statement = statement.where(TreatmentSession.patient_id == patient_id)
        if appointment_id is not None:
            statement = statement.where(TreatmentSession.appointment_id == appointment_id)
        if therapist_id is not None:
            statement = statement.where(TreatmentSession.therapist_id == therapist_id)
        if start_date is not None:
            start_dt = datetime.combine(start_date, time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(TreatmentSession.treatment_date >= start_dt)
        if end_date is not None:
            end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=CLINIC_TZ).astimezone(timezone.utc)
            statement = statement.where(TreatmentSession.treatment_date < end_dt)
        return self._apply_clinic_scope(statement, clinic_id)

    async def list_sessions(
        self,
        *,
        clinic_id: UUID | None = None,
        patient_id: UUID | None = None,
        appointment_id: UUID | None = None,
        therapist_id: UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[TreatmentSession]:
        """List treatment sessions with optional clinic, patient, appointment, therapist, and date range filters."""

        effective_limit = min(limit, 500)
        statement = self._session_filters(
            select(TreatmentSession),
            clinic_id=clinic_id, patient_id=patient_id, appointment_id=appointment_id,
            therapist_id=therapist_id, start_date=start_date, end_date=end_date,
        ).order_by(
            TreatmentSession.treatment_date.desc(), TreatmentSession.created_at.desc(), TreatmentSession.id
        ).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())

    async def count_sessions(
        self,
        *,
        clinic_id: UUID | None = None,
        patient_id: UUID | None = None,
        appointment_id: UUID | None = None,
        therapist_id: UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> int:
        """Number of sessions matching the same filters as list_sessions."""

        statement = self._session_filters(
            select(func.count()).select_from(TreatmentSession),
            clinic_id=clinic_id, patient_id=patient_id, appointment_id=appointment_id,
            therapist_id=therapist_id, start_date=start_date, end_date=end_date,
        )
        return int(await self.session.scalar(statement) or 0)


class SoapAssessmentRepository(BaseRepository[SoapAssessment]):
    """Repository for clinic-scoped SoapAssessment operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, SoapAssessment)

    async def get_for_update(self, id: UUID, *, clinic_id: UUID) -> SoapAssessment | None:
        """The stored note, locked until the save ends: of two saves at the same
        moment the second one sees what the first one wrote."""

        statement = self._apply_clinic_scope(select(SoapAssessment).where(SoapAssessment.id == id), clinic_id)
        statement = statement.with_for_update().execution_options(populate_existing=True)
        return (await self.session.scalars(statement)).one_or_none()

    async def people(self, ids: Iterable[UUID | None], *, clinic_id: UUID) -> dict[UUID, tuple[str, bool]]:
        """Name on screen, and whether the person still works in this clinic."""

        wanted = {i for i in ids if i is not None}
        if not wanted:
            return {}
        rows = await self.session.execute(
            select(User.id, User.name_prefix, User.first_name, User.last_name, User.is_active, Membership.id)
            .outerjoin(Membership, and_(Membership.user_id == User.id, Membership.clinic_id == clinic_id))
            .where(User.id.in_(wanted))
        )
        return {
            uid: (format_person_name(prefix, first, last), bool(active and member))
            for uid, prefix, first, last, active, member in rows
        }

    async def count_assessments(self, *, clinic_id: UUID, patient_id: UUID | None = None,
                                appointment_id: UUID | None = None, therapist_id: UUID | None = None,
                                specialty: str | None = None, is_reassessment: bool | None = None) -> int:
        statement = select(func.count()).select_from(SoapAssessment)
        if patient_id is not None: statement = statement.where(SoapAssessment.patient_id == patient_id)
        if appointment_id is not None: statement = statement.where(SoapAssessment.appointment_id == appointment_id)
        if therapist_id is not None: statement = statement.where(SoapAssessment.therapist_id == therapist_id)
        if specialty is not None: statement = statement.where(SoapAssessment.specialty == specialty)
        if is_reassessment is not None: statement = statement.where(SoapAssessment.is_reassessment == is_reassessment)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def list_assessments(
        self,
        *,
        clinic_id: UUID | None = None,
        patient_id: UUID | None = None,
        appointment_id: UUID | None = None,
        therapist_id: UUID | None = None,
        specialty: str | None = None,
        is_reassessment: bool | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[SoapAssessment]:
        """List SOAP assessments with optional clinic, patient, appointment, therapist, specialty, and reassessment filters."""

        effective_limit = min(limit, 500)
        statement = select(SoapAssessment)

        if patient_id is not None:
            statement = statement.where(SoapAssessment.patient_id == patient_id)

        if appointment_id is not None:
            statement = statement.where(SoapAssessment.appointment_id == appointment_id)

        if therapist_id is not None:
            statement = statement.where(SoapAssessment.therapist_id == therapist_id)

        if specialty is not None:
            statement = statement.where(SoapAssessment.specialty == specialty)

        if is_reassessment is not None:
            statement = statement.where(SoapAssessment.is_reassessment == is_reassessment)

        statement = self._apply_clinic_scope(statement, clinic_id).order_by(
            SoapAssessment.created_at.desc(), SoapAssessment.id
        ).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())
