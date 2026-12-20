"""L-PERM: read and write a user's access areas and additional permissions.

Only the items named in a request are written, so a save never widens or
narrows anything the admin did not switch (decision 8).
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access_areas import (
    ADDITIONAL,
    AREAS,
    INHERITED_KEYS,
    ITEMS,
    ROLE_DEFAULTS,
    ROLE_SCOPES,
    SCREENING_ITEM,
    SUPPORT_KEYS,
    AccessItem,
    available_for,
    grantable_to,
    not_standard,
    shown_for,
)
from app.core.rbac import resolve_capability_scope
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.membership import Membership
from app.models.user import User
from app.repositories.audit import AuditLogRepository
from app.repositories.user_permission import UserPermissionRepository
from app.services.audit import AuditLogService

Overrides = Mapping[str, CapabilityScope]


def _held(role: UserRole, key: str, overrides: Overrides) -> bool:
    return resolve_capability_scope(role, key, overrides) != CapabilityScope.NONE


def item_state(role: UserRole, item: AccessItem, overrides: Overrides) -> str:
    """on = holds the whole bundle, off = none of it, partial = some of it."""

    if not available_for(item.key, role.value):
        return "off"
    held = [_held(role, key, overrides) for key in item.bundle]
    if all(held):
        return "on"
    # A key another switched-on item also writes does not count against this one.
    for other, support in SUPPORT_KEYS.items():
        if other != item.key and all(_held(role, k, overrides) for k in ITEMS[other].bundle):
            held = [h for key, h in zip(item.bundle, held) if key not in support]
    return "partial" if any(held) else "off"


def access_states(role: UserRole | str, overrides: Overrides) -> dict[str, str]:
    role = UserRole(role)
    return {key: item_state(role, item, overrides) for key, item in ITEMS.items()}


def describe_items(
    role: UserRole | str,
    overrides: Overrides,
    *,
    viewer_is_owner: bool = True,
    locked: bool = False,
) -> dict[str, list[dict]]:
    """`can_change` per item: false for every item when the account is locked
    (the clinic owner's account seen by someone else), and false for "See
    screening answers" of an admin when the viewer is not the clinic owner
    (S-D-044; switching it off stays possible)."""
    role = UserRole(role)
    defaults = ROLE_DEFAULTS.get(role.value, frozenset())

    def one(item: AccessItem) -> dict:
        available = available_for(item.key, role.value)
        owner_only = item.key == SCREENING_ITEM and role == UserRole.ADMIN and not viewer_is_owner
        return {
            "can_change": not locked and not owner_only,
            "key": item.key,
            "label": item.label,
            "description": item.description,
            "state": item_state(role, item, overrides),
            "available": available,
            "note": None if available else "Not available for front desk",
            "standard": item.key in defaults,
        }

    return {
        "areas": [one(i) for i in AREAS],
        "additional": [
            one(i)
            for i in ADDITIONAL
            if shown_for(i.key, role.value) or item_state(role, i, overrides) != "off"
        ],
    }


def validate_changes(role: UserRole, changes: Mapping[str, bool]) -> None:
    unknown = [k for k in changes if k not in ITEMS]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={"code": "UNKNOWN_ACCESS_ITEM", "message": "That access option is not known. Reload the page and try again."},
        )
    if any(on and not available_for(k, role.value) for k, on in changes.items()):
        raise HTTPException(
            status_code=422,
            detail={"code": "NOT_AVAILABLE_FOR_ROLE", "message": "This is not available for front desk."},
        )
    if any(on and not grantable_to(k, role.value) for k, on in changes.items()):
        raise HTTPException(
            status_code=422,
            detail={"code": "ADMIN_ONLY", "message": "Only an admin can have this. Choose the admin role to give it."},
        )


def rows_for_changes(role: UserRole, overrides: Overrides, changes: Mapping[str, bool]) -> dict[str, CapabilityScope]:
    """The rows to write so that exactly the items in `changes` are on or off."""

    before = access_states(role, overrides)
    wanted_on = {k for k, s in before.items() if s == "on"}
    wanted_on = (wanted_on - {k for k, on in changes.items() if not on}) | {k for k, on in changes.items() if on}

    kept: set[str] = set()
    for key in wanted_on:
        kept.update(ITEMS[key].bundle)
        kept.update(SUPPORT_KEYS.get(key, {}))

    rows: dict[str, CapabilityScope] = {}
    for key, on in changes.items():
        if not available_for(key, role.value):
            continue
        bundle = {**ITEMS[key].bundle, **SUPPORT_KEYS.get(key, {})}
        for cap, scope in bundle.items():
            if on:
                rows[cap] = CapabilityScope(ROLE_SCOPES.get((key, role.value), scope))
            elif cap not in kept:
                rows[cap] = CapabilityScope.NONE
    return rows


def pinned_inherited_rows(
    role: UserRole, before: Overrides, after: Overrides
) -> dict[str, CapabilityScope]:
    """Explicit "none" for a newer key that would otherwise switch on only
    because its parent was switched on (additional permissions are never
    implied by an area)."""

    return {
        key: CapabilityScope.NONE
        for key in INHERITED_KEYS
        if key not in after
        and resolve_capability_scope(role, key, before) == CapabilityScope.NONE
        and resolve_capability_scope(role, key, after) != CapabilityScope.NONE
    }


async def ensure_manager_remains(db: AsyncSession, clinic_id: UUID) -> None:
    """At least one active admin must still be able to manage staff and access."""

    from app.core.tool_access import overrides_by_user

    admins = (
        await db.scalars(
            select(User.id)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.clinic_id == clinic_id,
                Membership.role == UserRole.ADMIN,
                User.is_active.is_(True),
            )
        )
    ).all()
    overrides = await overrides_by_user(db, clinic_id, admins)
    for admin_id in admins:
        rows = overrides.get(admin_id, {})
        if all(_held(UserRole.ADMIN, k, rows) for k in ("permissions.edit", "users.edit")):
            return
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "LAST_ACCESS_MANAGER",
            "message": "At least one admin needs to be able to manage staff and access.",
        },
    )


async def _check_screening_grant(
    db: AsyncSession,
    clinic_id: UUID,
    actor_id: UUID,
    target_id: UUID,
    role: UserRole,
    overrides: Overrides,
) -> None:
    """S-D-036: needs the Psychosocial Screening tool on."""

    from app.core.tool_access import tools_state

    if not tools_state(role, overrides)["psycho-social-screening"]:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "SCREENING_TOOL_OFF",
                "message": "Switch on Psychosocial Screening under Tool access first.",
            },
        )


async def apply_access(
    db: AsyncSession,
    *,
    clinic_id: UUID,
    actor_id: UUID,
    target_id: UUID,
    target_role: UserRole | str,
    changes: Mapping[str, bool],
    standard: bool = False,
    audit: bool = True,
) -> list[dict[str, str]]:
    """Switch the named items on or off. Caller commits. Returns what changed."""

    from app.core.tool_access import overrides_by_user

    role = UserRole(target_role)
    validate_changes(role, changes)
    overrides = (await overrides_by_user(db, clinic_id, [target_id])).get(target_id, {})
    before = access_states(role, overrides)

    rows = rows_for_changes(role, overrides, changes)
    if changes.get(SCREENING_ITEM) and before[SCREENING_ITEM] != "on":
        await _check_screening_grant(db, clinic_id, actor_id, target_id, role, overrides)
        if role == UserRole.ADMIN:
            # S-D-044: only the clinic owner gives an admin a patient's answers.
            from app.screening.access import check_owner_gives

            await check_owner_gives(db, clinic_id=clinic_id, actor_id=actor_id)
    rows.update(pinned_inherited_rows(role, overrides, {**overrides, **rows}))
    repo = UserPermissionRepository(db)
    for key, scope in rows.items():
        if overrides.get(key) == scope:
            continue
        await repo.set_override(
            clinic_id=clinic_id, user_id=target_id, capability_key=key, scope=scope, granted_by=actor_id
        )
    after = access_states(role, {**overrides, **rows})
    changed = [
        {"label": ITEMS[k].label, "before": before[k], "after": after[k]}
        for k in ITEMS
        if before[k] != after[k]
    ]
    if role == UserRole.ADMIN:
        await db.flush()
        await ensure_manager_remains(db, clinic_id)
    if changed and audit:
        await AuditLogService(AuditLogRepository(db)).log_event(
            clinic_id=clinic_id,
            user_id=actor_id,
            action="set_access",
            entity_type="user_permissions",
            entity_id=target_id,
            details={"target_user_id": str(target_id), "access": changed, "standard": standard},
        )
    return changed


def standard_changes(role: UserRole | str, overrides: Overrides) -> dict[str, bool]:
    """Items whose state differs from the standard of the role. Items that
    already match are left exactly as they are."""

    role = UserRole(role)
    defaults = ROLE_DEFAULTS.get(role.value, frozenset())
    states = access_states(role, overrides)
    changes: dict[str, bool] = {}
    for key in ITEMS:
        if not_standard(key, role.value) or not grantable_to(key, role.value):
            continue
        want = key in defaults
        if states[key] != ("on" if want else "off"):
            changes[key] = want
    return changes
