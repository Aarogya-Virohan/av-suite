"""BE-1 + D3: the three tool checkboxes on a clinic user (C1, CRM-6).

One tool = one switch. The switch is the gate row of the tool (see
app/core/tool_capabilities.py); the resolver in core/rbac.py turns it into the
whole bundle of that tool for the user's role. Checking a tool writes the
bundle as explicit overrides (so the stored rows say the same as the
resolver); unchecking writes NONE for the same keys (needed because the admin
template grants everything).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import resolve_capability_scope
from app.core.tool_capabilities import (
    TOOL_GATE,
    TOOL_KEYS,
    TOOL_OF_KEY,
    rows_when_on,
)
from app.enums.permission import CapabilityScope
from app.enums.product import EntitlementStatus
from app.enums.user import UserRole
from app.models.product import WorkspaceProduct
from app.models.aether import AetherRuntimeControl
from app.models.user_permission import UserPermission
from app.repositories.user_permission import UserPermissionRepository
from app.schemas.user_permission import UserPermissionCreate
from app.screening.access import check_clinical_grant

TOOL_LABELS: Mapping[str, str] = MappingProxyType(
    {
        "psycho-social-screening": "Psychosocial Screening",
        "exercise-library": "Exercise Library",
        "posture-tool": "Posture Analysis",
        "ai-assistant": "Assistant",
    }
)

TOOL_CAPABILITIES: Mapping[str, Mapping[str, CapabilityScope]] = MappingProxyType(
    {
        tool: MappingProxyType(
            {k: CapabilityScope(v) for k, v in rows_when_on(tool, "therapist").items()}
        )
        for tool in TOOL_KEYS
    }
)

# Clinic products a tool needs (same as clinic_setup TOOL_PRODUCTS).
TOOL_PRODUCTS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "exercise-library": ("exercise-library", "exercise-prescription"),
        "posture-tool": ("posture-tool",),
        "psycho-social-screening": ("psycho-social-screening",),
        "ai-assistant": ("crm",),
    }
)


def bundle_for(tool: str, role: UserRole | str) -> dict[str, CapabilityScope]:
    """Rows written when a tool is switched on for a role.

    Front desk never holds screening answers (S-D-036).
    """

    return {
        k: CapabilityScope(v) for k, v in rows_when_on(tool, UserRole(role).value).items()
    }


def tools_state(
    role: UserRole | str, overrides: Mapping[str, CapabilityScope | str]
) -> dict[str, bool]:
    """A tool is on when its gate resolves to a scope other than none (D3)."""

    role = UserRole(role)
    return {
        tool: resolve_capability_scope(role, TOOL_GATE[tool], overrides)
        != CapabilityScope.NONE
        for tool in TOOL_KEYS
    }


async def entitled_tools(db: AsyncSession, clinic_id: UUID) -> dict[str, bool]:
    enabled = set(
        (
            await db.scalars(
                select(WorkspaceProduct.product_id).where(
                    WorkspaceProduct.clinic_id == clinic_id,
                    WorkspaceProduct.status == EntitlementStatus.ENABLED,
                )
            )
        ).all()
    )
    available = {tool: all(p in enabled for p in TOOL_PRODUCTS[tool]) for tool in TOOL_KEYS}
    assistant_enabled = await db.scalar(
        select(AetherRuntimeControl.enabled).where(AetherRuntimeControl.id == 1)
    )
    available["ai-assistant"] = available["ai-assistant"] and bool(assistant_enabled)
    return available


async def overrides_by_user(
    db: AsyncSession, clinic_id: UUID, user_ids: Iterable[UUID] | None = None
) -> dict[UUID, dict[str, CapabilityScope]]:
    stmt = select(UserPermission).where(UserPermission.clinic_id == clinic_id)
    if user_ids is not None:
        user_ids = list(user_ids)
        stmt = stmt.where(UserPermission.user_id.in_(user_ids))
    out: dict[UUID, dict[str, CapabilityScope]] = {}
    for row in (await db.scalars(stmt)).all():
        out.setdefault(row.user_id, {})[row.capability_key] = CapabilityScope(row.scope)
    # The clinic owner holds screening answers unless a row says otherwise
    # (same helper as get_permission_context).
    from app.models.clinic import Clinic
    from app.services.clinic_owner import add_owner_defaults

    clinic = await db.get(Clinic, clinic_id)
    if clinic is not None:
        await add_owner_defaults(db, clinic, out, None if user_ids is None else set(user_ids))
    return out


def validate_tool_keys(tools: Iterable[str]) -> list[str]:
    tools = list(dict.fromkeys(tools))
    unknown = [t for t in tools if t not in TOOL_CAPABILITIES]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNKNOWN_TOOL",
                "message": f"Unknown tool(s): {', '.join(unknown)}. Allowed: {', '.join(TOOL_KEYS)}.",
            },
        )
    return tools


async def apply_tools(
    db: AsyncSession,
    *,
    clinic_id: UUID,
    actor_id: UUID,
    target_id: UUID,
    target_role: UserRole | str,
    enabled: Iterable[str],
    audit: bool = True,
) -> dict[str, bool]:
    """Set the user's tool checkboxes to exactly `enabled`. Caller commits.
    With audit=False the caller writes the set_tool_access entry itself.

    Raises 400 TOOL_NOT_IN_PLAN when a tool is switched on that the clinic is
    not entitled to, and passes on the Tool 03 clinical-grant 403s.
    """

    from app.services.audit import AuditLogService
    from app.repositories.audit import AuditLogRepository

    role = UserRole(target_role)
    wanted = set(validate_tool_keys(enabled))
    entitled = await entitled_tools(db, clinic_id)
    repo = UserPermissionRepository(db)
    existing_rows = await repo.list_for_user_in_clinic(clinic_id, target_id)
    existing = {r.capability_key: CapabilityScope(r.scope) for r in existing_rows}
    before = tools_state(role, existing)

    turning_on = [t for t in TOOL_KEYS if t in wanted and not before[t]]
    not_in_plan = [t for t in turning_on if not entitled[t]]
    if not_in_plan:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "TOOL_NOT_IN_PLAN",
                "message": "This clinic's plan does not include: "
                + ", ".join(TOOL_LABELS[t] for t in not_in_plan),
                "tools": not_in_plan,
            },
        )

    desired: dict[str, CapabilityScope] = {}
    for tool in TOOL_KEYS:
        if tool in wanted:
            if before[tool]:
                continue  # already on: the resolver gives the whole bundle
            desired.update(bundle_for(tool, role))
            if tool == "psycho-social-screening" and role == UserRole.ADMIN:
                # S-D-044: only the clinic owner gets a patient's answers back.
                from app.services.clinic_owner import OWNER_SCREENING_KEYS, clinic_owner_id
                from app.models.clinic import Clinic

                clinic = await db.get(Clinic, clinic_id)
                if clinic is not None and await clinic_owner_id(db, clinic) == target_id:
                    desired.update({k: CapabilityScope.ALL for k in OWNER_SCREENING_KEYS})
        elif before[tool]:
            # off = none for every key of the tool, including an admin's answer keys
            desired.update(
                {key: CapabilityScope.NONE for key, owner in TOOL_OF_KEY.items() if owner == tool}
            )

    changes = {k: v for k, v in desired.items() if existing.get(k) != v}
    if changes:
        await check_clinical_grant(
            db,
            clinic_id=clinic_id,
            actor_id=actor_id,
            target_id=target_id,
            target_role=role,
            requested=[UserPermissionCreate(capability_key=k, scope=v) for k, v in changes.items()],
            existing=existing_rows,
        )
        for key, scope in changes.items():
            await repo.set_override(
                clinic_id=clinic_id,
                user_id=target_id,
                capability_key=key,
                scope=scope,
                granted_by=actor_id,
            )
            existing[key] = scope
        after = tools_state(role, existing)
        if not audit:
            await db.flush()
            return after
        await AuditLogService(AuditLogRepository(db)).log_event(
            clinic_id=clinic_id,
            user_id=actor_id,
            action="set_tool_access",
            entity_type="user_permissions",
            entity_id=target_id,
            details={
                "target_user_id": str(target_id),
                "tools_before": before,
                "tools_after": after,
            },
        )
        return after
    return before
