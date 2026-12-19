"""Who is "the owner" of a clinic: its admin who is also the organization
owner; else its oldest admin. One rule for the owner password reset and for
the owner name shown in the Control Center."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.organization import OrganizationRole
from app.enums.user import UserRole
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.services.person_name import format_person_name


async def clinic_owner_id(db: AsyncSession, clinic: Any) -> UUID | None:
    return await db.scalar(
        select(User.id)
        .join(Membership, Membership.user_id == User.id)
        .outerjoin(
            OrganizationMembership,
            and_(
                OrganizationMembership.user_id == User.id,
                OrganizationMembership.organization_id == clinic.organization_id,
            ),
        )
        .where(Membership.clinic_id == clinic.id, Membership.role == UserRole.ADMIN)
        .order_by(
            (OrganizationMembership.role == OrganizationRole.ORG_OWNER).desc().nulls_last(),
            Membership.created_at,
            User.id,
        )
        .limit(1)
    )


async def clinic_owner_name(db: AsyncSession, clinic: Any) -> str | None:
    owner_id = await clinic_owner_id(db, clinic)
    if owner_id is None:
        return None
    row = (
        await db.execute(
            select(User.name_prefix, User.first_name, User.last_name).where(User.id == owner_id)
        )
    ).one()
    return format_person_name(*row) or None


async def clinic_owner_prefix(db: AsyncSession, clinic: Any) -> str | None:
    owner_id = await clinic_owner_id(db, clinic)
    if owner_id is None:
        return None
    return await db.scalar(select(User.name_prefix).where(User.id == owner_id))


# The owner sees screening answers while the Psychosocial Screening tool is on
# and no stored row says otherwise (lane OWNER-ACCESS). The admin template does
# not hold these keys, so another admin has them only when the owner gives them.
OWNER_SCREENING_KEYS: tuple[str, ...] = ("screening.view", "screening.refer")

OWNER_PROTECTED = {
    "code": "OWNER_PROTECTED",
    "message": "Only the clinic owner can change this account.",
}


async def add_owner_defaults(
    db: AsyncSession, clinic: Any, by_user: dict, user_ids: Any = None
) -> UUID | None:
    """Give the clinic owner, among `user_ids` (None = everyone), the owner keys
    where no row is stored in `by_user` (user id -> stored rows). One query. The
    only place that adds them, for both loaders (get_permission_context and
    overrides_by_user). Returns the owner id."""

    from app.enums.permission import CapabilityScope

    owner_id = await clinic_owner_id(db, clinic)
    if owner_id is None or (user_ids is not None and owner_id not in user_ids):
        return owner_id
    rows = by_user.setdefault(owner_id, {})
    for key in OWNER_SCREENING_KEYS:
        rows.setdefault(key, CapabilityScope.ALL)
    return owner_id


async def refuse_if_owner(db: AsyncSession, clinic: Any, actor_id: UUID, target_id: UUID) -> None:
    """403 OWNER_PROTECTED when someone other than the owner changes the owner's account."""

    from fastapi import HTTPException

    if actor_id == target_id:
        return
    if await clinic_owner_id(db, clinic) == target_id:
        raise HTTPException(status_code=403, detail=dict(OWNER_PROTECTED))
