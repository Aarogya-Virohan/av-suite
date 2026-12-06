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
