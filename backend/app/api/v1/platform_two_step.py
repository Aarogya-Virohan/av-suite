"""AV support: switch two-step sign-in off for a clinic user who lost the phone
(lane AUTH-b). A reason is required. Every session of the person ends.
Separate from platform_clinic_admin.py on purpose.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.core.client_ip import trusted_client_ip
from app.core.dependencies import SessionDep
from app.core.platform_rbac import require_platform_permission
from app.enums.user import UserRole
from app.exceptions import BaseAppException
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.platform import PlatformOperator
from app.models.user import User
from app.schemas.envelope import ResponseEnvelope
from app.services import two_step
from app.services.credentials import add_audit
from app.services.platform_audit import record_platform_audit

router = APIRouter()


class ResetBody(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip(cls, value):
        # A reason of spaces only must fail the length check (422).
        return value.strip() if isinstance(value, str) else value


@router.get("/clinics/{clinic_id}/two-step", response_model=ResponseEnvelope[dict[str, Any]])
async def clinic_two_step_people(
    clinic_id: UUID,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    """Who in this clinic has two-step on (names and emails only, no patient data)."""
    clinic = await db.get(Clinic, clinic_id)
    if clinic is None:
        raise BaseAppException("Clinic not found", "NOT_FOUND", 404)
    rows = (
        await db.execute(
            select(User.id, User.email, User.first_name, User.last_name, Membership.role, User.mfa_enabled)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.clinic_id == clinic.id, Membership.role != UserRole.PATIENT)
            .order_by(User.email)
        )
    ).all()
    people = [
        {"id": r[0], "email": r[1], "name": " ".join(x for x in (r[2], r[3]) if x), "role": r[4].value, "on": bool(r[5])}
        for r in rows
    ]
    return {"data": {"clinic_policy": clinic.mfa_policy, "people": jsonable_encoder(people)}, "meta": {}}


@router.post("/clinics/{clinic_id}/users/{user_id}/two-step/reset", response_model=ResponseEnvelope[dict[str, Any]])
async def reset_two_step(
    clinic_id: UUID,
    user_id: UUID,
    body: ResetBody,
    request: Request,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    clinic = await db.get(Clinic, clinic_id)
    if clinic is None:
        raise BaseAppException("Clinic not found", "NOT_FOUND", 404)
    # Patients are never visible to AV support: a patient answers like a stranger.
    member = await db.scalar(
        select(Membership.id).where(
            Membership.clinic_id == clinic.id,
            Membership.user_id == user_id,
            Membership.role != UserRole.PATIENT,
        )
    )
    if member is None:
        raise BaseAppException("User not found", "NOT_FOUND", 404)

    target = await db.scalar(
        select(User).where(User.id == user_id).with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    was_on = bool(target.mfa_enabled or target.mfa_secret)
    if not was_on:
        return {"data": {"user_id": str(target.id), "was_on": False}, "meta": {}}
    await two_step.end_sessions_and_switch_off(db, target)

    record_platform_audit(
        db,
        operator_id=actor.id,
        action="clinic.user_two_step_reset",
        target_type="clinic",
        target_id=clinic.id,
        reason=body.reason.strip(),
        ip=trusted_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        details=jsonable_encoder({"user": {"id": target.id, "email": target.email}, "was_on": was_on}),
        organization_id=clinic.organization_id,
        clinic_id=clinic.id,
    )
    add_audit(
        db, clinic_id=clinic.id, user_id=None, action="two_step_reset", entity_id=target.id,
        details={"by": "av_support", "target_email": target.email, "was_on": was_on},
    )
    await db.flush()
    return {"data": {"user_id": str(target.id), "was_on": was_on}, "meta": {}}
