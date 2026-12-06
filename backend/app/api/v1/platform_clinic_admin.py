"""Control Center: create a clinic with its owner, reset the owner's password,
change a clinic code (D-045, D-046, D-047, 1 Dec 2026).

All three need platform.organizations.manage. Temporary passwords appear only
in the response of the request that made them (Cache-Control: no-store); the
database keeps the hash, and neither logs nor audit rows hold the value.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.v1.platform_api import ReasonBody, _clinic_row, _reason
from app.core.client_ip import trusted_client_ip
from app.core.dependencies import SessionDep
from app.core.platform_rbac import require_platform_permission
from app.core.security import get_password_hash_async
from app.enums.organization import OrganizationRole
from app.enums.product import EntitlementSource, EntitlementStatus
from app.enums.user import UserRole
from app.exceptions import BaseAppException
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.organization import Organization, OrganizationMembership
from app.models.platform import PlatformOperator
from app.models.product import Product, WorkspaceProduct
from app.models.user import User
from app.schemas.envelope import ResponseEnvelope
from app.services.clinic_code import normalize_new_clinic_code
from app.services.clinic_owner import clinic_owner_id
from app.services.credentials import (
    NO_STORE,
    add_audit,
    apply_temp_password,
    generate_temp_password,
)
from app.services.document_numbers import _STORE as DOCUMENT_STORES
from app.services.person_name import NamePrefix, format_person_name
from app.services.platform_audit import record_platform_audit
from app.services.product_entitlements import ensure_canonical_products, ensure_crm_entitlement

router = APIRouter()

HIDDEN_PRODUCTS = {"clinical-decision-support"}


class OwnerBody(BaseModel):
    name_prefix: NamePrefix | None = None
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("first_name", "last_name", "phone", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("name_prefix", mode="before")
    @classmethod
    def _blank_prefix(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("phone", mode="after")
    @classmethod
    def _blank_phone(cls, value: str | None) -> str | None:
        return value or None


def _code_field(value: object) -> str:
    try:
        return normalize_new_clinic_code(value if isinstance(value, str) else "")
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


class ClinicCreateWithOwnerBody(ReasonBody):
    name: str = Field(min_length=1, max_length=255)
    code: str
    type: Literal["clinic", "hospital", "home_care"]
    tools: list[str] = Field(default_factory=list)
    owner: OwnerBody
    organization_id: UUID | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def _code(cls, value: object) -> str:
        return _code_field(value)


class ClinicCodeBody(ReasonBody):
    code: str

    @field_validator("code", mode="before")
    @classmethod
    def _code(cls, value: object) -> str:
        return _code_field(value)


def _code_taken() -> BaseAppException:
    return BaseAppException(
        "This clinic code is already used by another clinic. Choose a different one.",
        "CODE_TAKEN",
        409,
        {"field": "code"},
    )


def _email_taken() -> BaseAppException:
    return BaseAppException(
        "This email already has an AV Suite account. Use a different email.",
        "EMAIL_TAKEN",
        409,
        {"field": "owner.email"},
    )


def _conflict_from_integrity(exc: IntegrityError) -> BaseAppException:
    detail = str(exc.orig)
    if "clinics_code" in detail:
        return _code_taken()
    if "users" in detail and "email" in detail:
        return _email_taken()
    return BaseAppException("This conflicts with an existing record. Reload and try again.", "CONFLICT", 409)


async def _code_in_use(db, code: str, exclude: UUID | None = None) -> bool:
    stmt = select(Clinic.id).where(func.lower(Clinic.code) == code.lower())
    if exclude is not None:
        stmt = stmt.where(Clinic.id != exclude)
    return (await db.scalar(stmt.limit(1))) is not None


def _audit_platform(db, request: Request, actor: PlatformOperator, *, action, clinic, reason, details):
    record_platform_audit(
        db,
        operator_id=actor.id,
        action=action,
        target_type="clinic",
        target_id=clinic.id,
        reason=reason,
        ip=trusted_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        details=jsonable_encoder(details),
        organization_id=clinic.organization_id,
        clinic_id=clinic.id,
    )


@router.post("/clinics", response_model=ResponseEnvelope[dict[str, Any]], status_code=201)
async def create_clinic_with_owner(
    body: ClinicCreateWithOwnerBody,
    request: Request,
    response: Response,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    """One transaction: clinic, tools, owner account with a temporary password."""
    reason = _reason(body)

    await ensure_canonical_products(db)
    await db.flush()
    known = set(
        (
            await db.scalars(
                select(Product.id).where(Product.is_active.is_(True), Product.id.notin_(HIDDEN_PRODUCTS))
            )
        ).all()
    )
    requested = list(dict.fromkeys(body.tools))
    unknown = [t for t in requested if t not in known]
    if unknown:
        raise BaseAppException(
            f"Unknown tool: {', '.join(unknown)}", "VALIDATION_ERROR", 422, {"field": "tools"}
        )
    tools = ["crm", *[t for t in requested if t != "crm"]]

    organization: Organization | None = None
    if body.organization_id is not None:
        organization = await db.get(Organization, body.organization_id)
        if organization is None:
            raise BaseAppException("Organization not found", "NOT_FOUND", 404)
        if organization.status != "active":
            raise BaseAppException("This organization is suspended.", "ORGANIZATION_SUSPENDED", 409)

    email = str(body.owner.email).strip().lower()
    if await _code_in_use(db, body.code):
        raise _code_taken()
    if await db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)):
        raise _email_taken()

    temp_password = generate_temp_password()
    try:
        clinic = Clinic(
            name=body.name,
            code=body.code,
            client_type=body.type,
            status="active",
            **({"organization_id": organization.id} if organization is not None else {}),
        )
        db.add(clinic)
        await db.flush()

        owner = User(
            clinic_id=clinic.id,
            email=email,
            password_hash=await get_password_hash_async(temp_password),
            role=UserRole.ADMIN,
            name_prefix=body.owner.name_prefix,
            first_name=body.owner.first_name,
            last_name=body.owner.last_name,
            phone=body.owner.phone,
            must_change_password=True,
        )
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
        await ensure_crm_entitlement(db, clinic.id)
        for tool in tools:
            if tool == "crm":
                continue
            db.add(
                WorkspaceProduct(
                    clinic_id=clinic.id,
                    product_id=tool,
                    status=EntitlementStatus.ENABLED,
                    source=EntitlementSource.DIRECT,
                )
            )
        await db.flush()
    except IntegrityError as exc:
        raise _conflict_from_integrity(exc) from exc

    safe = {
        "name": clinic.name,
        "code": clinic.code,
        "type": body.type,
        "tools": tools,
        "owner": {"id": owner.id, "email": owner.email},
        "organization_id": clinic.organization_id,
        "organization_created": organization is None,
    }
    _audit_platform(db, request, actor, action="clinic.created_with_owner", clinic=clinic, reason=reason,
                    details={"before": None, "after": safe})
    add_audit(
        db,
        clinic_id=clinic.id,
        user_id=None,
        action="create",
        entity_type="clinic",
        entity_id=clinic.id,
        details={"by": "av_support", "code": clinic.code, "tools": tools, "owner_email": owner.email},
    )
    await db.flush()

    row = await _clinic_row(db, clinic)
    response.headers.update(NO_STORE)
    return {
        "data": {
            "clinic": {**row, "code": clinic.code, "client_type": clinic.client_type, "tools": tools},
            "owner": {
                "id": owner.id,
                "email": owner.email,
                "name": format_person_name(owner.name_prefix, owner.first_name, owner.last_name),
            },
            "temp_password": temp_password,
        },
        "meta": {},
    }


class OwnerTitleBody(ReasonBody):
    name_prefix: NamePrefix | None = None

    @field_validator("name_prefix", mode="before")
    @classmethod
    def _blank_title(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value


@router.patch("/clinics/{clinic_id}/owner", response_model=ResponseEnvelope[dict[str, Any]])
async def set_owner_title(
    clinic_id: UUID,
    body: OwnerTitleBody,
    request: Request,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    """Set or clear the title (Dr., Mr., Ms., Mrs.) of the clinic owner."""
    clinic = await db.get(Clinic, clinic_id)
    if clinic is None:
        raise BaseAppException("Clinic not found", "NOT_FOUND", 404)
    owner_id = await clinic_owner_id(db, clinic)
    if owner_id is None:
        raise BaseAppException("This clinic has no admin account.", "OWNER_NOT_FOUND", 404)
    owner = await db.get(User, owner_id)
    before = owner.name_prefix
    owner.name_prefix = body.name_prefix
    reason = (body.reason.strip() if isinstance(body.reason, str) else None) or None
    _audit_platform(
        db, request, actor, action="clinic.owner_title_changed", clinic=clinic, reason=reason,
        details={"owner_id": str(owner.id), "before": before, "after": owner.name_prefix},
    )
    await db.flush()
    return {
        "data": {
            "id": owner.id,
            "name_prefix": owner.name_prefix,
            "name": format_person_name(owner.name_prefix, owner.first_name, owner.last_name),
        },
        "meta": {},
    }


@router.post("/clinics/{clinic_id}/owner/reset-password", response_model=ResponseEnvelope[dict[str, Any]])
async def reset_owner_password(
    clinic_id: UUID,
    request: Request,
    response: Response,
    db: SessionDep,
    body: ReasonBody | None = Body(default=None),
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    """New temporary password for the clinic's owner (its admin who is also the
    organization owner; else its oldest admin). Ends all of that person's sessions."""
    clinic = await db.get(Clinic, clinic_id)
    if clinic is None:
        raise BaseAppException("Clinic not found", "NOT_FOUND", 404)

    owner_id = await clinic_owner_id(db, clinic)
    if owner_id is None:
        raise BaseAppException("This clinic has no admin account.", "OWNER_NOT_FOUND", 404)

    owner = await db.scalar(
        select(User)
        .where(User.id == owner_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    other_workspaces = await db.scalar(
        select(func.count(Membership.id)).where(
            Membership.user_id == owner.id, Membership.clinic_id != clinic.id
        )
    )
    temp_password = await apply_temp_password(owner)

    reason = (body.reason.strip() if body and isinstance(body.reason, str) else None) or None
    _audit_platform(
        db, request, actor, action="clinic.owner_password_reset", clinic=clinic, reason=reason,
        details={"owner": {"id": owner.id, "email": owner.email}, "other_workspaces": int(other_workspaces or 0)},
    )
    add_audit(
        db,
        clinic_id=clinic.id,
        user_id=None,
        action="password_reset",
        entity_id=owner.id,
        details={"by": "av_support", "target_email": owner.email},
    )
    await db.flush()

    response.headers.update(NO_STORE)
    return {
        "data": {"temp_password": temp_password, "owner": {"id": owner.id, "email": owner.email}},
        "meta": {},
    }


async def _documents_issued(db, clinic_id: UUID) -> list[str]:
    """Document types that already have a row (or a used counter) for this clinic."""
    found: list[str] = []
    for doc_type, (table, _column) in DOCUMENT_STORES.items():
        # Table names come from the fixed map in document_numbers, never from input.
        hit = await db.scalar(text(f"SELECT 1 FROM {table} WHERE clinic_id = :c LIMIT 1"), {"c": clinic_id})
        if hit:
            found.append(doc_type)
    counted = await db.scalar(
        text("SELECT 1 FROM document_counters WHERE clinic_id = :c AND last_number > 0 LIMIT 1"),
        {"c": clinic_id},
    )
    if counted and not found:
        found.append("counter")
    return found


@router.patch("/clinics/{clinic_id}/code", response_model=ResponseEnvelope[dict[str, Any]])
async def change_clinic_code(
    clinic_id: UUID,
    body: ClinicCodeBody,
    request: Request,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.organizations.manage")),
):
    """D-047: the code can change only before the clinic's first document
    (prescription, posture report, psychosocial export, invoice, receipt)."""
    reason = _reason(body)
    clinic = await db.scalar(
        select(Clinic).where(Clinic.id == clinic_id).with_for_update().execution_options(populate_existing=True)
    )
    if clinic is None:
        raise BaseAppException("Clinic not found", "NOT_FOUND", 404)

    old = clinic.code
    if old == body.code:
        return {"data": {**await _clinic_row(db, clinic), "code": clinic.code}, "meta": {}}

    issued = await _documents_issued(db, clinic.id)
    if issued:
        raise BaseAppException(
            "This clinic has already issued documents, so its code can no longer be changed.",
            "CODE_LOCKED",
            409,
            {"document_types": issued},
        )
    if await _code_in_use(db, body.code, exclude=clinic.id):
        raise _code_taken()

    try:
        clinic.code = body.code
        await db.flush()
    except IntegrityError as exc:
        raise _conflict_from_integrity(exc) from exc

    _audit_platform(db, request, actor, action="clinic.code_changed", clinic=clinic, reason=reason,
                    details={"before": {"code": old}, "after": {"code": clinic.code}})
    add_audit(
        db,
        clinic_id=clinic.id,
        user_id=None,
        action="update",
        entity_type="clinic",
        entity_id=clinic.id,
        details={"by": "av_support", "changes": {"code": [old, clinic.code]}},
    )
    await db.flush()
    return {"data": {**await _clinic_row(db, clinic), "code": clinic.code}, "meta": {}}
