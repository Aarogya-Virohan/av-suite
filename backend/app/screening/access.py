"""Who may hold the clinical screening capabilities (S-D-036, closes S-L-008).

The pilot consent text tells patients that front desk staff cannot see their
answers or scores. `screening.view` and `screening.refer` show answers,
so granting either (any scope other than none) follows these rules:

- therapist: always allowed.
- front desk: never.
- admin: only the clinic owner (services/clinic_owner.clinic_owner_id) may
  switch it on for an admin, themselves included (S-D-044, 19 Dec 2026).
  Anyone else gets 403 OWNER_ONLY. Every change is audited.

Only changes are checked. Revoking (scope none) is always allowed, and an
override that already exists unchanged is not re-checked, so saving other
permissions for a user does not fail.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.permission import CapabilityScope
from app.enums.user import UserRole

CLINICAL_CAPABILITIES: frozenset[str] = frozenset({"screening.view", "screening.refer"})


def _deny(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": code, "message": message})


def clinical_grants(requested: Iterable, existing: Iterable) -> list[str]:
    """Capability keys this request newly grants (or widens) for clinical data."""
    before = {e.capability_key: CapabilityScope(e.scope) for e in existing}
    out = []
    for p in requested:
        if p.capability_key not in CLINICAL_CAPABILITIES:
            continue
        scope = CapabilityScope(p.scope)
        if scope == CapabilityScope.NONE or before.get(p.capability_key) == scope:
            continue
        out.append(p.capability_key)
    return sorted(out)


async def check_clinical_grant(
    db: AsyncSession,
    *,
    clinic_id: uuid.UUID,
    actor_id: uuid.UUID,
    target_id: uuid.UUID,
    target_role: UserRole | str | None,
    requested: Iterable,
    existing: Iterable,
) -> None:
    """Raise 403 when the request would give clinical screening access to the wrong person."""
    keys = clinical_grants(list(requested), list(existing))
    if not keys:
        return
    role = UserRole(target_role) if target_role is not None else None
    if role == UserRole.THERAPIST:
        return
    if role == UserRole.ADMIN:
        await check_owner_gives(db, clinic_id=clinic_id, actor_id=actor_id)
        return
    raise _deny(
        "SCREENING_CLINICAL_ROLE",
        "Screening results can only be shown to treating providers, not to front desk staff.",
    )


async def check_owner_gives(db: AsyncSession, *, clinic_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    """403 OWNER_ONLY unless the actor is the clinic owner (S-D-044). Called only
    for a real change that switches answers on for an admin."""

    from app.models.clinic import Clinic
    from app.services.clinic_owner import clinic_owner_id

    clinic = await db.get(Clinic, clinic_id)
    if clinic is not None and await clinic_owner_id(db, clinic) == actor_id:
        return
    raise _deny("OWNER_ONLY", "Only the clinic owner can give this access.")
