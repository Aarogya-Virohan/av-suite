"""Clinic + owner + memberships, shared by the Control Center and by payments.

One place creates these rows so the two callers cannot drift. No entitlement is
added here: each caller decides which tools the clinic gets. Nothing is
committed; the caller owns the transaction.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.organization import OrganizationRole
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.organization import Organization, OrganizationMembership
from app.models.user import User


async def create_clinic_with_admin(
    db: AsyncSession,
    *,
    clinic_fields: dict[str, Any],
    owner_fields: dict[str, Any],
    organization: Organization | None = None,
) -> tuple[Clinic, User]:
    """Create a clinic and its admin user, then flush.

    Without `organization` the clinic gets its own (ORM event) and the user is
    its ORG_OWNER; with one, the clinic joins it and the user is ORG_ADMIN.
    `owner_fields` must hold email and password_hash, never a plain password.
    """
    clinic = Clinic(
        **clinic_fields,
        **({"organization_id": organization.id} if organization is not None else {}),
    )
    db.add(clinic)
    await db.flush()

    owner = User(clinic_id=clinic.id, role=UserRole.ADMIN, **owner_fields)
    db.add(owner)
    await db.flush()
    db.add_all(
        [
            Membership(user_id=owner.id, clinic_id=clinic.id, role=UserRole.ADMIN),
            OrganizationMembership(
                user_id=owner.id,
                organization_id=clinic.organization_id,
                role=(
                    OrganizationRole.ORG_OWNER
                    if organization is None
                    else OrganizationRole.ORG_ADMIN
                ),
            ),
        ]
    )
    await db.flush()
    return clinic, owner
