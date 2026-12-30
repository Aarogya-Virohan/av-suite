from __future__ import annotations

from datetime import timezone
from uuid import UUID

from sqlalchemy import select

from app.models.clinic import Clinic
from app.repositories.clinic import ClinicRepository
from app.schemas.settings import ClinicSettingsUpdate
from app.services.audit import AuditLogService


NAME_READ_ONLY_MESSAGE = "The clinic name can only be changed by AV support."

CHANGED_ELSEWHERE_MESSAGE = (
    "Someone else changed this in the meantime. Reload to see the new version."
)

CODE_READ_ONLY_MESSAGE = (
    "The clinic code can only be changed by AV support, and only before the clinic's first document."
)


class SettingsValidationError(Exception):
    """Raised when validation fails for clinic settings updates."""


class SettingsCodeReadOnlyError(SettingsValidationError):
    """A clinic user tried to change the clinic code (D-047: read-only for clinics)."""


class SettingsNameReadOnlyError(SettingsValidationError):
    """A clinic user tried to change the clinic name (L1: read-only for clinics)."""


class SettingsChangedElsewhereError(Exception):
    """The settings were saved by someone else after this form was opened."""


class SettingsNotFoundError(Exception):
    """Raised when a clinic resource is not found."""


class ClinicSettingsService:
    """Service managing clinic branding and configuration settings with audit trail."""

    clinic_repository: ClinicRepository
    audit_service: AuditLogService

    def __init__(
        self,
        clinic_repository: ClinicRepository,
        audit_service: AuditLogService,
    ) -> None:
        """Inject repository and audit service."""

        self.clinic_repository = clinic_repository
        self.audit_service = audit_service

    async def get_settings(self, clinic_id: UUID) -> Clinic:
        """Retrieve clinic settings and branding details."""

        clinic = await self.clinic_repository.get_by_id(clinic_id)
        if clinic is None:
            raise SettingsNotFoundError(f"Clinic '{clinic_id}' not found.")
        return clinic

    async def update_settings(
        self,
        clinic_id: UUID,
        user_id: UUID,
        payload: ClinicSettingsUpdate,
    ) -> Clinic:
        """Update allowed clinic settings (name, logo, color) and log audit entry."""

        clinic = await self.get_settings(clinic_id)
        update_data = payload.model_dump(exclude_unset=True)
        expected = update_data.pop("expected_updated_at", None)

        if not update_data:
            return clinic

        if expected is not None:
            # Lock the row and read it again: two saves at the same moment are
            # checked one after the other. key_share leaves new patients,
            # invoices etc. (foreign keys to the clinic) unblocked.
            clinic = await self.clinic_repository.session.scalar(
                select(Clinic)
                .where(Clinic.id == clinic_id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
            if clinic is None:
                raise SettingsNotFoundError(f"Clinic '{clinic_id}' not found.")
            if expected.tzinfo is None:
                expected = expected.replace(tzinfo=timezone.utc)
            if clinic.updated_at != expected:
                raise SettingsChangedElsewhereError(CHANGED_ELSEWHERE_MESSAGE)

        # L1: same pattern for the name. The Settings form shows it read-only; a
        # value equal to the stored one is ignored, a different one is refused.
        if "name" in update_data:
            new_name = update_data.pop("name")
            if new_name is not None and new_name.strip() != (clinic.name or "").strip():
                raise SettingsNameReadOnlyError(NAME_READ_ONLY_MESSAGE)
            if not update_data:
                return clinic

        # D-047: the code is set by AV support (Control Center). A form that sends
        # back the code it already has is harmless and ignored; a different code is refused.
        if "code" in update_data:
            new_code = update_data.pop("code")
            if new_code is not None and new_code.casefold() != (clinic.code or "").casefold():
                raise SettingsCodeReadOnlyError(CODE_READ_ONLY_MESSAGE)
            if not update_data:
                return clinic

        updated_clinic = await self.clinic_repository.update(clinic, update_data)

        # Record audit log event safely
        await self.audit_service.log_event(
            clinic_id=clinic_id,
            user_id=user_id,
            action="update",
            entity_type="clinic",
            entity_id=clinic.id,
            details=update_data,
        )

        return updated_clinic
