from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, func, select
from typing import List
from uuid import UUID
import logging

from app.core.database import get_db
from app.core.dependencies import (
    AuthenticatedContextDep,
    PermissionContextDep,
    get_current_user,
    require_capability,
)
from app.enums.permission import CapabilityScope
from app.models.user import User
from app.models.membership import Membership
from app.schemas.user import (
    AccessOptionsRead,
    StandardAccessRead,
    UserAccessRead,
    UserAccessUpdate,
    UserCreate,
    UserRead,
    UserToolsRead,
    UserToolsUpdate,
)
from app.core.access_areas import INHERITED_KEYS, ITEMS, ROLE_DEFAULTS, default_rows, not_standard
from app.core.access_service import (
    access_states,
    apply_access,
    describe_items,
    pinned_inherited_rows,
    standard_changes,
    validate_changes,
)
from app.core.tool_capabilities import ENFORCED_KEYS, TOOL_OF_KEY
from app.core.tool_access import (
    TOOL_LABELS,
    apply_tools,
    entitled_tools,
    overrides_by_user,
    tools_state,
    validate_tool_keys,
)
from app.core.security import get_password_hash_async
from app.schemas.envelope import ResponseEnvelope
from app.repositories.user_permission import UserPermissionRepository
from app.schemas.user_permission import UserPermissionRead, UserPermissionCreate
from app.models.user_permission import UserPermission
from app.enums.organization import OrganizationRole
from app.enums.user import UserRole
from app.models.organization import OrganizationMembership
from app.services.credentials import NO_STORE, add_audit, apply_temp_password, end_old_sign_in
from app.repositories.audit import AuditLogRepository
from app.services.audit import AuditLogService
from app.screening.access import check_clinical_grant
from app.services.audit import log_event_safely
from app.services.clinic_owner import clinic_owner_id, refuse_if_owner

logger = logging.getLogger(__name__)

router = APIRouter()

_EMAIL_TAKEN = {
    "code": "EMAIL_TAKEN",
    "message": "This email already has an AV Suite account. Use a different email.",
}


@router.get("", response_model=ResponseEnvelope[List[UserRead]], tags=["Users"])
async def list_users(
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("users.view")),
):
    """
    List all users/therapists in the clinic.
    """
    clinic_id = auth_context.clinic.id
    stmt = (
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.clinic_id == clinic_id)
        .order_by(User.created_at, User.id)
    )
    users = (await db.execute(stmt)).all()
    overrides = await overrides_by_user(db, clinic_id)
    owner_id = await clinic_owner_id(db, auth_context.clinic)
    
    # We must return dicts with 'name' since User doesn't have it.
    users_data = []
    for user, role in users:
        u_dict = {
            "id": user.id,
            "clinic_id": clinic_id,
            "name": f"{user.first_name} {user.last_name}".strip(),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "phone": user.phone,
            "role": role,
            "is_active": user.is_active,
            "tools": tools_state(role, overrides.get(user.id, {})),
            "must_change_password": bool(user.must_change_password),
            "is_owner": user.id == owner_id,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }
        users_data.append(u_dict)
        
    return ResponseEnvelope(data=users_data)


async def _removed_colleague(db: AsyncSession, clinic_id: UUID, user_id: UUID) -> User | None:
    """The account behind `user_id`, locked, when it is a former staff member of
    THIS clinic who works nowhere any more. None in every other case: a member
    of any workspace, an account made in another clinic, a patient login, or
    someone with a role in an organization (AV support handles those)."""
    user = await db.scalar(
        select(User)
        .where(User.id == user_id, User.clinic_id == clinic_id, User.role != UserRole.PATIENT)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if user is None:
        return None
    # Read after the lock, so of two people adding the same email only one gets through.
    if await db.scalar(select(Membership.id).where(Membership.user_id == user_id).limit(1)):
        return None
    if await db.scalar(
        select(OrganizationMembership.id).where(OrganizationMembership.user_id == user_id).limit(1)
    ):
        return None
    return user


@router.post("", response_model=ResponseEnvelope[UserRead], status_code=201, tags=["Users"])
async def create_user(
    payload: UserCreate,
    auth_context: AuthenticatedContextDep,
    perm_ctx: PermissionContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("users.create")),
):
    """
    Create a new user in the clinic.

    AUD-01: an email that already has an account (in any clinic) is a 409 with
    no details about that account. Users are never attached across clinics
    from here; multi-clinic staff are a platform action (console / script).
    BT-C1: the one exception is someone removed from THIS clinic who works nowhere
    else. The same account comes back (answer: returned = true) with the password,
    role and access of this request. The stored name stays, because earlier notes
    are shown under it. Old access rows, sessions and reset links do not come back;
    two-step sign-in stays on if it was on.
    BE-1: optional `tools` switches on tool checkboxes (needs permissions.edit).
    L-PERM: a new therapist or front desk user starts with the standard access of
    the role; optional `access` switches items away from it (needs permissions.edit).
    """
    clinic_id = auth_context.clinic.id
    tools = validate_tool_keys(payload.tools or [])
    role = UserRole(payload.role)
    defaults = ROLE_DEFAULTS.get(role.value, frozenset())
    access = dict(payload.access or {})
    validate_changes(role, access)
    # Sending the standard itself is not a change of access. The screening switch
    # has no standard for any role (the tool gives a therapist the clinic's
    # patient answers; only the clinic owner gives them to an admin, S-D-044).
    access = {k: v for k, v in access.items() if not_standard(k, role.value) or v != (k in defaults)}
    if (tools or access) and perm_ctx.effective_scope("permissions.edit") == CapabilityScope.NONE:
        raise HTTPException(
            status_code=403, detail="Missing required capability: permissions.edit"
        )

    fname = payload.first_name
    lname = payload.last_name
    if not fname and not lname and payload.name:
        parts = payload.name.split(" ", 1)
        fname = parts[0]
        lname = parts[1] if len(parts) > 1 else ""

    email = str(payload.email).strip()
    existing = await db.scalar(
        select(User.id).where(func.lower(User.email) == email.lower())
    )
    password_hash = await get_password_hash_async(payload.password)
    returning = None
    if existing is not None:
        returning = await _removed_colleague(db, clinic_id, existing)
        if returning is None:
            raise HTTPException(status_code=409, detail=_EMAIL_TAKEN)

    try:
        if returning is not None:
            new_user = returning
            new_user.password_hash = password_hash
            new_user.must_change_password = True
            new_user.token_version = int(new_user.token_version or 0) + 1
            new_user.role = payload.role
            new_user.is_active = payload.is_active
            if payload.phone:
                new_user.phone = payload.phone
            await end_old_sign_in(db, new_user.id)
            await db.execute(
                delete(UserPermission).where(
                    UserPermission.user_id == new_user.id, UserPermission.clinic_id == clinic_id
                )
            )
        else:
            new_user = User(
                clinic_id=clinic_id,
                email=email,
                password_hash=password_hash,
                first_name=fname or "",
                last_name=lname or "",
                phone=payload.phone,
                role=payload.role,
                is_active=payload.is_active,
                # D-049: the admin chose this password, so the staff member must replace it.
                must_change_password=True,
            )
            db.add(new_user)
        await db.flush()
        membership = Membership(user_id=new_user.id, clinic_id=clinic_id, role=payload.role)
        db.add(membership)
        await db.flush()
        repo = UserPermissionRepository(db)
        for key, value in default_rows(role.value).items():
            await repo.set_override(
                clinic_id=clinic_id,
                user_id=new_user.id,
                capability_key=key,
                scope=CapabilityScope(value),
                granted_by=auth_context.user.id,
            )
        async def rows_now():
            return (await overrides_by_user(db, clinic_id, [new_user.id])).get(new_user.id, {})

        tools_before = tools_state(role, await rows_now())
        # Tools first: "See screening answers" needs the screening tool on.
        tool_state = await apply_tools(
            db,
            clinic_id=clinic_id,
            actor_id=auth_context.user.id,
            target_id=new_user.id,
            target_role=payload.role,
            enabled=tools,
            audit=False,
        )
        if access:
            await apply_access(
                db,
                clinic_id=clinic_id,
                actor_id=auth_context.user.id,
                target_id=new_user.id,
                target_role=role,
                changes=access,
                audit=False,
            )
        rows = await rows_now()
        access_on = [ITEMS[k].label for k, state in access_states(role, rows).items() if state == "on"]
        audit_details = {
            "role": role.value,
            "is_active": bool(new_user.is_active),
            "tools": [t for t, on in tool_state.items() if on],
            "access": access_on,
        }
        if returning is not None:
            # Same transaction as the new password: both are saved or neither.
            add_audit(
                db, clinic_id=clinic_id, user_id=auth_context.user.id, action="create",
                entity_id=new_user.id, details={**audit_details, "returned": True},
            )
        await db.commit()
    except IntegrityError:
        # Concurrent duplicate submission raced on users.email.
        await db.rollback()
        raise HTTPException(status_code=409, detail=_EMAIL_TAKEN)
    except HTTPException:
        await db.rollback()
        raise
    await db.refresh(new_user)

    if returning is None:
        await log_event_safely(
            db, clinic_id, auth_context.user.id, "create", "user", new_user.id, audit_details,
        )

    if tool_state != tools_before:
        await _log_tool_change(db, clinic_id, auth_context.user.id, new_user.id, tools_before, tool_state)

    u_dict = {
        "id": new_user.id,
        "clinic_id": clinic_id,
        "name": f"{new_user.first_name} {new_user.last_name}".strip(),
        "first_name": new_user.first_name,
        "last_name": new_user.last_name,
        "email": new_user.email,
        "phone": new_user.phone,
        "role": payload.role,
        "is_active": new_user.is_active,
        "tools": tool_state,
        "returned": returning is not None,
        "created_at": new_user.created_at,
        "updated_at": new_user.updated_at
    }
    return ResponseEnvelope(data=u_dict)


async def _log_tool_change(db, clinic_id, actor_id, target_id, before, after) -> None:
    await log_event_safely(
        db, clinic_id, actor_id, "set_tool_access", "user_permissions", target_id,
        {"target_user_id": str(target_id), "tools_before": before, "tools_after": after},
    )


async def _member_role(db: AsyncSession, clinic_id: UUID, user_id: UUID) -> UserRole:
    role = await db.scalar(
        select(Membership.role).where(
            Membership.user_id == user_id, Membership.clinic_id == clinic_id
        )
    )
    if role is None:
        raise HTTPException(status_code=404, detail="User not found")
    return role


@router.get("/{user_id}/tools", response_model=ResponseEnvelope[UserToolsRead], tags=["Users"])
async def get_user_tools(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("users.view")),
):
    """BE-1: tool checkbox state for one user + which tools the clinic plan has."""
    clinic_id = auth_context.clinic.id
    role = await _member_role(db, clinic_id, user_id)
    overrides = (await overrides_by_user(db, clinic_id, [user_id])).get(user_id, {})
    return ResponseEnvelope(
        data={
            "user_id": user_id,
            "role": role,
            "tools": tools_state(role, overrides),
            "available": await entitled_tools(db, clinic_id),
            "labels": dict(TOOL_LABELS),
        }
    )


@router.put("/{user_id}/tools", response_model=ResponseEnvelope[UserToolsRead], tags=["Users"])
async def put_user_tools(
    user_id: UUID,
    payload: UserToolsUpdate,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.edit")),
):
    """BE-1: set a user's tool checkboxes. `tools` = the full list that should be on."""
    clinic_id = auth_context.clinic.id
    role = await _member_role(db, clinic_id, user_id)
    await refuse_if_owner(db, auth_context.clinic, auth_context.user.id, user_id)
    try:
        state = await apply_tools(
            db,
            clinic_id=clinic_id,
            actor_id=auth_context.user.id,
            target_id=user_id,
            target_role=role,
            enabled=payload.tools,
        )
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    return ResponseEnvelope(
        data={
            "user_id": user_id,
            "role": role,
            "tools": state,
            "available": await entitled_tools(db, clinic_id),
            "labels": dict(TOOL_LABELS),
        }
    )


async def _access_response(db: AsyncSession, clinic, user_id: UUID, viewer_id: UUID) -> dict:
    clinic_id = clinic.id
    role = await _member_role(db, clinic_id, user_id)
    user = await db.get(User, user_id)
    overrides = (await overrides_by_user(db, clinic_id, [user_id])).get(user_id, {})
    owner_id = await clinic_owner_id(db, clinic)
    return {
        "user_id": user_id,
        "name": f"{user.first_name} {user.last_name}".strip(),
        "role": role,
        "is_owner": user_id == owner_id,
        **describe_items(
            role,
            overrides,
            viewer_is_owner=viewer_id == owner_id,
            locked=user_id == owner_id and viewer_id != owner_id,
        ),
        "tools": tools_state(role, overrides),
        "tools_available": await entitled_tools(db, clinic_id),
    }


@router.get("/access-options", response_model=ResponseEnvelope[AccessOptionsRead], tags=["Users"])
async def get_access_options(
    role: UserRole,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("users.create")),
):
    """L-PERM: what a new user of this role starts with. `can_change` depends
    on who is asking (S-D-044: only the clinic owner gives an admin answers)."""
    defaults = ROLE_DEFAULTS.get(role.value, frozenset())
    rows = {k: CapabilityScope(v) for k, v in default_rows(role.value).items()}
    viewer_is_owner = await clinic_owner_id(db, auth_context.clinic) == auth_context.user.id
    data = describe_items(role, rows, viewer_is_owner=viewer_is_owner)
    for item in (*data["areas"], *data["additional"]):
        item["state"] = "on" if item["key"] in defaults else "off"
    return ResponseEnvelope(data={"role": role, **data})


@router.get("/{user_id}/access", response_model=ResponseEnvelope[UserAccessRead], tags=["Users"])
async def get_user_access(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.view")),
):
    """L-PERM: access areas, additional permissions and tools of one user."""
    return ResponseEnvelope(data=await _access_response(db, auth_context.clinic, user_id, auth_context.user.id))


@router.put("/{user_id}/access", response_model=ResponseEnvelope[UserAccessRead], tags=["Users"])
async def put_user_access(
    user_id: UUID,
    payload: UserAccessUpdate,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.edit")),
):
    """L-PERM: switch the named access items; optionally set the tool list. All or nothing."""
    clinic_id = auth_context.clinic.id
    actor_id = auth_context.user.id
    role = await _member_role(db, clinic_id, user_id)
    await refuse_if_owner(db, auth_context.clinic, actor_id, user_id)

    async def tools_now():
        return tools_state(role, (await overrides_by_user(db, clinic_id, [user_id])).get(user_id, {}))

    tools_before = await tools_now()
    try:
        # Tools first: "See screening answers" needs the screening tool on.
        if payload.tools is not None:
            await apply_tools(
                db, clinic_id=clinic_id, actor_id=actor_id, target_id=user_id,
                target_role=role, enabled=payload.tools, audit=False,
            )
        tools_after = await tools_now()
        changed = await apply_access(
            db, clinic_id=clinic_id, actor_id=actor_id, target_id=user_id,
            target_role=role, changes=payload.access, audit=False,
        )
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    if tools_after != tools_before:
        await _log_tool_change(db, clinic_id, actor_id, user_id, tools_before, tools_after)
    if changed:
        await log_event_safely(
            db, clinic_id, actor_id, "set_access", "user_permissions", user_id,
            {"target_user_id": str(user_id), "access": changed, "standard": False},
        )
    return ResponseEnvelope(data=await _access_response(db, auth_context.clinic, user_id, auth_context.user.id))


@router.get("/{user_id}/access/standard", response_model=ResponseEnvelope[StandardAccessRead], tags=["Users"])
async def preview_standard_access(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.view")),
):
    """L-PERM: what "Apply standard access" would change. Writes nothing."""
    clinic_id = auth_context.clinic.id
    role = await _member_role(db, clinic_id, user_id)
    overrides = (await overrides_by_user(db, clinic_id, [user_id])).get(user_id, {})
    states = access_states(role, overrides)
    return ResponseEnvelope(
        data={
            "changes": [
                {"label": ITEMS[k].label, "before": states[k], "after": "on" if on else "off"}
                for k, on in standard_changes(role, overrides).items()
            ]
        }
    )


@router.post("/{user_id}/access/standard", response_model=ResponseEnvelope[UserAccessRead], tags=["Users"])
async def apply_standard_access(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.edit")),
):
    """L-PERM: give an existing user the standard access of their role. Tools are not touched."""
    clinic_id = auth_context.clinic.id
    role = await _member_role(db, clinic_id, user_id)
    await refuse_if_owner(db, auth_context.clinic, auth_context.user.id, user_id)
    overrides = (await overrides_by_user(db, clinic_id, [user_id])).get(user_id, {})
    try:
        await apply_access(
            db, clinic_id=clinic_id, actor_id=auth_context.user.id, target_id=user_id,
            target_role=role, changes=standard_changes(role, overrides), standard=True,
        )
        await db.commit()
    except HTTPException:
        await db.rollback()
        raise
    return ResponseEnvelope(data=await _access_response(db, auth_context.clinic, user_id, auth_context.user.id))


@router.get("/{user_id}/permissions", response_model=ResponseEnvelope[List[UserPermissionRead]], tags=["Users"])
async def get_user_permissions(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("permissions.view")),
):
    """
    Get all explicit permission overrides for a user in the clinic.
    """
    clinic_id = auth_context.clinic.id
    repo = UserPermissionRepository(db)
    
    # Verify user belongs to clinic
    user_stmt = (
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id, Membership.clinic_id == clinic_id)
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
        
    permissions = await repo.list_for_user_in_clinic(clinic_id, user_id)
    return ResponseEnvelope(data=permissions)


@router.put("/{user_id}/permissions", response_model=ResponseEnvelope[List[UserPermissionRead]], tags=["Users"])
async def update_user_permissions(
    user_id: UUID, 
    permissions: List[UserPermissionCreate], 
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: CapabilityScope = Depends(require_capability("permissions.edit")),
):
    """
    Completely replace the user's explicit permission overrides.
    Any existing override not in this list will be removed.
    """
    clinic_id = auth_context.clinic.id
    repo = UserPermissionRepository(db)
    
    # Verify user belongs to clinic
    user_stmt = (
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id, Membership.clinic_id == clinic_id)
    )
    user_row = (await db.execute(user_stmt)).first()
    user, target_role = user_row if user_row else (None, None)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await refuse_if_owner(db, auth_context.clinic, current_user.id, user_id)
        
    granted_by = current_user.id

    # D3: what a tool's daily work needs follows the tool switch only (PUT /{id}/tools).
    # Rows for those keys in this payload are ignored; rows that exist are left alone.
    # screening.view / refer / configure / aggregates / delete stay explicit grants here.
    permissions = [p for p in permissions if p.capability_key not in ENFORCED_KEYS]

    # Tool 03: only treating providers may see screening answers (S-D-036).
    await check_clinical_grant(
        db,
        clinic_id=clinic_id,
        actor_id=current_user.id,
        target_id=user_id,
        target_role=target_role,
        requested=permissions,
        existing=await repo.list_for_user_in_clinic(clinic_id, user_id),
    )
    
    # Managing staff and access is for the admin role only; a non-admin who
    # already holds a row keeps it until an admin switches it off.
    if target_role != UserRole.ADMIN:
        held = {e.capability_key for e in await repo.list_for_user_in_clinic(clinic_id, user_id) if e.scope != "none"}
        staff_keys = set(ITEMS["manage_staff"].bundle)
        if any(p.capability_key in staff_keys and p.scope != "none" and p.capability_key not in held for p in permissions):
            raise HTTPException(
                status_code=422,
                detail={"code": "ADMIN_ONLY", "message": "Only an admin can have this. Choose the admin role to give it."},
            )

    # Lockout Guard: Prevent removing 'permissions.edit' or 'users.edit' capability from last admin
    new_perms_override = next((p.scope for p in permissions if p.capability_key in ('permissions.edit', 'permissions.manage')), None)
    new_users_override = next((p.scope for p in permissions if p.capability_key in ('users.edit', 'users.manage')), None)
    
    # We only care if they are explicitly being set to 'none' and target is currently an Admin
    if target_role == UserRole.ADMIN and (new_perms_override == 'none' or new_users_override == 'none'):
        # Check if any OTHER active admin exists without a 'none' override
        all_admins_stmt = (
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.clinic_id == clinic_id,
                Membership.role == UserRole.ADMIN,
                User.is_active.is_(True),
                User.id != user_id,
            )
        )
        other_admins = (await db.execute(all_admins_stmt)).scalars().all()
        
        has_other_admin_with_perms = False
        for admin in other_admins:
            admin_overrides = await repo.list_for_user_in_clinic(clinic_id, admin.id)
            perms_override = next((p.scope for p in admin_overrides if p.capability_key in ('permissions.edit', 'permissions.manage')), None)
            users_override = next((p.scope for p in admin_overrides if p.capability_key in ('users.edit', 'users.manage')), None)
            
            # If the other admin does not have a 'none' override for either, they are safe
            if perms_override != 'none' and users_override != 'none':
                has_other_admin_with_perms = True
                break
                
        if not has_other_admin_with_perms:
            raise HTTPException(status_code=400, detail="Lockout Guard: Cannot revoke permissions/users management capability from the last clinic administrator.")
    
    # Setup audit service
    audit_service = AuditLogService(AuditLogRepository(db))
    
    # Get existing overrides
    existing = await repo.list_for_user_in_clinic(clinic_id, user_id)
    existing_keys = {e.capability_key for e in existing}
    new_keys = {p.capability_key for p in permissions}
    
    # L-PERM: a newer key with a stored row keeps it unless the payload names it,
    # and one without a row never switches on just because its parent did.
    before_rows = {e.capability_key: CapabilityScope(e.scope) for e in existing}
    after_rows = {
        **{k: v for k, v in before_rows.items() if k in ENFORCED_KEYS or k in INHERITED_KEYS},
        **{p.capability_key: CapabilityScope(p.scope) for p in permissions},
    }
    pinned = pinned_inherited_rows(UserRole(target_role), before_rows, after_rows)
    permissions = permissions + [
        UserPermissionCreate(capability_key=k, scope=v) for k, v in pinned.items()
    ]
    new_keys = {p.capability_key for p in permissions}

    # Delete overrides that are not in the new payload
    for key_to_delete in existing_keys - new_keys - ENFORCED_KEYS - set(INHERITED_KEYS):
        await repo.delete_for_user_capability(
            clinic_id=clinic_id,
            user_id=user_id,
            capability_key=key_to_delete
        )
        await audit_service.log_event(
            clinic_id=clinic_id,
            user_id=granted_by,
            action="revoke_permission",
            entity_type="user_permissions",
            entity_id=user_id,
            details={"capability_key": key_to_delete, "target_user_id": str(user_id)}
        )
        
    # Upsert the provided overrides
    updated_perms = []
    for p in permissions:
        # Check if it changed or is new
        existing_perm = next((e for e in existing if e.capability_key == p.capability_key), None)
        if not existing_perm or existing_perm.scope != p.scope:
            perm = await repo.set_override(
                clinic_id=clinic_id,
                user_id=user_id,
                capability_key=p.capability_key,
                scope=p.scope,
                granted_by=granted_by
            )
            updated_perms.append(perm)
            await audit_service.log_event(
                clinic_id=clinic_id,
                user_id=granted_by,
                action="grant_permission",
                entity_type="user_permissions",
                entity_id=user_id,
                details={"capability_key": p.capability_key, "scope": p.scope, "target_user_id": str(user_id)}
            )
        else:
            updated_perms.append(existing_perm)
        
    await db.commit()
    
    return ResponseEnvelope(data=updated_perms)


@router.delete("/{user_id}", response_model=ResponseEnvelope[None], tags=["Users"])
async def delete_user(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: CapabilityScope = Depends(require_capability("users.delete")),
):
    """
    Remove a user from the clinic.
    """
    clinic_id = auth_context.clinic.id
    
    # Prevent self-deletion
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot remove yourself.")
        
    user_stmt = (
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(User.id == user_id, Membership.clinic_id == clinic_id)
    )
    user_row = (await db.execute(user_stmt)).first()
    user, target_role = user_row if user_row else (None, None)
    
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    await refuse_if_owner(db, auth_context.clinic, current_user.id, user_id)
        
    # Prevent deleting the last admin
    if target_role == UserRole.ADMIN:
        all_admins_stmt = (
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.clinic_id == clinic_id,
                Membership.role == UserRole.ADMIN,
                User.is_active.is_(True),
                User.id != user_id,
            )
        )
        other_admins = (await db.execute(all_admins_stmt)).scalars().all()
        if not other_admins:
            raise HTTPException(status_code=400, detail="Cannot remove the last clinic administrator.")
            
    membership = await db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.clinic_id == clinic_id,
        )
    )
    await db.delete(membership)
    for permission in await UserPermissionRepository(db).list_for_user_in_clinic(
        clinic_id, user_id
    ):
        await db.delete(permission)
    
    # Audit log
    audit_service = AuditLogService(AuditLogRepository(db))
    await audit_service.log_event(
        clinic_id=clinic_id,
        user_id=current_user.id,
        action="delete_user",
        entity_type="users",
        entity_id=user_id,
        details={"deleted_user_email": user.email, "deleted_user_role": target_role}
    )
    
    await db.commit()
    return ResponseEnvelope(data=None)


@router.post(
    "/{user_id}/reset-password",
    response_model=ResponseEnvelope[dict],
    tags=["Users"],
)
async def reset_user_password(
    user_id: UUID,
    response: Response,
    auth_context: AuthenticatedContextDep,
    db: AsyncSession = Depends(get_db),
    scope: CapabilityScope = Depends(require_capability("users.edit")),
    *,
    perm_ctx: PermissionContextDep,
):
    """D-045 / L-PERM: an admin, or someone with "Manage staff and access", gives a colleague of the SAME clinic a new temporary
    password. It is shown once in this response, only its hash is stored, the
    person must replace it at the next sign-in and every session they have ends.

    Refused: yourself (use change password), someone who is not a staff member
    of this clinic (404, no detail), an account that also works in another
    workspace (409, a clinic must not be able to change a login used elsewhere)
    and the organization owner (403, that is a Control Center action).
    """
    clinic = auth_context.clinic
    actor = auth_context.user
    if user_id == actor.id:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "USE_CHANGE_PASSWORD",
                "message": "To change your own password use My account > Change password.",
            },
        )

    target_role = await db.scalar(
        select(Membership.role).where(
            Membership.user_id == user_id, Membership.clinic_id == clinic.id
        )
    )
    if target_role is None or target_role == UserRole.PATIENT:
        raise HTTPException(status_code=404, detail="User not found")

    if perm_ctx.membership.role != UserRole.ADMIN:
        if perm_ctx.effective_scope("permissions.edit") == CapabilityScope.NONE:
            raise HTTPException(status_code=403, detail="Missing required capability: permissions.edit")
        if target_role == UserRole.ADMIN:
            raise HTTPException(
                status_code=403,
                detail={"code": "ADMIN_PASSWORD", "message": "Only an admin can reset another admin's password."},
            )

    other_workspaces = await db.scalar(
        select(func.count(Membership.id)).where(
            Membership.user_id == user_id, Membership.clinic_id != clinic.id
        )
    )
    if other_workspaces:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "MULTI_WORKSPACE_USER",
                "message": "This account also works in another workspace. Ask AV support to reset it.",
            },
        )

    async def _is_org_owner(candidate: UUID) -> bool:
        return bool(
            await db.scalar(
                select(OrganizationMembership.id).where(
                    OrganizationMembership.user_id == candidate,
                    OrganizationMembership.organization_id == clinic.organization_id,
                    OrganizationMembership.role == OrganizationRole.ORG_OWNER,
                )
            )
        )

    if await _is_org_owner(user_id) and not await _is_org_owner(actor.id):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "OWNER_RESET_PLATFORM_ONLY",
                "message": "The owner's password can only be reset by AV support.",
            },
        )
    # The owner by the fallback rule (no org_owner admin in this clinic) is
    # protected the same way (lane OWNER-ACCESS).
    if await clinic_owner_id(db, clinic) == user_id:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "OWNER_RESET_PLATFORM_ONLY",
                "message": "The owner's password can only be reset by AV support.",
            },
        )

    target = await db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")

    temp_password = await apply_temp_password(db, target)
    add_audit(
        db,
        clinic_id=clinic.id,
        user_id=actor.id,
        action="password_reset",
        entity_id=target.id,
        details={"target_email": target.email, "target_role": target_role.value},
    )
    await db.commit()

    response.headers.update(NO_STORE)
    return ResponseEnvelope(
        data={"user_id": str(target.id), "email": target.email, "temp_password": temp_password}
    )
