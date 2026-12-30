"""Read-only helpers for the clinic's Audit Log screen (AUD-UI).

Two jobs, both reads:
  * ``key_actions_clause`` is the filter behind the default "key actions" view,
    applied in SQL so paging and the total stay correct.
  * ``build_contexts`` looks up the names and document numbers a plain-language
    row needs. Every record lookup is limited to the caller's clinic.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import and_, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.billing import Invoice, Payment
from app.models.booking import AppointmentRequest
from app.models.clinic import Clinic
from app.models.clinic_fee_item import ClinicFeeItem
from app.models.document import PatientDocument
from app.models.lead import Lead
from app.models.membership import Membership
from app.models.patient import Patient
from app.models.prescription import Prescription
from app.models.psychosocial import PsychosocialReferralContact
from app.models.user import User
from app.schemas.audit import AuditContext, AuditDiscount
from app.services.patient_number import format_patient_id

# Actions that are always in the key view, whatever they were done to.
KEY_ACTIONS = (
    "password_change",
    "password_reset",
    "delete",
    "delete_user",
    "void",
    "download",
    "export",
    "set_tool_access",
    "set_access",
    "grant_permission",
    "revoke_permission",
    "psychosocial.data_deleted",
    "psychosocial.report_generated",
    "psychosocial.report_shared",
    "psychosocial.aggregates_exported",
)

# Entity types whose entity_id is a user of the clinic (written by the server
# after it checked the membership), so a removed colleague still has a name.
_USER_ENTITIES = ("user", "users", "user_permissions")


def _amount(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) if value is not None else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


async def _discount_edits(
    session: AsyncSession, clinic_id: UUID, invoice_ids: Iterable[UUID] | None = None
) -> dict[UUID, dict[str, Any]]:
    """For every invoice whose discount was edited later: the values it had
    before the first such edit, which are the ones it was created with."""

    statement = (
        select(AuditLog.entity_id, AuditLog.details)
        .where(
            AuditLog.clinic_id == clinic_id,
            AuditLog.entity_type == "invoice",
            AuditLog.action == "update",
            or_(
                AuditLog.details[("changes", "discount_amount")].as_string().is_not(None),
                AuditLog.details[("changes", "discount_percent")].as_string().is_not(None),
            ),
        )
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    if invoice_ids is not None:
        statement = statement.where(AuditLog.entity_id.in_(list(invoice_ids)))
    original: dict[UUID, dict[str, Any]] = {}
    for invoice_id, details in (await session.execute(statement)).all():
        changes = (details or {}).get("changes") or {}
        seen = original.setdefault(invoice_id, {})
        for field in ("discount_amount", "discount_percent"):
            if field in changes and field not in seen:
                seen[field] = changes[field][0]
    return original


async def key_actions_clause(session: AsyncSession, clinic_id: UUID):
    """SQL condition for the key view: password changes and resets, discounts,
    deletes, voids and cancellations, downloads, exports and shared reports, and changes to
    users, permissions and tool access."""

    edits = await _discount_edits(session, clinic_id)
    # An invoice whose discount amount was never edited was created with the
    # discount it has now; an edited one was created with the old value of the
    # first edit.
    amount_edited = [i for i, values in edits.items() if "discount_amount" in values]
    created_with_discount = [
        i for i in amount_edited if _amount(edits[i]["discount_amount"]) > 0
    ]
    unedited = select(Invoice.id).where(Invoice.clinic_id == clinic_id, Invoice.discount_amount > 0)
    if amount_edited:
        unedited = unedited.where(Invoice.id.not_in(amount_edited))

    return or_(
        AuditLog.action.in_(KEY_ACTIONS),
        and_(AuditLog.action == "create", AuditLog.entity_type == "user"),
        and_(
            AuditLog.entity_type == "invoice",
            AuditLog.action == "update",
            or_(
                AuditLog.details[("changes", "discount_amount")].as_string().is_not(None),
                AuditLog.details[("changes", "status", 1)].as_string() == "cancelled",
            ),
        ),
        and_(
            AuditLog.entity_type == "invoice",
            AuditLog.action == "create",
            or_(
                AuditLog.entity_id.in_(unedited),
                AuditLog.entity_id.in_(created_with_discount) if created_with_discount else false(),
            ),
        ),
    )


def _uuid(value: Any) -> UUID | None:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _walk_uuids(value: Any) -> Iterable[UUID]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk_uuids(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_uuids(item)
    else:
        found = _uuid(value)
        if found:
            yield found


def _full_name(first: str | None, last: str | None) -> str:
    return f"{first or ''} {last or ''}".strip()


async def _rows(session: AsyncSession, model, clinic_id: UUID, ids: set[UUID]) -> dict[UUID, Any]:
    """Rows of one clinic-owned table by id, soft-deleted ones included (the
    log must still name what was deleted)."""

    if not ids:
        return {}
    result = await session.scalars(
        select(model).where(model.clinic_id == clinic_id, model.id.in_(ids))
    )
    return {row.id: row for row in result.all()}


def _text(value: Any) -> str | None:
    return None if value is None else str(getattr(value, "value", value))


async def build_contexts(
    session: AsyncSession, clinic: Clinic, logs: list[AuditLog]
) -> dict[UUID, AuditContext]:
    """Names and numbers for a page of audit rows, keyed by audit row id."""

    if not logs:
        return {}
    clinic_id = clinic.id

    wanted: dict[str, set[UUID]] = {}
    referenced: set[UUID] = set()
    for log in logs:
        details = log.details or {}
        referenced.update(_walk_uuids(details))
        if log.entity_id:
            wanted.setdefault(log.entity_type, set()).add(log.entity_id)
        for key, entity in (("invoice_id", "invoice"), ("payment_id", "payment"), ("patient_id", "patient")):
            found = _uuid(details.get(key))
            if found:
                wanted.setdefault(entity, set()).add(found)

    payments = await _rows(session, Payment, clinic_id, wanted.get("payment", set()))
    invoice_ids = wanted.get("invoice", set()) | {p.invoice_id for p in payments.values()}
    invoices = await _rows(session, Invoice, clinic_id, invoice_ids)
    leads = await _rows(session, Lead, clinic_id, wanted.get("lead", set()))
    form_requests = await _rows(
        session, AppointmentRequest, clinic_id, wanted.get("appointment_request", set())
    )
    appointments = await _rows(session, Appointment, clinic_id, wanted.get("appointment", set()))
    documents = await _rows(session, PatientDocument, clinic_id, wanted.get("document", set()))
    prescriptions = await _rows(session, Prescription, clinic_id, wanted.get("prescription", set()))
    fee_items = await _rows(session, ClinicFeeItem, clinic_id, wanted.get("fee_item", set()))
    contacts = await _rows(
        session, PsychosocialReferralContact, clinic_id,
        wanted.get("psychosocial_referral_contact", set()),
    )

    patient_ids = wanted.get("patient", set()) | referenced
    for owned in (payments, invoices, appointments, documents, prescriptions):
        patient_ids |= {row.patient_id for row in owned.values()}
    patients = await _rows(session, Patient, clinic_id, patient_ids)

    # Users: colleagues of this clinic, whoever acted in these rows, and the
    # accounts these rows are about. Nobody else's name can be pulled in.
    actors = {log.user_id for log in logs if log.user_id}
    targets = {log.entity_id for log in logs if log.entity_type in _USER_ENTITIES and log.entity_id}
    user_ids = actors | targets | referenced
    users: dict[UUID, str] = {}
    if user_ids:
        members = select(Membership.user_id).where(Membership.clinic_id == clinic_id)
        result = await session.execute(
            select(User.id, User.first_name, User.last_name, User.email).where(
                User.id.in_(user_ids),
                or_(User.id.in_(actors | targets), User.id.in_(members)),
            )
        )
        for user_id, first, last, email in result.all():
            users[user_id] = _full_name(first, last) or email

    def patient_label(patient_id: UUID | None) -> str | None:
        patient = patients.get(patient_id) if patient_id else None
        if patient is None:
            return None
        name = _full_name(patient.first_name, patient.last_name)
        number = format_patient_id(clinic.code, patient.display_number)
        return f"{name} ({number})" if number else name

    created_invoices = {
        log.entity_id for log in logs
        if log.entity_type == "invoice" and log.action == "create" and log.entity_id
    }
    edits = await _discount_edits(session, clinic_id, created_invoices) if created_invoices else {}

    contexts: dict[UUID, AuditContext] = {}
    for log in logs:
        details = log.details or {}
        entity = log.entity_type
        entity_id = log.entity_id
        patient_id = _uuid(details.get("patient_id"))
        record: str | None = None
        target: str | None = None
        scheduled_at = None
        discount: AuditDiscount | None = None

        if entity == "patient":
            patient_id = patient_id or entity_id
        elif entity == "invoice":
            invoice = invoices.get(entity_id)
            if invoice:
                record, patient_id = invoice.invoice_number, invoice.patient_id
                if details.get("kind") == "receipt":
                    payment = payments.get(_uuid(details.get("payment_id")))
                    target = payment.receipt_number if payment else None
                if log.action == "create":
                    original = edits.get(entity_id, {})
                    amount = original.get("discount_amount", invoice.discount_amount)
                    if _amount(amount) > 0:
                        discount = AuditDiscount(
                            amount=str(amount),
                            percent=_text(original.get("discount_percent", invoice.discount_percent)),
                            reason=details.get("discount_reason"),
                        )
        elif entity == "payment":
            payment = payments.get(entity_id)
            invoice = invoices.get(payment.invoice_id if payment else _uuid(details.get("invoice_id")))
            record = payment.receipt_number if payment else None
            target = invoice.invoice_number if invoice else None
            patient_id = payment.patient_id if payment else patient_id
        elif entity == "lead":
            lead = leads.get(entity_id)
            record = lead.name if lead else None
        elif entity == "appointment_request":
            form_request = form_requests.get(entity_id)
            record = form_request.name if form_request else None
        elif entity == "appointment":
            appointment = appointments.get(entity_id)
            if appointment:
                patient_id, scheduled_at = appointment.patient_id, appointment.scheduled_at
        elif entity == "document":
            document = documents.get(entity_id)
            if document:
                patient_id = document.patient_id
            # The category only: a document's label and notes stay out of the log.
            record = _text(document.category) if document else details.get("category")
        elif entity == "prescription":
            prescription = prescriptions.get(entity_id)
            if prescription:
                record, patient_id = prescription.number, prescription.patient_id
        elif entity == "fee_item":
            item = fee_items.get(entity_id)
            record = item.name if item else details.get("name")
        elif entity == "package":
            # As it was called at that moment; a deleted package has no row left.
            record = details.get("name")
        elif entity == "psychosocial_referral_contact":
            contact = contacts.get(entity_id)
            record = contact.name if contact else details.get("name")
        elif entity in _USER_ENTITIES:
            target = users.get(entity_id) or details.get("deleted_user_email") or details.get("target_email")

        names: dict[str, str] = {}
        for found in set(_walk_uuids(details)):
            label = users.get(found) or patient_label(found)
            if label:
                names[str(found)] = label

        if log.user_id:
            actor = users.get(log.user_id) or "A former user"
        elif log.action == "form_received":
            actor = "The patient"
        elif details.get("by") == "av_support":
            actor = "AV support"
        elif log.action in ("psychosocial.report_opened", "psychosocial.report_locked"):
            actor = "Someone with the report link"
        elif log.action.startswith("psychosocial.") and patient_id:
            actor = "The patient"
        else:
            actor = "System"

        contexts[log.id] = AuditContext(
            actor=actor,
            record=record,
            patient=patient_label(patient_id),
            target=target,
            scheduled_at=scheduled_at,
            discount=discount,
            names=names,
        )
    return contexts
