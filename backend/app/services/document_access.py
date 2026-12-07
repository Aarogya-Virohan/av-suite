"""L-PERM rules 5 and 6: who may open and remove a patient document.

Opening a clinical document needs the Clinical records access area, which front
desk never holds. Every other document opens for anyone who can see the
patient's documents.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import PermissionContext
from app.enums.document import DocumentCategory
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.document import PatientDocument
from app.models.user import User
from app.schemas.document import PatientDocumentResponse

# The only categories that are NOT clinical: proof of identity and signed
# consent, which the front desk collects and checks at the counter. Everything
# else (medical_report, prescription, lab_result, x_ray_scan, other) is
# clinical. "other" counts as clinical because nobody knows what is in it, and
# a category added later is clinical until someone lists it here.
NON_CLINICAL_CATEGORIES: frozenset[DocumentCategory] = frozenset(
    {DocumentCategory.ID_PROOF, DocumentCategory.CONSENT_FORM}
)

OWN_UPLOAD_REMOVAL_WINDOW = timedelta(hours=24)

RESTRICTED_LABEL = "Clinical document"


def is_clinical(category: DocumentCategory | str) -> bool:
    return DocumentCategory(category) not in NON_CLINICAL_CATEGORIES


def has_clinical_records(perm_ctx: PermissionContext) -> bool:
    """The Clinical records area is on (front desk: never, enforced by the resolver)."""

    if perm_ctx.membership.role == UserRole.FRONT_DESK:
        return False
    return any(
        perm_ctx.effective_scope(key) != CapabilityScope.NONE
        for key in ("assessments.view", "treatments.view")
    )


def can_open(perm_ctx: PermissionContext, document: PatientDocument) -> bool:
    return not is_clinical(document.category) or has_clinical_records(perm_ctx)


def can_remove(
    perm_ctx: PermissionContext, document: PatientDocument, now: datetime | None = None
) -> bool:
    mine = document.uploaded_by == perm_ctx.user.id
    # "Remove records" (or an older delete permission).
    granted = perm_ctx.effective_scope("documents.delete")
    if granted == CapabilityScope.ALL or (granted == CapabilityScope.OWN and mine):
        return True
    # Therapist and admin remove any document they can open.
    if perm_ctx.membership.role in (UserRole.THERAPIST, UserRole.ADMIN):
        return can_open(perm_ctx, document)
    # Anyone else: only their own upload, within 24 hours.
    if not mine or document.created_at is None:
        return False
    created = document.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - created <= OWN_UPLOAD_REMOVAL_WINDOW


async def uploader_names(session: AsyncSession, ids: Iterable[UUID | None]) -> dict[UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    users = (await session.scalars(select(User).where(User.id.in_(wanted)))).all()
    return {u.id: f"{u.first_name} {u.last_name}".strip() for u in users}


def present(
    perm_ctx: PermissionContext, document: PatientDocument, names: dict[UUID, str]
) -> PatientDocumentResponse:
    """The document as this viewer may see it."""

    data = PatientDocumentResponse.model_validate(document)
    data.can_open = can_open(perm_ctx, document)
    data.can_remove = can_remove(perm_ctx, document)
    data.uploaded_by_name = names.get(document.uploaded_by) if document.uploaded_by else None
    if not data.can_open:
        # Date and uploader only: no label, notes, kind, size or storage path.
        data.restricted = True
        data.label = RESTRICTED_LABEL
        data.notes = None
        data.category = None
        data.file_type = ""
        data.file_size = None
        data.file_url = ""
        data.treatment_id = None
    return data
