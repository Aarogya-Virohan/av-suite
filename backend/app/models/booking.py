from __future__ import annotations

from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Index, Integer, String, Text, Time
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.base import TimestampMixin, UUIDMixin
from app.enums.booking import AppointmentRequestStatus
from app.enums.document import DocumentCategory
from app.enums.shared import Gender
from app.models.clinic import Clinic


def _appointment_request_status_values(enum_cls: type[AppointmentRequestStatus]) -> list[str]:
    """Return database enum values for appointment request status."""

    return [member.value for member in enum_cls]


class AppointmentRequest(UUIDMixin, TimestampMixin, Base):
    """Public booking appointment request entity."""

    __tablename__: str = "appointment_requests"
    __table_args__: tuple[Index, ...] = (
        Index("ix_appointment_requests_clinic_id", "clinic_id"),
        Index("ix_appointment_requests_status", "status"),
        Index("ix_appointment_requests_phone", "phone"),
        Index("ix_appointment_requests_preferred_date", "preferred_date"),
    )

    clinic_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id"),
        nullable=False,
    )
    clinic: Mapped[Clinic] = relationship()

    # "First Last", kept for search and for rows made before the two parts.
    name: Mapped[str] = mapped_column(String(length=255), nullable=False)
    first_name: Mapped[str | None] = mapped_column(String(length=255), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(length=255), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    referral_source: Mapped[str | None] = mapped_column(String(length=255), nullable=True)
    preferred_language: Mapped[str | None] = mapped_column(String(length=10), nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    phone: Mapped[str] = mapped_column(String(length=50), nullable=False)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[Gender | None] = mapped_column(
        Enum(Gender, name="gender_type", values_callable=lambda x: [e.value for e in x], create_type=False), nullable=True
    )

    chief_complaint: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    preferred_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The exact time the patient picked (clinic wall clock). The old text column
    # preferred_slot stays in the table, unused (see migration patientform20261208).
    preferred_time: Mapped[time | None] = mapped_column(Time, nullable=True)

    status: Mapped[AppointmentRequestStatus] = mapped_column(
        Enum(
            AppointmentRequestStatus,
            name="appointment_request_status",
            values_callable=_appointment_request_status_values,
            create_type=False,
        ),
        default=AppointmentRequestStatus.PENDING,
        nullable=False,
    )


class RequestDocument(UUIDMixin, Base):
    """A file a patient added to the form, waiting for the front desk.

    It becomes a PatientDocument when the request is accepted and is deleted
    when the request is declined. The storage key is made by the server; the
    original file name is only ever shown.
    """

    __tablename__: str = "request_documents"
    __table_args__: tuple[Index, ...] = (Index("ix_request_documents_request_id", "request_id"),)

    clinic_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("clinics.id"), nullable=False)
    request_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("appointment_requests.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[DocumentCategory] = mapped_column(
        Enum(
            DocumentCategory,
            name="document_category",
            values_callable=lambda x: [e.value for e in x],
            create_type=False,
        ),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(String(length=1024), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(length=255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(length=100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
