"""Requests for a new link (founder decision, 6 Dec 2026).

A screener link works for 24 hours. If the answers were not sent in that
time, the patient can ask the clinic for a new one from the same page. The
clinic approves, which gives the same assignment another 24 hours (the
patient's link and saved answers stay), or declines. One pending request per
link.
"""

from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.patient import Patient
from app.models.psychosocial import PsychosocialAssignment, PsychosocialLinkRequest
from app.services import psychosocial as svc


async def pending_for(db: AsyncSession, assignment_id: uuid.UUID) -> PsychosocialLinkRequest | None:
    return await db.scalar(
        select(PsychosocialLinkRequest).where(
            PsychosocialLinkRequest.assignment_id == assignment_id,
            PsychosocialLinkRequest.status == "pending",
        )
    )


async def _lock_assignment(db: AsyncSession, assignment_id: uuid.UUID) -> PsychosocialAssignment:
    """Row lock: two taps, or a tap during a staff action, run one after the other."""
    locked = await db.scalar(
        select(PsychosocialAssignment)
        .where(PsychosocialAssignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert locked is not None
    return locked


async def ask(db: AsyncSession, token: str) -> PsychosocialLinkRequest:
    """Patient side. Asking again while a request is open changes nothing."""
    found = await svc.resolve_token(db, token, allow_expired=True)
    assignment = await _lock_assignment(db, found.id)
    # Re-checked under the lock: submitted or cancelled in the meantime.
    assignment = await svc.resolve_token(db, token, allow_expired=True)
    if svc.aware(assignment.expires_at) > svc.utcnow():
        raise svc.error(
            status.HTTP_409_CONFLICT,
            "LINK_STILL_ACTIVE",
            "This link is working. Please open it again.",
        )
    existing = await pending_for(db, assignment.id)
    if existing is not None:
        return existing
    request = PsychosocialLinkRequest(
        id=uuid.uuid4(),
        clinic_id=assignment.clinic_id,
        patient_id=assignment.patient_id,
        assignment_id=assignment.id,
        status="pending",
        requested_at=svc.utcnow(),
    )
    db.add(request)
    await db.commit()
    await svc.audit(
        db,
        clinic_id=assignment.clinic_id,
        user_id=None,
        action="psychosocial.new_link_requested",
        entity_type="psychosocial_assignment",
        entity_id=assignment.id,
        details={"patient_id": str(assignment.patient_id)},
    )
    return request


async def list_pending(
    db: AsyncSession, *, clinic_id: uuid.UUID
) -> list[tuple[PsychosocialLinkRequest, PsychosocialAssignment, Patient]]:
    """Open requests of this clinic, longest waiting first."""
    rows = await db.execute(
        select(PsychosocialLinkRequest, PsychosocialAssignment, Patient)
        .join(PsychosocialAssignment, PsychosocialAssignment.id == PsychosocialLinkRequest.assignment_id)
        .join(Patient, Patient.id == PsychosocialLinkRequest.patient_id)
        .where(
            PsychosocialLinkRequest.clinic_id == clinic_id,
            PsychosocialLinkRequest.status == "pending",
            PsychosocialAssignment.clinic_id == clinic_id,
            PsychosocialAssignment.status == "active",
            Patient.clinic_id == clinic_id,
            Patient.deleted_at.is_(None),
        )
        .order_by(PsychosocialLinkRequest.requested_at, PsychosocialLinkRequest.id)
    )
    return [tuple(row) for row in rows.all()]


async def decide(
    db: AsyncSession, *, clinic_id: uuid.UUID, user_id: uuid.UUID, request_id: uuid.UUID, approve: bool
) -> tuple[PsychosocialLinkRequest, PsychosocialAssignment, Patient]:
    scoped = select(PsychosocialLinkRequest).where(
        PsychosocialLinkRequest.id == request_id,
        PsychosocialLinkRequest.clinic_id == clinic_id,
    )
    request = await db.scalar(scoped)
    if request is None:
        raise svc.error(status.HTTP_404_NOT_FOUND, "REQUEST_NOT_FOUND", "We could not find this request.")
    # Same lock order as the patient side: assignment first.
    assignment = await _lock_assignment(db, request.assignment_id)
    request = await db.scalar(scoped.with_for_update().execution_options(populate_existing=True))
    if request.status != "pending":
        raise svc.error(
            status.HTTP_409_CONFLICT, "REQUEST_ANSWERED", "This request has already been taken care of."
        )
    patient = await svc.get_patient(db, clinic_id, request.patient_id)
    now = svc.utcnow()
    if approve:
        consent = await svc.latest_consent(db, clinic_id, patient.id)
        if consent is not None and consent.status == "withdrawn":
            raise svc.error(
                status.HTTP_409_CONFLICT,
                "CONSENT_WITHDRAWN",
                "This patient has withdrawn consent, so the link cannot be opened again.",
            )
        if assignment.status != "active":
            raise svc.error(
                status.HTTP_409_CONFLICT, "NOT_ACTIVE", "This screening is already closed."
            )
        assignment.expires_at = now + svc.SCREENER_LINK_TTL
    request.status = "approved" if approve else "declined"
    request.decided_at = now
    request.decided_by = user_id
    await db.commit()
    await svc.audit(
        db,
        clinic_id=clinic_id,
        user_id=user_id,
        action="psychosocial.new_link_approved" if approve else "psychosocial.new_link_declined",
        entity_type="psychosocial_assignment",
        entity_id=assignment.id,
        details={"patient_id": str(patient.id)},
    )
    return request, assignment, patient
