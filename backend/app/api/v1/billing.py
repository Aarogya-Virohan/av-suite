from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    get_async_session,
    get_current_clinic,
    get_current_user,
    PermissionContext,
    PermissionContextDep,
    require_capability,
)
from app.enums.permission import CapabilityScope
from app.enums.billing import InvoiceStatus, PaymentMethod, PaymentStatus
from app.enums.package import PackageStatus
from app.models.clinic import Clinic
from app.models.user import User
from app.repositories.appointment import AppointmentRepository
from app.repositories.billing import (
    InvoiceItemRepository,
    InvoiceRepository,
    PackageRepository,
    PatientPackageRepository,
    PaymentRepository,
)
from app.repositories.patient import PatientRepository
from app.schemas.billing import (
    InvoiceCreate,
    InvoiceListResponse,
    InvoiceResponse,
    InvoiceUpdate,
    PackageCreate,
    PackageListResponse,
    PackageResponse,
    PackageUpdate,
    PatientPackageCreate,
    PatientPackageListResponse,
    PatientPackageResponse,
    PatientPackageUpdate,
    PaymentCreate,
    PaymentListResponse,
    PaymentResponse,
    PaymentVoidRequest,
)
from app.services.billing import (
    BillingChangedElsewhereError,
    BillingNotFoundError,
    BillingConflictError,
    BillingDiscountPermissionError,
    BillingService,
    BillingValidationError,
    BillingPayloadValidationError,
)
from app.services.audit import changed_fields, log_event_safely

_DISCOUNT_NEEDS_PERMISSION = {
    "code": "DISCOUNT_NEEDS_PERMISSION",
    "message": "A discount above 20% needs an extra permission. Ask your admin.",
}

_CHANGED_ELSEWHERE = {
    "code": "CHANGED_ELSEWHERE",
    "message": "Someone else changed this in the meantime. Reload to see the new version.",
}


def _may_discount_over_limit(perm_ctx: PermissionContext) -> bool:
    return perm_ctx.effective_scope("invoices.discount_override") != CapabilityScope.NONE


router = APIRouter()


async def get_billing_service(
    session: AsyncSession = Depends(get_async_session),
) -> BillingService:
    """Inject BillingService with session-bound repositories."""

    return BillingService(
        package_repository=PackageRepository(session),
        patient_package_repository=PatientPackageRepository(session),
        invoice_repository=InvoiceRepository(session),
        invoice_item_repository=InvoiceItemRepository(session),
        payment_repository=PaymentRepository(session),
        patient_repository=PatientRepository(session),
        appointment_repository=AppointmentRepository(session),
    )


BillingServiceDep = Annotated[BillingService, Depends(get_billing_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]
# --- Package Catalog Endpoints ---

_PACKAGE_FIELDS = ("name", "total_sessions", "price", "validity_days", "status")


@router.post(
    "/packages", response_model=PackageResponse, status_code=status.HTTP_201_CREATED
)
async def create_package(
    payload: PackageCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.create")),
) -> PackageResponse:
    """Create a new package in the clinic catalogue."""

    try:
        package = await service.create_package(clinic.id, payload)
        await log_event_safely(
            service.package_repository.session, clinic.id, user.id, "create", "package", package.id,
            {key: getattr(package, key) for key in _PACKAGE_FIELDS},
        )
        return PackageResponse.model_validate(package)
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get(
    "/packages",
    response_model=PackageListResponse,
    dependencies=[Depends(require_capability("packages.view"))],
)
async def list_packages(
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.view")),
    status_filter: Annotated[PackageStatus | None, Query(alias="status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> PackageListResponse:
    """List package catalogue items for the authenticated clinic."""

    packages = await service.list_packages(
        clinic.id, status=status_filter, offset=offset, limit=limit
    )
    items = [PackageResponse.model_validate(p) for p in packages]
    total = await service.package_repository.count_packages(clinic_id=clinic.id, status=status_filter)
    return PackageListResponse(
        items=items, total=total, offset=offset, limit=limit
    )


@router.get(
    "/packages/{id}",
    response_model=PackageResponse,
    dependencies=[Depends(require_capability("packages.view"))],
)
async def get_package(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.view")),
) -> PackageResponse:
    """Retrieve a single package catalogue item by ID."""

    try:
        package = await service.get_package(clinic.id, id)
        return PackageResponse.model_validate(package)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.patch("/packages/{id}", response_model=PackageResponse)
async def update_package(
    id: UUID,
    payload: PackageUpdate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.edit")),
) -> PackageResponse:
    """Update a package catalogue item for the authenticated clinic."""

    try:
        # Locked before "before" is read, so the audit row shows what this change replaced.
        previous = await service.get_package(clinic.id, id, for_update=True)
        before = {key: getattr(previous, key) for key in _PACKAGE_FIELDS}
        package = await service.update_package(clinic.id, id, payload)
        changes = changed_fields(before, {key: getattr(package, key) for key in before})
        if changes:
            await log_event_safely(
                service.package_repository.session, clinic.id, user.id, "update", "package", id,
                {"name": package.name, "changes": changes},
            )
        return PackageResponse.model_validate(package)
    except BillingChangedElsewhereError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_CHANGED_ELSEWHERE) from exc
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/packages/{id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None
)
async def delete_package(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.delete")),
) -> None:
    """Delete a package catalogue item for the authenticated clinic."""

    try:
        # The row is gone afterwards, so its last values are kept in the audit log.
        package = await service.get_package(clinic.id, id, for_update=True)
        details = {key: getattr(package, key) for key in _PACKAGE_FIELDS}
        await service.delete_package(clinic.id, id)
        await log_event_safely(
            service.package_repository.session, clinic.id, user.id, "delete", "package", id, details
        )
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


# --- Patient Package Endpoints ---


@router.post(
    "/patients/{patient_id}/packages",
    response_model=PatientPackageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def sell_patient_package(
    patient_id: UUID,
    payload: PatientPackageCreate,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.assign")),
) -> PatientPackageResponse:
    """Sell or assign a treatment package to a patient."""

    if payload.patient_id != patient_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="patient_id in path does not match payload patient_id.",
        )

    try:
        patient_package = await service.sell_package(clinic.id, payload)
        return PatientPackageResponse.model_validate(patient_package)
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get(
    "/patients/{patient_id}/packages", response_model=PatientPackageListResponse
)
async def list_patient_packages_by_patient(
    patient_id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.view")),
    package_id: Annotated[UUID | None, Query(alias="package")] = None,
    status_filter: Annotated[PackageStatus | None, Query(alias="status")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> PatientPackageListResponse:
    """List treatment packages purchased by a specific patient."""

    packages = await service.list_patient_packages(
        clinic.id,
        patient_id=patient_id,
        package_id=package_id,
        status=status_filter,
        offset=offset,
        limit=limit,
    )
    items = [PatientPackageResponse.model_validate(p) for p in packages]
    total = await service.patient_package_repository.count_packages(
        clinic_id=clinic.id, patient_id=patient_id, package_id=package_id, status=status_filter
    )
    return PatientPackageListResponse(
        items=items, total=total, offset=offset, limit=limit
    )


@router.get("/patient-packages/{id}", response_model=PatientPackageResponse)
async def get_patient_package(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.view")),
) -> PatientPackageResponse:
    """Retrieve a single patient package by ID."""

    try:
        package = await service.get_patient_package(clinic.id, id)
        return PatientPackageResponse.model_validate(package)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.patch("/patient-packages/{id}", response_model=PatientPackageResponse)
async def update_patient_package(
    id: UUID,
    payload: PatientPackageUpdate,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.assign")),
) -> PatientPackageResponse:
    """Update a patient package record."""

    try:
        package = await service.update_patient_package(clinic.id, id, payload)
        return PatientPackageResponse.model_validate(package)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/patient-packages/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def delete_patient_package(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("packages.delete")),
) -> None:
    """Delete a patient package record."""

    try:
        await service.delete_patient_package(clinic.id, id)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


# --- Invoice Endpoints ---


@router.post(
    "/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED
)
async def create_invoice(
    payload: InvoiceCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    perm_ctx: PermissionContextDep,
    scope: CapabilityScope = Depends(require_capability("invoices.create")),
) -> InvoiceResponse:
    """Create a new invoice with line items for the clinic."""

    try:
        invoice = await service.create_invoice(
            clinic.id, payload, user_id=user.id,
            allow_large_discount=_may_discount_over_limit(perm_ctx),
        )
        await log_event_safely(service.invoice_repository.session, clinic.id, user.id, "create", "invoice", invoice.id,
                               {"patient_id": str(invoice.patient_id), "total_amount": str(invoice.total_amount),
                                "discount_reason": invoice.discount_reason})
        return InvoiceResponse.model_validate(invoice)
    except BillingDiscountPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_DISCOUNT_NEEDS_PERMISSION) from exc
    except BillingPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get("/invoices/outstanding-balance")
async def get_outstanding_balance(
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("invoices.view")),
    patient_id: Annotated[UUID | None, Query(alias="patient_id")] = None,
) -> dict[str, str]:
    """Retrieve total outstanding unpaid invoice balance."""

    balance = await service.get_outstanding_balance(clinic.id, patient_id=patient_id)
    return {"outstanding_balance": str(balance)}


@router.get("/invoices", response_model=InvoiceListResponse)
async def list_invoices(
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("invoices.view")),
    patient_id: Annotated[UUID | None, Query(alias="patient_id")] = None,
    status_filter: Annotated[InvoiceStatus | None, Query(alias="status")] = None,
    also_status: Annotated[InvoiceStatus | None, Query(description="A second status to list together with `status`: the screens show 'issued' and 'unpaid' as one.")] = None,
    start_date: Annotated[date | None, Query(alias="start_date")] = None,
    end_date: Annotated[date | None, Query(alias="end_date")] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    sort: Annotated[str | None, Query(max_length=30, description="issue_date, created, modified, invoice_number, patient, amount, paid, status")] = None,
    order: Annotated[Literal["asc", "desc"] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> InvoiceListResponse:
    """List invoices for the authenticated clinic with optional filtering.

    Newest issue date first by default. `sort` takes one allowlisted key, `order` asc or desc.
    Dates are India days.
    """

    invoices = await service.list_invoices(
        clinic.id,
        patient_id=patient_id,
        status=status_filter,
        also_status=also_status,
        start_date=start_date,
        end_date=end_date,
        search=search,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    items = [InvoiceResponse.model_validate(inv) for inv in invoices]
    total = await service.invoice_repository.count_invoices(
        clinic_id=clinic.id, patient_id=patient_id, status=status_filter,
        also_status=also_status, start_date=start_date, end_date=end_date, search=search,
    )
    return InvoiceListResponse(
        items=items, total=total, offset=offset, limit=limit
    )


@router.get("/invoices/{id}", response_model=InvoiceResponse)
async def get_invoice(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("invoices.view")),
) -> InvoiceResponse:
    """Retrieve an invoice by ID."""

    try:
        invoice = await service.get_invoice(clinic.id, id)
        return InvoiceResponse.model_validate(invoice)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.patch("/invoices/{id}", response_model=InvoiceResponse)
async def update_invoice(
    id: UUID,
    payload: InvoiceUpdate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    perm_ctx: PermissionContextDep,
    scope: CapabilityScope = Depends(require_capability("invoices.edit")),
) -> InvoiceResponse:
    """Update an existing invoice for the clinic."""

    try:
        # Locked before "before" is read, so the audit row shows what this change replaced.
        previous = await service.get_invoice(clinic.id, id, for_update=True)
        invoice_fields = (
            "appointment_id", "due_date", "discount_amount", "tax_amount",
            "discount_percent", "tax_percent", "status", "notes",
            "cancel_reason", "discount_reason", "total_amount",
        )
        before = {key: getattr(previous, key) for key in invoice_fields}
        invoice = await service.update_invoice(
            clinic.id, id, payload, allow_large_discount=_may_discount_over_limit(perm_ctx)
        )
        after = {key: getattr(invoice, key) for key in before}
        details = {"changes": changed_fields(before, after)}
        if "cancel_reason" in after and invoice.status == InvoiceStatus.CANCELLED:
            details["cancel_reason"] = invoice.cancel_reason
        if "discount_reason" in after:
            details["discount_reason"] = invoice.discount_reason
        await log_event_safely(service.invoice_repository.session, clinic.id, user.id, "update", "invoice", id, details)
        return InvoiceResponse.model_validate(invoice)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingDiscountPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_DISCOUNT_NEEDS_PERMISSION) from exc
    except BillingPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/invoices/{id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None
)
async def delete_invoice(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("invoices.delete")),
) -> None:
    """Delete or soft-cancel an invoice."""

    try:
        await service.delete_invoice(clinic.id, id, deleted_by=user.id)
        await log_event_safely(service.invoice_repository.session, clinic.id, user.id, "delete", "invoice", id)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/invoices/{id}/pdf", status_code=status.HTTP_200_OK)
async def generate_invoice_pdf_endpoint(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("invoices.view")),
) -> dict[str, object]:
    """Trigger PDF generation for an invoice."""

    try:
        return await service.generate_invoice_pdf_response(clinic.id, id)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.get("/invoices/{id}/pdf/download")
async def download_invoice_pdf_endpoint(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    kind: Annotated[Literal["invoice", "receipt"], Query()] = "invoice",
    payment_id: Annotated[UUID | None, Query()] = None,
    scope: CapabilityScope = Depends(require_capability("invoices.view")),
) -> Response:
    """Download the invoice, or with `kind=receipt` the payment receipt, as a
    PDF (authenticated, clinic-scoped). Decisions.md L-41.

    D-043: a receipt is per payment. `payment_id` picks the payment (404 when
    it is not a payment of this invoice); without it the receipt is for the
    latest completed payment, as before."""

    try:
        pdf_bytes, disposition = await service.generate_invoice_pdf(clinic.id, id, kind, payment_id)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    await log_event_safely(
        service.invoice_repository.session, clinic.id, user.id,
        "download", "invoice", id,
        {"kind": kind, **({"payment_id": str(payment_id)} if payment_id and kind == "receipt" else {})},
    )
    headers = {
        "Content-Disposition": disposition,
        "Cache-Control": "no-store",
    }
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)


# --- Payment Endpoints ---


@router.post(
    "/invoices/{invoice_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_payment_for_invoice(
    invoice_id: UUID,
    payload: PaymentCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("payments.record")),
) -> PaymentResponse:
    """Record a payment against a specific invoice."""

    if payload.invoice_id != invoice_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="invoice_id in path does not match payload invoice_id.",
        )

    try:
        payment = await service.record_payment(clinic.id, payload, user_id=user.id)
        await log_event_safely(service.payment_repository.session, clinic.id, user.id, "create", "payment", payment.id,
                               {"invoice_id": str(payment.invoice_id), "patient_id": str(payment.patient_id), "amount": str(payment.amount)})
        return PaymentResponse.model_validate(payment)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except BillingPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.post(
    "/payments", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED
)
async def record_payment(
    payload: PaymentCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("payments.record")),
) -> PaymentResponse:
    """Record a payment against an invoice."""

    try:
        payment = await service.record_payment(clinic.id, payload, user_id=user.id)
        await log_event_safely(service.payment_repository.session, clinic.id, user.id, "create", "payment", payment.id,
                               {"invoice_id": str(payment.invoice_id), "patient_id": str(payment.patient_id), "amount": str(payment.amount)})
        return PaymentResponse.model_validate(payment)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except BillingPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BillingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get("/payments", response_model=PaymentListResponse)
async def list_payments(
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("payments.view")),
    invoice_id: Annotated[UUID | None, Query(alias="invoice_id")] = None,
    patient_id: Annotated[UUID | None, Query(alias="patient_id")] = None,
    start_date: Annotated[date | None, Query(alias="start_date")] = None,
    end_date: Annotated[date | None, Query(alias="end_date")] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    method: Annotated[PaymentMethod | None, Query()] = None,
    payment_status: Annotated[PaymentStatus | None, Query(alias="status")] = None,
    sort: Annotated[str | None, Query(max_length=30, description="payment_date, created, modified, receipt_number, patient, amount, method, status")] = None,
    order: Annotated[Literal["asc", "desc"] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> PaymentListResponse:
    """List payment transactions for the clinic, newest payment first unless `sort` / `order` say otherwise."""

    payments = await service.list_payments(
        clinic.id,
        invoice_id=invoice_id,
        patient_id=patient_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        method=method,
        status=payment_status,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    items = [PaymentResponse.model_validate(p) for p in payments]
    total = await service.payment_repository.count_payments(
        clinic_id=clinic.id, invoice_id=invoice_id, patient_id=patient_id,
        start_date=start_date, end_date=end_date, search=search,
        method=method, status=payment_status,
    )
    return PaymentListResponse(
        items=items, total=total, offset=offset, limit=limit
    )


@router.get("/payments/{id}", response_model=PaymentResponse)
async def get_payment(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("payments.view")),
) -> PaymentResponse:
    """Retrieve a single payment record by ID."""

    try:
        payment = await service.get_payment(clinic.id, id)
        return PaymentResponse.model_validate(payment)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.post("/payments/{id}/void", response_model=PaymentResponse)
async def void_payment(
    id: UUID,
    payload: PaymentVoidRequest,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: BillingServiceDep,
    scope: CapabilityScope = Depends(require_capability("payments.delete")),
) -> PaymentResponse:
    """Void a payment while retaining its audit trail and database row."""

    try:
        previous = await service.get_payment(clinic.id, id)
        before = {"status": previous.status, "void_reason": previous.void_reason, "voided_by": previous.voided_by}
        payment, _, old_paid, new_paid = await service.void_payment(
            clinic.id, id, payload.reason, user.id
        )
        await log_event_safely(
            service.payment_repository.session, clinic.id, user.id, "void", "payment", id,
            {
                "reason": payment.void_reason,
                "invoice_id": str(payment.invoice_id),
                "amount": str(payment.amount),
                "changes": changed_fields(
                    before,
                    {"status": payment.status, "void_reason": payment.void_reason, "voided_by": payment.voided_by},
                ),
                "invoice_paid_amount": [str(old_paid), str(new_paid)],
            },
        )
        return PaymentResponse.model_validate(payment)
    except BillingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BillingPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except BillingConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
