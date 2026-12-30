from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, select

from app.services.invoice_pdf import (
    InvoiceDoc,
    InvoiceLine,
    ReceiptPayment,
    document_number,
    money,
    render_invoice_pdf,
)
from app.enums.billing import InvoiceStatus, PaymentMethod, PaymentStatus
from app.enums.package import PackageStatus
from app.models.billing import Invoice, Package, PatientPackage, Payment
from app.core.timezone import clinic_today
from app.services.document_numbers import IST, INV, RCP, next_financial_number
from app.services.download_names import document_disposition
from app.models.clinic import Clinic
from app.models.clinic_fee_item import ClinicFeeItem
from app.services.usage_events import record_usage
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
    MONEY_MAX,
    InvoiceCreate,
    InvoiceItemCreate,
    InvoiceUpdate,
    PackageCreate,
    PackageUpdate,
    PatientPackageCreate,
    PatientPackageUpdate,
    PaymentCreate,
)
from app.services.patient_number import format_patient_id
from app.utils.whatsapp import build_whatsapp_link


class BillingValidationError(Exception):
    """Raised when validation fails for billing operations."""


class BillingPayloadValidationError(BillingValidationError):
    """Raised when calculated payload fields contradict their percentages."""


AMOUNT_ROUNDING_TOLERANCE = Decimal("0.005")
DISCOUNT_REASON_THRESHOLD = 20


class BillingNotFoundError(Exception):
    """Raised when a billing resource is not found."""


class BillingConflictError(Exception):
    """Raised when a billing action conflicts with the resource's current state."""


class BillingChangedElsewhereError(Exception):
    """Raised when the row changed after the form that is being saved was opened."""


class BillingDiscountPermissionError(Exception):
    """Raised when a discount above the D-041 limit needs the extra permission."""


def _india_day(value: datetime) -> date:
    """The day of a payment or an invoice in India; without a time zone it is UTC, as stored."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    try:
        return value.astimezone(IST).date()
    except OverflowError:  # the last hours of year 9999
        return value.date()


def _discount_over_limit(
    subtotal: Decimal, discount_amount: Decimal, discount_percent: Decimal | None
) -> bool:
    # A percent discount is judged by its percent: the rupee amount is rounded
    # to paise and can sit a fraction above 20% of the subtotal (20% of 333.33
    # is 66.67), which must not count at exactly 20%.
    if discount_percent is not None:
        return discount_percent > DISCOUNT_REASON_THRESHOLD
    return discount_amount > subtotal * Decimal(DISCOUNT_REASON_THRESHOLD) / Decimal("100")


def _validated_discount_reason(
    subtotal: Decimal,
    discount_amount: Decimal,
    discount_percent: Decimal | None,
    reason: str | None,
) -> str | None:
    normalized = reason.strip() if reason is not None else None
    reason_required = _discount_over_limit(subtotal, discount_amount, discount_percent)
    if reason_required and not normalized:
        raise BillingPayloadValidationError(
            "discount_reason is required for discounts greater than 20%."
        )
    return normalized or None


def _paise(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _checked_line(line: dict[str, object]) -> InvoiceItemCreate:
    """One entry of the older `line_items` input, held to the same rules as `items`."""

    try:
        return InvoiceItemCreate(
            description=str(line.get("description", "Line item") or ""),
            quantity=line.get("quantity", 1),
            unit_price=line.get("unit_price", line.get("amount", "0.00")),
        )
    except ValidationError as exc:
        first = exc.errors()[0]
        field = first["loc"][0] if first["loc"] else ""
        if first["type"] == "value_error":
            message = first["msg"].removeprefix("Value error, ")
        elif field == "quantity":
            message = "The quantity of every invoice line must be a whole number from 1."
        else:
            message = "The price of every invoice line must be a number and not below 0."
        raise BillingPayloadValidationError(message) from exc


def _check_amount_fits(*amounts: Decimal) -> None:
    if any(amount > MONEY_MAX for amount in amounts):
        raise BillingPayloadValidationError(
            f"The invoice amount is too large. The highest possible amount is {money(MONEY_MAX)}."
        )


def _status_from_payments(
    total: Decimal, paid: Decimal, wanted: InvoiceStatus
) -> InvoiceStatus:
    """The status an open invoice has with this total and this much paid.

    A total of 0 has nothing left to pay, so it counts as paid (BT-D3).
    """

    if paid >= total:
        return InvoiceStatus.PAID
    if paid > Decimal("0.00"):
        return wanted if wanted == InvoiceStatus.OVERDUE else InvoiceStatus.PARTIAL
    if wanted in (InvoiceStatus.PAID, InvoiceStatus.PARTIAL):
        return InvoiceStatus.UNPAID
    return wanted


class BillingService:
    """Service managing package catalogue, patient packages, invoices, line items, and payments with clinic isolation."""

    package_repository: PackageRepository
    patient_package_repository: PatientPackageRepository
    invoice_repository: InvoiceRepository
    invoice_item_repository: InvoiceItemRepository
    payment_repository: PaymentRepository
    patient_repository: PatientRepository
    appointment_repository: AppointmentRepository

    def __init__(
        self,
        package_repository: PackageRepository,
        patient_package_repository: PatientPackageRepository,
        invoice_repository: InvoiceRepository,
        invoice_item_repository: InvoiceItemRepository,
        payment_repository: PaymentRepository,
        patient_repository: PatientRepository,
        appointment_repository: AppointmentRepository,
    ) -> None:
        """Inject billing repositories and verification repositories."""

        self.package_repository = package_repository
        self.patient_package_repository = patient_package_repository
        self.invoice_repository = invoice_repository
        self.invoice_item_repository = invoice_item_repository
        self.payment_repository = payment_repository
        self.patient_repository = patient_repository
        self.appointment_repository = appointment_repository

    # --- Package Catalog Methods ---

    async def create_package(self, clinic_id: UUID, payload: PackageCreate) -> Package:
        """Create a new treatment package in the clinic catalogue."""

        package_data = payload.model_dump()
        package_data["clinic_id"] = clinic_id
        package_data["status"] = PackageStatus.ACTIVE
        package = await self.package_repository.create(package_data)
        await self.package_repository.session.commit()
        return package

    async def get_package(
        self, clinic_id: UUID, package_id: UUID, *, for_update: bool = False
    ) -> Package:
        """Retrieve a clinic-scoped package; for_update locks its row until the commit."""

        if for_update:
            package = await self.package_repository.session.scalar(
                select(Package)
                .where(Package.id == package_id, Package.clinic_id == clinic_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        else:
            package = await self.package_repository.get_by_id(
                package_id, clinic_id=clinic_id
            )
        if package is None:
            raise BillingNotFoundError(
                "This package was not found. It may have been removed."
            )
        return package

    async def list_packages(
        self,
        clinic_id: UUID,
        *,
        status: PackageStatus | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Package]:
        """List package catalogue items for a clinic."""

        return await self.package_repository.list_packages(
            clinic_id=clinic_id,
            status=status,
            offset=offset,
            limit=limit,
        )

    async def update_package(
        self, clinic_id: UUID, package_id: UUID, payload: PackageUpdate
    ) -> Package:
        """Update a package in the clinic catalogue."""

        package = await self.get_package(clinic_id, package_id)
        update_data = payload.model_dump(exclude_unset=True)
        expected = update_data.pop("expected_updated_at", None)
        if expected is not None:
            await self.package_repository.session.refresh(package, with_for_update=True)
            if expected != package.updated_at:
                raise BillingChangedElsewhereError()
        if not update_data:
            return package
        updated = await self.package_repository.update(package, update_data)
        await self.package_repository.session.commit()
        return updated

    async def delete_package(self, clinic_id: UUID, package_id: UUID) -> None:
        """Delete a package from the catalogue for the clinic."""

        package = await self.get_package(clinic_id, package_id, for_update=True)
        await self.package_repository.delete(package)
        await self.package_repository.session.commit()

    # --- Patient Package Methods ---

    async def sell_package(
        self, clinic_id: UUID, payload: PatientPackageCreate
    ) -> PatientPackage:
        """Sell or assign a treatment package to a patient."""

        patient = await self.patient_repository.get_by_patient_id(
            payload.patient_id, clinic_id=clinic_id
        )
        if patient is None:
            raise BillingValidationError(
                "This patient was not found. It may have been removed."
            )

        if payload.package_id is not None:
            catalog_package = await self.package_repository.get_by_id(
                payload.package_id, clinic_id=clinic_id
            )
            if catalog_package is None:
                raise BillingValidationError(
                    "This package was not found. It may have been removed."
                )

        package_data = payload.model_dump()
        package_data.update(
            {
                "clinic_id": clinic_id,
                "completed_sessions": 0,
                "status": PackageStatus.ACTIVE,
            }
        )

        sold = await self.patient_package_repository.create(package_data)
        await self.patient_package_repository.session.commit()
        return sold

    async def get_patient_package(
        self, clinic_id: UUID, patient_package_id: UUID
    ) -> PatientPackage:
        """Retrieve a patient package ensuring clinic scoping."""

        package = await self.patient_package_repository.get_by_id(
            patient_package_id, clinic_id=clinic_id
        )
        if package is None:
            raise BillingNotFoundError(
                "This package of the patient was not found. It may have been removed."
            )
        return package

    async def list_patient_packages(
        self,
        clinic_id: UUID,
        *,
        patient_id: UUID | None = None,
        package_id: UUID | None = None,
        status: PackageStatus | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[PatientPackage]:
        """List patient packages for a clinic with optional filters."""

        return await self.patient_package_repository.list_packages(
            clinic_id=clinic_id,
            patient_id=patient_id,
            package_id=package_id,
            status=status,
            offset=offset,
            limit=limit,
        )

    async def update_patient_package(
        self, clinic_id: UUID, patient_package_id: UUID, payload: PatientPackageUpdate
    ) -> PatientPackage:
        """Update a patient treatment package."""

        package = await self.get_patient_package(clinic_id, patient_package_id)
        update_data = payload.model_dump(exclude_unset=True)

        if payload.completed_sessions is not None:
            if payload.completed_sessions > package.total_sessions:
                raise BillingValidationError(
                    f"The package has {package.total_sessions} sessions, so {payload.completed_sessions} cannot be completed."
                )
            if payload.completed_sessions == package.total_sessions:
                update_data["status"] = PackageStatus.COMPLETED

        if not update_data:
            return package

        updated = await self.patient_package_repository.update(package, update_data)
        await self.patient_package_repository.session.commit()
        return updated

    async def delete_patient_package(
        self, clinic_id: UUID, patient_package_id: UUID
    ) -> None:
        """Delete a patient package record for the clinic."""

        package = await self.get_patient_package(clinic_id, patient_package_id)
        await self.patient_package_repository.delete(package)
        await self.patient_package_repository.session.commit()

    # --- Invoice Methods ---

    async def create_invoice(
        self,
        clinic_id: UUID,
        payload: InvoiceCreate,
        user_id: UUID | None = None,
        *,
        allow_large_discount: bool = True,
    ) -> Invoice:
        """Create a clinic-scoped invoice with line items, calculating subtotal and total."""

        # The invoice number follows the issue date, so a date in the future
        # took a number of the next financial year (as for payments, LIVE-B4).
        if _india_day(payload.issue_date) > clinic_today():
            raise BillingPayloadValidationError(
                "The issue date cannot be in the future. Choose today or an earlier day."
            )
        patient = await self.patient_repository.get_by_patient_id(
            payload.patient_id, clinic_id=clinic_id
        )
        if patient is None:
            raise BillingValidationError(
                "This patient was not found. It may have been removed."
            )

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(
                payload.appointment_id, clinic_id=clinic_id
            )
            if appointment is None:
                raise BillingValidationError(
                    "This appointment was not found. It may have been removed."
                )

        subtotal = Decimal("0.00")
        items_data: list[dict[str, object]] = []
        json_line_items: list[dict[str, object]] = []

        if payload.items:
            for item in payload.items:
                item_total = Decimal(item.quantity) * item.unit_price
                subtotal += item_total
                items_data.append(
                    {
                        "clinic_id": clinic_id,
                        "description": item.description,
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "total_price": item_total,
                    }
                )
                json_line_items.append(
                    {
                        "description": item.description,
                        "quantity": item.quantity,
                        "unit_price": str(item.unit_price),
                        "total_price": str(item_total),
                    }
                )
        elif payload.line_items:
            json_line_items = list(payload.line_items)
            for li in payload.line_items:
                item = _checked_line(li)
                item_total = Decimal(item.quantity) * item.unit_price
                subtotal += item_total
                items_data.append(
                    {
                        "clinic_id": clinic_id,
                        "description": item.description,
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "total_price": item_total,
                    }
                )
        _check_amount_fits(*(row["total_price"] for row in items_data), subtotal)
        await self._check_fixed_fees(
            clinic_id,
            [(item.fee_item_id, item.description, item.unit_price) for item in payload.items]
            or [(None, row["description"], row["unit_price"]) for row in items_data],
        )

        discount_amount = payload.discount_amount
        tax_amount = payload.tax_amount
        if payload.discount_percent is not None:
            expected_discount = (subtotal * payload.discount_percent / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if "discount_amount" in payload.model_fields_set and abs(discount_amount - expected_discount) > AMOUNT_ROUNDING_TOLERANCE:
                raise BillingPayloadValidationError("discount_amount does not match discount_percent.")
            discount_amount = expected_discount
        taxable_subtotal = subtotal - discount_amount
        if payload.tax_percent is not None:
            expected_tax = (taxable_subtotal * payload.tax_percent / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if "tax_amount" in payload.model_fields_set and abs(tax_amount - expected_tax) > AMOUNT_ROUNDING_TOLERANCE:
                raise BillingPayloadValidationError("tax_amount does not match tax_percent.")
            tax_amount = expected_tax
        # The 20% rule below looks at the discount as sent; what is stored is in
        # whole paise, so that the total always matches its parts.
        sent_discount = discount_amount
        discount_amount, tax_amount = _paise(discount_amount), _paise(tax_amount)
        total_amount = subtotal - discount_amount + tax_amount
        if total_amount < Decimal("0.00"):
            raise BillingValidationError("Total invoice amount cannot be negative.")
        _check_amount_fits(tax_amount, total_amount)

        if not allow_large_discount and _discount_over_limit(subtotal, sent_discount, payload.discount_percent):
            raise BillingDiscountPermissionError()
        discount_reason = _validated_discount_reason(
            subtotal, sent_discount, payload.discount_percent, payload.discount_reason
        )

        invoice_data = payload.model_dump(
            exclude={"items", "line_items", "invoice_number"}
        )
        invoice_data.update(
            discount_amount=discount_amount,
            tax_amount=tax_amount,
            discount_reason=discount_reason,
        )
        invoice_data.update(
            {
                "clinic_id": clinic_id,
                "subtotal": subtotal,
                "total_amount": total_amount,
                "paid_amount": Decimal("0.00"),
                "status": _status_from_payments(
                    total_amount, Decimal("0.00"), InvoiceStatus.ISSUED
                ),
                "line_items": json_line_items,
            }
        )

        # D-043: INV-<FY>-<6 digits>, counted per clinic per Indian financial
        # year of the issue date, from the shared server-side counter
        # (services/document_numbers.py). Invoices issued before 27 Nov 2026
        # keep their INV-0001 style number. The clinic-scoped unique
        # constraint remains the final guard.
        for attempt in range(3):
            invoice_data["invoice_number"] = await next_financial_number(
                self.invoice_repository.session,
                clinic_id,
                INV,
                invoice_data.get("issue_date"),
            )
            invoice_id = uuid4()
            invoice_data.update(
                {
                    "id": invoice_id,
                    # Keep the invoice_number from the counter, only update the ID
                }
            )
            try:
                invoice = await self.invoice_repository.create(invoice_data)
                break
            except IntegrityError as exc:
                if not self._is_invoice_number_conflict(exc):
                    raise
                await self.invoice_repository.session.rollback()
                if attempt == 2:
                    raise BillingValidationError(
                        "Could not allocate a unique invoice number. Please retry."
                    ) from exc

        for item_dict in items_data:
            item_dict["invoice_id"] = invoice.id
            await self.invoice_item_repository.create(item_dict)

        loaded_invoice = await self.invoice_repository.get_by_id_with_items(
            invoice.id, clinic_id=clinic_id
        )
        if loaded_invoice is None:
            raise BillingNotFoundError(
                f"Created invoice '{invoice.id}' could not be reloaded."
            )
        await self.invoice_repository.session.flush()
        clinic = await self.invoice_repository.session.get(Clinic, clinic_id)
        if clinic is not None:
            await record_usage(self.invoice_repository.session, clinic, user_id, "crm", "invoice_created")
        await self.invoice_repository.session.commit()
        return loaded_invoice

    async def _check_fixed_fees(
        self, clinic_id: UUID, lines: list[tuple[UUID | None, str, Decimal]]
    ) -> None:
        """Refuse another price for a fee whose price is fixed in the fee list (BT-D11).

        A line belongs to a fee by the id the form sends, else by its text.
        """

        def key(name: str) -> str:
            return " ".join(name.split()).casefold()

        fees = list(await self.invoice_repository.session.scalars(
            select(ClinicFeeItem).where(
                ClinicFeeItem.clinic_id == clinic_id, ClinicFeeItem.active.is_(True)
            )
        ))
        if all(fee.price_editable for fee in fees):
            return
        for fee_id, description, price in lines:
            matches = [fee for fee in fees if fee.id == fee_id] or [
                fee for fee in fees if key(fee.name) == key(description)
            ]
            # Two entries can share a name: one that fits is enough.
            if matches and not any(fee.price_editable or fee.default_price == price for fee in matches):
                fee = matches[0]
                raise BillingPayloadValidationError(
                    f'The price of "{fee.name}" is fixed at {money(fee.default_price)} in the fee list. '
                    "Remove this line and add it again from the fee list."
                )

    async def get_invoice(
        self, clinic_id: UUID, invoice_id: UUID, *, for_update: bool = False
    ) -> Invoice:
        """Retrieve a clinic-scoped invoice; for_update locks its row until the commit."""

        lock = {"for_update": True} if for_update else {}
        invoice = await self.invoice_repository.get_by_id_with_items(
            invoice_id, clinic_id=clinic_id, **lock
        )
        if invoice is None:
            raise BillingNotFoundError(
                "This invoice was not found."
            )
        return invoice

    async def list_invoices(
        self,
        clinic_id: UUID,
        *,
        patient_id: UUID | None = None,
        status: InvoiceStatus | None = None,
        also_status: InvoiceStatus | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search: str | None = None,
        sort: str | None = None,
        order: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Invoice]:
        """List clinic-scoped invoices with optional filters."""

        return await self.invoice_repository.list_invoices(
            clinic_id=clinic_id,
            patient_id=patient_id,
            status=status,
            also_status=also_status,
            start_date=start_date,
            end_date=end_date,
            search=search,
            sort=sort,
            order=order,
            offset=offset,
            limit=limit,
        )

    async def update_invoice(
        self,
        clinic_id: UUID,
        invoice_id: UUID,
        payload: InvoiceUpdate,
        *,
        allow_large_discount: bool = True,
    ) -> Invoice:
        """Update an invoice for the clinic. The payments on it decide what may change (BT-B4)."""

        # Locked: a payment, a cancel or another change at the same moment waits.
        invoice = await self.get_invoice(clinic_id, invoice_id, for_update=True)
        update_data = payload.model_dump(exclude_unset=True)
        # Keys the caller actually sent. update_data gains derived keys below
        # (discount_amount from a stored percent), so decisions about what the
        # caller changed must use this set.
        sent = set(update_data)
        if (
            update_data.get("status") == InvoiceStatus.DRAFT
            and invoice.status != InvoiceStatus.DRAFT
        ):
            # Only drafts can be deleted; moving an issued invoice back to
            # draft would reopen that path for paid or cancelled invoices.
            raise BillingConflictError("An issued invoice cannot be moved back to draft.")
        wanted_status = update_data.get("status")
        if wanted_status is not None and invoice.status == InvoiceStatus.CANCELLED:
            raise BillingConflictError(
                "This invoice is already cancelled."
                if wanted_status == InvoiceStatus.CANCELLED
                else "A cancelled invoice cannot be opened again. Create a new invoice."
            )
        if wanted_status == InvoiceStatus.CANCELLED and invoice.paid_amount > Decimal("0.00"):
            raise BillingConflictError(
                "Money has been received on this invoice. Void the payments first, then cancel it."
            )
        if "cancel_reason" in update_data and update_data["cancel_reason"] is not None:
            update_data["cancel_reason"] = update_data["cancel_reason"].strip() or None

        discount_percent = update_data.get("discount_percent", invoice.discount_percent)
        tax_percent = update_data.get("tax_percent", invoice.tax_percent)
        discount_amount = update_data.get("discount_amount", invoice.discount_amount)
        tax_amount = update_data.get("tax_amount", invoice.tax_amount)
        # Amounts are worked out again only when this request sends one of them.
        # Notes or a cancel must not touch the stored amounts of an old invoice.
        amounts_sent = bool(sent & {"discount_amount", "discount_percent", "tax_amount", "tax_percent"})
        if amounts_sent and discount_percent is not None:
            expected = (invoice.subtotal * discount_percent / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if "discount_amount" in update_data and abs(discount_amount - expected) > AMOUNT_ROUNDING_TOLERANCE:
                raise BillingPayloadValidationError("discount_amount does not match discount_percent.")
            discount_amount = expected
            update_data["discount_amount"] = expected
        if amounts_sent and tax_percent is not None:
            expected = ((invoice.subtotal - discount_amount) * tax_percent / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if "tax_amount" in update_data and abs(tax_amount - expected) > AMOUNT_ROUNDING_TOLERANCE:
                raise BillingPayloadValidationError("tax_amount does not match tax_percent.")
            tax_amount = expected
            update_data["tax_amount"] = expected
        # The reason rule applies when this request sets or changes the
        # discount. Invoices issued before the rule existed may carry a large
        # discount with no reason; editing notes or cancelling them must work.
        if sent & {"discount_amount", "discount_percent", "discount_reason"}:
            # Only a change of the discount needs the extra permission; sending
            # back the discount an invoice already has does not.
            changed = (discount_amount, discount_percent) != (invoice.discount_amount, invoice.discount_percent)
            if changed and not allow_large_discount and _discount_over_limit(invoice.subtotal, discount_amount, discount_percent):
                raise BillingDiscountPermissionError()
            update_data["discount_reason"] = _validated_discount_reason(
                invoice.subtotal,
                discount_amount,
                discount_percent,
                update_data.get("discount_reason", invoice.discount_reason),
            )
        total_amount = invoice.total_amount
        if amounts_sent:
            update_data["discount_amount"] = _paise(discount_amount)
            update_data["tax_amount"] = _paise(tax_amount)
            total_amount = invoice.subtotal - update_data["discount_amount"] + update_data["tax_amount"]
            update_data["total_amount"] = total_amount
            if total_amount < Decimal("0.00"):
                raise BillingValidationError("Total invoice amount cannot be negative.")
            _check_amount_fits(tax_amount, total_amount)
            if total_amount < invoice.paid_amount and total_amount < invoice.total_amount:
                raise BillingConflictError(
                    f"{money(invoice.paid_amount)} is already paid on this invoice, so the total "
                    "cannot be lower than that. Void a payment first."
                )
        status_changes = wanted_status is not None and wanted_status != invoice.status
        if (status_changes or total_amount != invoice.total_amount) and (
            wanted_status or invoice.status
        ) not in (InvoiceStatus.CANCELLED, InvoiceStatus.DRAFT):
            settled = _status_from_payments(
                total_amount, invoice.paid_amount, wanted_status or invoice.status
            )
            if status_changes and settled != wanted_status:
                raise BillingConflictError(
                    "The status follows the payments. Record or void a payment to change it."
                )
            update_data["status"] = settled

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(
                payload.appointment_id, clinic_id=clinic_id
            )
            if appointment is None:
                raise BillingValidationError(
                    "This appointment was not found. It may have been removed."
                )

        if not update_data:
            return invoice

        updated = await self.invoice_repository.update(invoice, update_data)
        await self.invoice_repository.session.commit()
        # Re-load the eager response relationships after commit. The repository
        # update returns the changed ORM row with unloaded relationships, which
        # cannot be serialized safely from an async endpoint.
        return await self.get_invoice(clinic_id, updated.id)

    async def delete_invoice(
        self, clinic_id: UUID, invoice_id: UUID, deleted_by: UUID | None = None
    ) -> None:
        """Delete or cancel an invoice for the clinic."""

        invoice = await self.get_invoice(clinic_id, invoice_id)
        if invoice.status != InvoiceStatus.DRAFT:
            raise BillingConflictError("Only draft invoices can be deleted.")
        await self.invoice_repository.delete(invoice, deleted_by=deleted_by)
        await self.invoice_repository.session.commit()

    # --- Payment Methods ---

    @staticmethod
    def _is_invoice_number_conflict(exc: IntegrityError) -> bool:
        """Recognize only the clinic-scoped invoice-number unique violation."""
        original = exc.orig
        constraint_name = getattr(
            getattr(original, "diag", None), "constraint_name", None
        )
        constraint_name = constraint_name or getattr(original, "constraint_name", None)
        if constraint_name == "uq_invoices_clinic_invoice_number":
            return True
        return (
            "unique constraint failed: invoices.clinic_id, invoices.invoice_number"
            in str(original).lower()
            or 'unique constraint "uq_invoices_clinic_invoice_number"'
            in str(original).lower()
        )

    async def record_payment(self, clinic_id: UUID, payload: PaymentCreate, user_id: UUID | None = None) -> Payment:
        """Record a payment against an invoice and update invoice status."""

        # LIVE-B4: the receipt number follows the payment date, so a date in
        # the future took a number of the next financial year.
        if _india_day(payload.payment_date) > clinic_today():
            raise BillingPayloadValidationError(
                "The payment date cannot be in the future. Choose today or an earlier day."
            )
        invoice = await self.invoice_repository.get_by_id_with_items(
            payload.invoice_id, clinic_id=clinic_id, for_update=True
        )
        if invoice is None:
            raise BillingNotFoundError(
                "This invoice was not found."
            )
        # Read under the row lock, so an invoice cancelled a moment ago counts.
        if invoice.status == InvoiceStatus.CANCELLED:
            raise BillingConflictError(
                "This invoice is cancelled, so it cannot take a payment."
            )
        if invoice.status == InvoiceStatus.DRAFT:
            raise BillingConflictError(
                "This invoice is still a draft, so it cannot take a payment."
            )
        patient = await self.patient_repository.get_by_patient_id(
            payload.patient_id, clinic_id=clinic_id
        )

        if patient is None:
            raise BillingValidationError(
                "This patient was not found. It may have been removed."
            )

        if invoice.patient_id != payload.patient_id:
            raise BillingValidationError(
                "This invoice belongs to another patient."
            )

        remaining_balance = invoice.total_amount - invoice.paid_amount
        if payload.amount > remaining_balance:
            raise BillingValidationError(
                f"The amount is more than the balance of this invoice ({money(remaining_balance)})."
            )

        payment_data = payload.model_dump()
        payment_data["clinic_id"] = clinic_id
        # D-043: one receipt per payment, RCP-<FY>-<6 digits> by payment date.
        payment_data["receipt_number"] = await next_financial_number(
            self.payment_repository.session,
            clinic_id,
            RCP,
            payment_data.get("payment_date"),
        )
        payment = await self.payment_repository.create(payment_data)

        new_paid_amount = invoice.paid_amount + payload.amount
        new_status = invoice.status

        if new_paid_amount >= invoice.total_amount:
            new_status = InvoiceStatus.PAID
        elif new_paid_amount > Decimal("0.00"):
            new_status = InvoiceStatus.PARTIAL

        await self.invoice_repository.update(
            invoice,
            {"paid_amount": new_paid_amount, "status": new_status},
        )
        # Build the response object, including its patient, before committing.
        # A failed reload/serialization must not leave a payment that a caller
        # may retry and accidentally duplicate.
        loaded_payment = await self.payment_repository.get_by_id_with_patient(
            payment.id, clinic_id=clinic_id
        )
        if loaded_payment is None:
            raise BillingNotFoundError(f"Created payment '{payment.id}' could not be reloaded.")
        await self.payment_repository.session.flush()
        clinic = await self.payment_repository.session.get(Clinic, clinic_id)
        if clinic is not None:
            await record_usage(self.payment_repository.session, clinic, user_id, "crm", "payment_recorded")
        await self.payment_repository.session.commit()
        return loaded_payment

    async def get_payment(self, clinic_id: UUID, payment_id: UUID) -> Payment:
        """Retrieve a single payment by ID ensuring clinic scoping."""

        payment = await self.payment_repository.get_by_id_with_patient(
            payment_id, clinic_id=clinic_id
        )
        if payment is None:
            raise BillingNotFoundError(
                "This payment was not found."
            )
        return payment

    async def list_payments(
        self,
        clinic_id: UUID,
        *,
        invoice_id: UUID | None = None,
        patient_id: UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search: str | None = None,
        method: PaymentMethod | None = None,
        status: PaymentStatus | None = None,
        sort: str | None = None,
        order: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Payment]:
        """List clinic-scoped payments with optional filters."""

        return await self.payment_repository.list_payments(
            clinic_id=clinic_id,
            invoice_id=invoice_id,
            patient_id=patient_id,
            start_date=start_date,
            end_date=end_date,
            search=search,
            method=method,
            status=status,
            sort=sort,
            order=order,
            offset=offset,
            limit=limit,
        )

    async def void_payment(
        self, clinic_id: UUID, payment_id: UUID, reason: str, voided_by: UUID
    ) -> tuple[Payment, Invoice, Decimal, Decimal]:
        """Void a payment and recalculate its invoice in one transaction."""

        normalized_reason = reason.strip()
        if len(normalized_reason) < 5:
            raise BillingPayloadValidationError(
                "reason must contain at least 5 non-whitespace characters."
            )
        payment_statement = (
            select(Payment)
            .where(Payment.id == payment_id, Payment.clinic_id == clinic_id)
            .with_for_update()
            # The route has read this payment before the lock. Without this the
            # session keeps that old copy and a second void at the same moment
            # still sees "completed" (BT-D4).
            .execution_options(populate_existing=True)
        )
        payment = await self.payment_repository.session.scalar(payment_statement)
        if payment is None:
            raise BillingNotFoundError(
                "This payment was not found."
            )
        invoice = await self.invoice_repository.get_by_id_with_items(
            payment.invoice_id, clinic_id=clinic_id, for_update=True
        )
        if invoice is None:
            raise BillingNotFoundError(
                "This invoice was not found."
            )
        if payment.status == PaymentStatus.VOIDED:
            raise BillingConflictError("Payment has already been voided.")

        previous_paid = invoice.paid_amount
        payment.status = PaymentStatus.VOIDED
        payment.void_reason = normalized_reason
        payment.voided_by = voided_by
        await self.payment_repository.session.flush()
        recalculated_paid = await self.payment_repository.session.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.clinic_id == clinic_id,
                Payment.status != PaymentStatus.VOIDED,
            )
        )
        recalculated_paid = Decimal(recalculated_paid or 0)
        if invoice.status == InvoiceStatus.CANCELLED:
            updated_invoice = await self.invoice_repository.update(
                invoice, {"paid_amount": recalculated_paid}
            )
        else:
            recalculated_status = (
                InvoiceStatus.PAID
                if recalculated_paid >= invoice.total_amount
                else InvoiceStatus.PARTIAL
                if recalculated_paid > 0
                else InvoiceStatus.UNPAID
            )
            updated_invoice = await self.invoice_repository.update(
                invoice,
                {"paid_amount": recalculated_paid, "status": recalculated_status},
            )
        loaded_payment = await self.payment_repository.get_by_id_with_patient(
            payment.id, clinic_id=clinic_id
        )
        if loaded_payment is None:
            raise BillingNotFoundError(
                f"Voided payment '{payment_id}' could not be reloaded."
            )
        await self.payment_repository.session.commit()
        return loaded_payment, updated_invoice, previous_paid, recalculated_paid

    async def build_invoice_document(
        self,
        clinic_id: UUID,
        invoice_id: UUID,
        kind: str = "invoice",
        payment_id: UUID | None = None,
    ) -> InvoiceDoc:
        """Collect everything the invoice or receipt PDF prints (L-41)."""

        from app.models.clinic import Clinic

        invoice = await self.get_invoice(clinic_id, invoice_id)
        clinic = await self.invoice_repository.session.get(Clinic, clinic_id)
        patient = invoice.patient
        if patient is None:
            patient = await self.patient_repository.get_by_patient_id(
                invoice.patient_id, clinic_id=clinic_id
            )
        patient_name = (patient.full_name if patient else "").strip() or (
            f"Patient #{str(invoice.patient_id)[:8].upper()}"
        )
        if invoice.items:
            lines = [
                InvoiceLine(i.description, i.quantity, i.unit_price, i.total_price)
                for i in invoice.items
            ]
        else:
            lines = [
                InvoiceLine(
                    str(li.get("description", "")),
                    li.get("quantity", ""),
                    li.get("unit_price"),
                    li.get("total_price"),
                )
                for li in (invoice.line_items or [])
                if isinstance(li, dict)
            ]
        # Same source as the CRM receipt (GET /payments?invoice_id=), not the
        # invoice.payments relationship, which can be stale in a long session.
        receipt_rows = (
            await self.list_payments(clinic_id, invoice_id=invoice.id, limit=500)
            if kind == "receipt"
            else []
        )
        payments = [
            ReceiptPayment(
                p.payment_date,
                getattr(p.payment_method, "value", p.payment_method),
                p.transaction_reference,
                p.amount,
                getattr(p.status, "value", p.status),
                p.receipt_number,
            )
            for p in receipt_rows
        ]
        # D-043: one receipt per payment. Without payment_id the receipt is for
        # the latest completed payment, as the old receipt button did.
        selected = None
        if kind == "receipt" and payment_id is not None:
            match = [i for i, p in enumerate(receipt_rows) if p.id == payment_id]
            if not match:
                raise BillingNotFoundError(
                    "This payment was not found on this invoice."
                )
            selected = payments[match[0]]
        return InvoiceDoc(
            payment=selected,
            kind="receipt" if kind == "receipt" else "invoice",
            invoice_number=invoice.invoice_number,
            status=getattr(invoice.status, "value", invoice.status),
            issue_date=invoice.issue_date,
            due_date=invoice.due_date,
            clinic_name=(clinic.name if clinic else "") or "Clinic",
            clinic_logo=clinic.branding_logo_url if clinic else None,
            address_line=clinic.address_line if clinic else None,
            city=clinic.city if clinic else None,
            state=clinic.state if clinic else None,
            pincode=clinic.pincode if clinic else None,
            phone=clinic.phone if clinic else None,
            email=clinic.email if clinic else None,
            registration_number=clinic.registration_number if clinic else None,
            gstin=clinic.gstin if clinic else None,
            authorised_person=clinic.authorised_person if clinic else None,
            patient_name=patient_name,
            patient_phone=patient.phone if patient else None,
            patient_id=format_patient_id(
                clinic.code if clinic else None, patient.display_number if patient else None
            ),
            subtotal=invoice.subtotal,
            discount_amount=invoice.discount_amount,
            discount_percent=invoice.discount_percent,
            tax_amount=invoice.tax_amount,
            tax_percent=invoice.tax_percent,
            total_amount=invoice.total_amount,
            paid_amount=invoice.paid_amount,
            notes=invoice.notes,
            items=lines,
            payments=payments,
        )

    async def generate_invoice_pdf(
        self,
        clinic_id: UUID,
        invoice_id: UUID,
        kind: str = "invoice",
        payment_id: UUID | None = None,
    ) -> tuple[bytes, str]:
        """Render the invoice (or payment receipt) PDF. Returns (bytes, Content-Disposition value).

        N2: the file is "<Patient Name> (INV-... / RCP-...).pdf".

        It was a fake five-line "%PDF" text until 31 Oct 2026 (L-41)."""

        doc = await self.build_invoice_document(clinic_id, invoice_id, kind, payment_id)
        pdf = await render_invoice_pdf(doc)
        return pdf, document_disposition(doc.patient_name, document_number(doc))

    @staticmethod
    def _build_invoice_message(patient_name: str, pdf_url: str, patient_id: str = "") -> str:
        """Format the WhatsApp message that accompanies an invoice download."""

        id_line = f"Patient ID: {patient_id}\n\n" if patient_id else ""
        return (
            f"Hello {patient_name},\n\n"
            f"{id_line}"
            "Thank you for visiting.\n\n"
            "You can download your invoice here:\n\n"
            f"{pdf_url}"
        )

    async def generate_invoice_pdf_response(
        self, clinic_id: UUID, invoice_id: UUID
    ) -> dict[str, object]:
        """Generate an invoice PDF and return the download link plus WhatsApp deep link."""

        invoice = await self.get_invoice(clinic_id, invoice_id)
        patient = await self.patient_repository.get_by_patient_id(
            invoice.patient_id, clinic_id=clinic_id
        )
        if patient is None:
            raise BillingNotFoundError(
                "This patient was not found. It may have been removed."
            )

        # The route is /api/v1/invoices/..., not /api/v1/billing/... (L-41).
        # The download needs a signed-in clinic user, so a patient cannot open
        # this link yet (L-42); sharing with patients is C-20.
        # The PDF is rendered on download, not here, so this call stays fast.
        pdf_url = f"/api/v1/invoices/{invoice_id}/pdf/download"

        patient_name = getattr(patient, "full_name", "Patient")
        clinic = await self.invoice_repository.session.get(Clinic, clinic_id)
        patient_id = format_patient_id(
            clinic.code if clinic else None, getattr(patient, "display_number", None)
        )
        whatsapp_link = build_whatsapp_link(
            patient.phone or "", self._build_invoice_message(patient_name, pdf_url, patient_id)
        )

        return {
            "invoice_id": str(invoice.id),
            "status": "generated",
            "download_url": pdf_url,
            "whatsapp_link": whatsapp_link,
        }

    async def get_outstanding_balance(
        self, clinic_id: UUID, patient_id: UUID | None = None
    ) -> Decimal:
        """Calculate total outstanding unpaid balance for a patient or clinic."""

        return await self.invoice_repository.sum_outstanding(
            clinic_id=clinic_id, patient_id=patient_id
        )
