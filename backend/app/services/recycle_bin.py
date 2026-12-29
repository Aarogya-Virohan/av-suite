from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.core.timezone import CLINIC_TZ
from app.repositories.appointment import AppointmentRepository
from app.repositories.billing import InvoiceRepository
from app.repositories.document import PatientDocumentRepository
from app.services.document_access import RESTRICTED_LABEL, is_clinical
from app.repositories.lead import LeadRepository
from app.repositories.patient import PatientRepository
from app.schemas.recycle_bin import (
    RecycleBinItemResponse,
    RecycleBinRestoreResponse,
)


class RecycleBinError(Exception):
    """Raised when an invalid operation is performed in the Recycle Bin."""


class RecycleBinNotFoundError(Exception):
    """Raised when a deleted resource is not found in the Recycle Bin."""


class RecycleBinService:
    """Service managing listing and restoration of soft-deleted clinic resources."""

    patient_repository: PatientRepository
    lead_repository: LeadRepository
    appointment_repository: AppointmentRepository
    invoice_repository: InvoiceRepository
    document_repository: PatientDocumentRepository

    def __init__(
        self,
        patient_repository: PatientRepository,
        lead_repository: LeadRepository,
        appointment_repository: AppointmentRepository,
        invoice_repository: InvoiceRepository,
        document_repository: PatientDocumentRepository,
    ) -> None:
        """Inject repositories supporting soft deletion."""

        self.patient_repository = patient_repository
        self.lead_repository = lead_repository
        self.appointment_repository = appointment_repository
        self.invoice_repository = invoice_repository
        self.document_repository = document_repository

    def _normalize_resource_type(self, raw_type: str) -> str:
        """Normalize plural and singular resource type names."""

        normalized = raw_type.lower().strip()
        mapping = {
            "patients": "patient",
            "patient": "patient",
            "leads": "lead",
            "lead": "lead",
            "appointments": "appointment",
            "appointment": "appointment",
            "invoices": "invoice",
            "invoice": "invoice",
            "documents": "document",
            "document": "document",
        }
        if normalized not in mapping:
            raise RecycleBinError(f"Unsupported resource type '{raw_type}'. Supported types: patient, lead, appointment, invoice, document.")
        return mapping[normalized]

    @staticmethod
    def _appointment_title(scheduled_at: datetime | None) -> str:
        """Day and time in India, as on every other screen; never the id."""

        if scheduled_at is None:
            return "Appointment"
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        local = scheduled_at.astimezone(CLINIC_TZ)
        return f"Appointment on {local.day} {local:%b %Y, %I:%M %p}"

    async def _newest_deleted(self, repository: Any, clinic_id: UUID, limit: int) -> list[Any]:
        """The `limit` rows of this clinic that were deleted last, newest first."""

        model = repository.model
        statement = (
            select(model)
            .where(model.deleted_at.isnot(None), model.clinic_id == clinic_id)
            .order_by(model.deleted_at.desc(), model.id.desc())
            .limit(limit)
        )
        return list((await repository.session.scalars(statement)).all())

    async def count_deleted(self, clinic_id: UUID, resource_type: str | None = None) -> int:
        """How many items the recycle bin holds, whatever the page size."""

        repositories = {
            "patient": self.patient_repository,
            "lead": self.lead_repository,
            "appointment": self.appointment_repository,
            "invoice": self.invoice_repository,
            "document": self.document_repository,
        }
        if resource_type:
            target = self._normalize_resource_type(resource_type)
            repositories = {target: repositories[target]}
        total = 0
        for repository in repositories.values():
            model = repository.model
            total += await repository.session.scalar(
                select(func.count())
                .select_from(model)
                .where(model.deleted_at.isnot(None), model.clinic_id == clinic_id)
            ) or 0
        return total

    async def list_deleted(
        self,
        clinic_id: UUID,
        resource_type: str | None = None,
        *,
        show_clinical: bool = False,
        offset: int = 0,
        limit: int | None = None,
    ) -> list[RecycleBinItemResponse]:
        """List soft-deleted items across all or specified resources, newest first.

        With `limit`, one page of the whole list. Without it (an old browser
        tab), the newest 100 of each kind, as before."""

        newest = 100 if limit is None else offset + limit

        items: list[RecycleBinItemResponse] = []
        target_type = self._normalize_resource_type(resource_type) if resource_type else None

        if target_type is None or target_type == "patient":
            patients = await self._newest_deleted(self.patient_repository, clinic_id, newest)
            for p in patients:
                if p.deleted_at is not None:
                    items.append(
                        RecycleBinItemResponse(
                            id=p.id,
                            resource_type="patient",
                            title=p.full_name,
                            deleted_at=p.deleted_at,
                            deleted_by=p.deleted_by,
                        )
                    )

        if target_type is None or target_type == "lead":
            leads = await self._newest_deleted(self.lead_repository, clinic_id, newest)
            for l_item in leads:
                if l_item.deleted_at is not None:
                    items.append(
                        RecycleBinItemResponse(
                            id=l_item.id,
                            resource_type="lead",
                            title=l_item.name,
                            deleted_at=l_item.deleted_at,
                            deleted_by=l_item.deleted_by,
                        )
                    )

        if target_type is None or target_type == "appointment":
            appts = await self._newest_deleted(self.appointment_repository, clinic_id, newest)
            for appt in appts:
                if appt.deleted_at is not None:
                    items.append(
                        RecycleBinItemResponse(
                            id=appt.id,
                            resource_type="appointment",
                            title=self._appointment_title(appt.scheduled_at),
                            deleted_at=appt.deleted_at,
                            deleted_by=appt.deleted_by,
                        )
                    )

        if target_type is None or target_type == "invoice":
            invoices = await self._newest_deleted(self.invoice_repository, clinic_id, newest)
            for inv in invoices:
                if inv.deleted_at is not None:
                    items.append(
                        RecycleBinItemResponse(
                            id=inv.id,
                            resource_type="invoice",
                            title=inv.invoice_number,
                            deleted_at=inv.deleted_at,
                            deleted_by=inv.deleted_by,
                        )
                    )

        if target_type is None or target_type == "document":
            docs = await self._newest_deleted(self.document_repository, clinic_id, newest)
            for doc in docs:
                if doc.deleted_at is not None:
                    items.append(
                        RecycleBinItemResponse(
                            id=doc.id,
                            resource_type="document",
                            title=doc.label if show_clinical or not is_clinical(doc.category) else RESTRICTED_LABEL,
                            deleted_at=doc.deleted_at,
                            deleted_by=doc.deleted_by,
                        )
                    )

        # The id breaks ties, so pages never repeat or skip an item.
        items.sort(key=lambda x: (x.deleted_at, x.id), reverse=True)
        return items if limit is None else items[offset : offset + limit]

    async def restore_resource(
        self, clinic_id: UUID, resource_type: str, id: UUID
    ) -> RecycleBinRestoreResponse:
        """Restore a soft-deleted entity for the clinic."""

        norm_type = self._normalize_resource_type(resource_type)
        repo_map: dict[str, Any] = {
            "patient": self.patient_repository,
            "lead": self.lead_repository,
            "appointment": self.appointment_repository,
            "invoice": self.invoice_repository,
            "document": self.document_repository,
        }
        repo = repo_map[norm_type]

        entity = await repo.get_by_id(id, clinic_id=clinic_id, include_deleted=True)
        if entity is None:
            raise RecycleBinNotFoundError(f"{norm_type.capitalize()} '{id}' not found for clinic '{clinic_id}'.")

        if not getattr(entity, "deleted_at", None):
            raise RecycleBinError(f"{norm_type.capitalize()} '{id}' is not in the recycle bin (not deleted).")

        await repo.restore(entity)
        return RecycleBinRestoreResponse(
            message=f"{norm_type.capitalize()} restored successfully.",
            resource_type=norm_type,
            id=id,
            restored=True,
        )
