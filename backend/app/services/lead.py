from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID

from app.utils.phone import normalize_phone
from app.enums.lead import LeadSource, LeadStage
from app.enums.patient import PatientStatus
from app.models.lead import Lead
from app.models.patient import Patient
from app.repositories.lead import LeadRepository
from app.repositories.patient import PatientRepository
from app.repositories.user import UserRepository
from app.schemas.age_dob import AGE_OR_DOB_REQUIRED
from app.schemas.lead import LeadCreate, LeadUpdate
from app.schemas.patient_fields import NAME_PATTERN


class LeadValidationError(Exception):
    """Raised when validation fails for lead operations."""


class LeadPayloadValidationError(LeadValidationError):
    """Raised when lead loss fields are inconsistent for the target stage."""


class LeadNotFoundError(Exception):
    """Raised when a lead resource is not found."""


class LeadAlreadyConvertedError(LeadValidationError):
    """Raised when a lead that already became a patient is converted again."""

    code = "LEAD_ALREADY_CONVERTED"

    def __init__(self, lead: Lead) -> None:
        self.patient_id = lead.converted_patient_id
        super().__init__(
            f"{lead.name} is already a patient."
            if lead.converted_patient_id
            else f"{lead.name} is already marked as converted."
        )


class LeadChangedElsewhereError(Exception):
    """Raised when the caller edited a version of the lead that is no longer current."""

    code = "CHANGED_ELSEWHERE"
    message = "Someone else changed this in the meantime. Reload to see the new version."


ASSIGNEE_NOT_FOUND = "This staff member was not found. Choose another person."
CONVERTED_IS_READ_ONLY = "This lead is already a patient and can no longer be changed. Change the patient instead."
PATIENT_NAME_MAX = 100

# What the patient's "Referral source" says for each lead source. Where the
# patient form offers the same thing, its exact wording is used.
REFERRAL_SOURCE = {
    LeadSource.WEBSITE: "Website",
    LeadSource.REFERRAL: "Referral",
    LeadSource.SOCIAL_MEDIA: "Social media",
    LeadSource.WALK_IN: "Walk-in",
    LeadSource.ADVERTISEMENT: "Advertisement",
    LeadSource.OTHER: "Other",
}


def _patient_name_part(value: str, label: str) -> str:
    """One name part under the rule every patient follows (schemas/patient_fields.py).

    A patient whose name breaks it cannot be read again, and takes the whole
    patient list of the clinic down with it."""

    value = value.strip()
    if len(value) > PATIENT_NAME_MAX:
        raise LeadValidationError(f"{label} can have at most {PATIENT_NAME_MAX} letters.")
    if value and not NAME_PATTERN.fullmatch(value):
        raise LeadValidationError(
            f"{label}: please use English letters, without brackets or slashes."
        )
    return value


def patient_names_for(lead_name: str, first_name: str | None, last_name: str | None) -> tuple[str, str]:
    """First and last name of the new patient: as sent, else the lead's name split at the first space."""

    if first_name is None and last_name is None:
        first_name, _, last_name = lead_name.strip().partition(" ")
    first = _patient_name_part(first_name or "", "First name")
    if not first:
        raise LeadValidationError("Enter the first name.")
    return first, _patient_name_part(last_name or "", "Last name")


def _same_moment(a: datetime, b: datetime) -> bool:
    def utc(value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

    return utc(a) == utc(b)


class LeadService:
    """Service managing sales leads and patient conversion with clinic isolation."""

    lead_repository: LeadRepository
    patient_repository: PatientRepository
    user_repository: UserRepository

    def __init__(
        self,
        lead_repository: LeadRepository,
        patient_repository: PatientRepository,
        user_repository: UserRepository,
    ) -> None:
        """Inject repositories required for lead management."""

        self.lead_repository = lead_repository
        self.patient_repository = patient_repository
        self.user_repository = user_repository

    async def create_lead(self, clinic_id: UUID, payload: LeadCreate) -> Lead:
        """Create a new prospective lead for a clinic."""

        if payload.assigned_to is not None:
            if not await self.user_repository.is_active_member(payload.assigned_to, clinic_id):
                raise LeadValidationError(ASSIGNEE_NOT_FOUND)

        lead_data = payload.model_dump()
        if lead_data.get("stage") != LeadStage.LOST:
            lead_data.update(lost_reason=None, lost_remark=None)
        lead_data["clinic_id"] = clinic_id
        lead = await self.lead_repository.create(lead_data)
        await self.lead_repository.session.commit()
        return lead

    async def get_lead(self, clinic_id: UUID, lead_id: UUID, *, lock: bool = False) -> Lead:
        """Retrieve a lead ensuring clinic scoping. `lock` holds its row until the commit."""

        if lock:
            lead = await self.lead_repository.get_for_update(lead_id, clinic_id=clinic_id)
        else:
            lead = await self.lead_repository.get_by_id(lead_id, clinic_id=clinic_id)
        if lead is None:
            raise LeadNotFoundError("This lead was not found. It may have been removed.")
        return lead

    async def list_leads(
        self,
        clinic_id: UUID,
        *,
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
        """List leads for a clinic with stage/assignee/source/date filtering, search and sort."""

        return await self.lead_repository.list_leads(
            clinic_id=clinic_id,
            stage=stage,
            assigned_to=assigned_to,
            source=source,
            search=search,
            start_date=start_date,
            end_date=end_date,
            sort=sort,
            order=order,
            offset=offset,
            limit=limit,
        )

    async def update_lead(self, clinic_id: UUID, lead_id: UUID, payload: LeadUpdate) -> Lead:
        """Update lead details or stage."""

        lead = await self.get_lead(clinic_id, lead_id, lock=True)
        update_data = payload.model_dump(exclude_unset=True)
        expected = update_data.pop("expected_updated_at", None)
        if expected is not None and not _same_moment(expected, lead.updated_at):
            raise LeadChangedElsewhereError(LeadChangedElsewhereError.message)
        if lead.converted_patient_id is not None and update_data:
            raise LeadValidationError(CONVERTED_IS_READ_ONLY)

        target_stage = update_data.get("stage", lead.stage)
        target_reason = update_data.get("lost_reason", lead.lost_reason)
        target_remark = update_data.get("lost_remark", lead.lost_remark)
        # Check the reason when this request marks the lead lost or changes
        # its reason or remark. A lead marked lost before reasons existed has
        # none; editing its notes or phone must still work.
        sets_lost = (
            update_data.get("stage") == LeadStage.LOST and lead.stage != LeadStage.LOST
        ) or bool({"lost_reason", "lost_remark"} & set(update_data))
        if sets_lost and target_stage == LeadStage.LOST:
            if target_reason is None:
                raise LeadPayloadValidationError("lost_reason is required when stage is 'lost'.")
            if target_reason.value == "other" and not target_remark:
                raise LeadPayloadValidationError(
                    "lost_remark is required when lost_reason is 'other'."
                )
        if target_stage != LeadStage.LOST:
            update_data.update(lost_reason=None, lost_remark=None)

        # Only a new choice is checked: the lead of a colleague who left stays editable.
        if payload.assigned_to is not None and payload.assigned_to != lead.assigned_to:
            if not await self.user_repository.is_active_member(payload.assigned_to, clinic_id):
                raise LeadValidationError(ASSIGNEE_NOT_FOUND)

        if not update_data:
            return lead

        updated = await self.lead_repository.update(lead, update_data)
        await self.lead_repository.session.commit()
        return updated

    async def convert_lead_to_patient(
        self,
        clinic_id: UUID,
        lead_id: UUID,
        age: int | None = None,
        date_of_birth: date | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> tuple[Lead, Patient]:
        """Convert a lead into an active patient record in the service layer.

        The new patient needs an age or a date of birth (#87 rule, CRM batch 2);
        a lead has neither, so the caller sends one of them."""

        if age is None and date_of_birth is None:
            raise LeadValidationError(AGE_OR_DOB_REQUIRED)

        # Locked: of two conversions at the same moment the second one waits,
        # then finds the lead converted.
        lead = await self.get_lead(clinic_id, lead_id, lock=True)
        if lead.stage == LeadStage.CONVERTED or lead.converted_patient_id is not None:
            raise LeadAlreadyConvertedError(lead)
        first, last = patient_names_for(lead.name, first_name, last_name)

        patient_data = {
            "clinic_id": clinic_id,
            "first_name": first,
            "last_name": last,
            # A stored number is already E.164; an old one that could not be
            # read by the migration is copied as it was.
            "phone": normalize_phone(lead.phone) or lead.phone,
            "status": PatientStatus.ACTIVE,
            "age": age,
            "date_of_birth": date_of_birth,
            "referral_source": REFERRAL_SOURCE.get(lead.source) if lead.source else None,
        }
        patient = await self.patient_repository.create(patient_data)

        updated_lead = await self.lead_repository.update(
            lead,
            {
                "stage": LeadStage.CONVERTED,
                "converted_patient_id": patient.id,
                "lost_reason": None,
                "lost_remark": None,
            },
        )
        await self.lead_repository.session.commit()

        return updated_lead, patient

    async def delete_lead(
        self, clinic_id: UUID, lead_id: UUID, deleted_by: UUID | None = None
    ) -> None:
        """Delete a lead record for the clinic."""

        lead = await self.get_lead(clinic_id, lead_id)
        await self.lead_repository.delete(lead, deleted_by=deleted_by)
        await self.lead_repository.session.commit()
