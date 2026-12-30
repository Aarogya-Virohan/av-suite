from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.core.list_sort import SortKey, SortSpec, check_range, india_day_end, india_day_start
from app.enums.billing import InvoiceStatus, PaymentMethod, PaymentStatus
from app.enums.package import PackageStatus
from app.models.billing import Invoice, InvoiceItem, Package, PatientPackage, Payment
from app.models.patient import Patient
from app.repositories.base import BaseRepository


class PackageRepository(BaseRepository[Package]):
    """Repository for clinic-scoped Package catalogue operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Package)

    async def count_packages(self, *, clinic_id: UUID, status: PackageStatus | None = None) -> int:
        statement = select(func.count()).select_from(Package)
        if status is not None: statement = statement.where(Package.status == status)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def list_packages(
        self,
        *,
        clinic_id: UUID | None = None,
        status: PackageStatus | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Package]:
        """List package catalogue items with optional filters."""

        effective_limit = min(limit, 500)
        statement = select(Package)

        if status is not None:
            statement = statement.where(Package.status == status)

        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            # A fixed order: without it an edited package jumps to another place or page.
            .order_by(Package.created_at, Package.id)
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())


class PatientPackageRepository(BaseRepository[PatientPackage]):
    """Repository for clinic-scoped PatientPackage operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, PatientPackage)

    async def count_packages(self, *, clinic_id: UUID, patient_id: UUID | None = None,
                             package_id: UUID | None = None, status: PackageStatus | None = None) -> int:
        statement = select(func.count()).select_from(PatientPackage)
        if patient_id is not None: statement = statement.where(PatientPackage.patient_id == patient_id)
        if package_id is not None: statement = statement.where(PatientPackage.package_id == package_id)
        if status is not None: statement = statement.where(PatientPackage.status == status)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def list_packages(
        self,
        *,
        clinic_id: UUID | None = None,
        patient_id: UUID | None = None,
        package_id: UUID | None = None,
        status: PackageStatus | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[PatientPackage]:
        """List patient packages with optional filters."""

        effective_limit = min(limit, 500)
        statement = select(PatientPackage)

        if patient_id is not None:
            statement = statement.where(PatientPackage.patient_id == patient_id)

        if package_id is not None:
            statement = statement.where(PatientPackage.package_id == package_id)

        if status is not None:
            statement = statement.where(PatientPackage.status == status)

        statement = self._apply_clinic_scope(statement, clinic_id).offset(offset).limit(effective_limit)
        result = await self.session.scalars(statement)
        return list(result.all())


INVOICE_SORT = SortSpec(
    keys={
        "issue_date": SortKey([Invoice.issue_date], "desc"),
        "created": SortKey([Invoice.created_at], "desc"),
        "modified": SortKey([Invoice.updated_at], "desc"),
        "invoice_number": SortKey([Invoice.invoice_number], "desc"),
        "patient": SortKey([func.lower(Patient.full_name)], "asc", needs="patient"),
        "amount": SortKey([Invoice.total_amount], "desc"),
        "paid": SortKey([Invoice.paid_amount], "desc"),
        # The screens show 'issued' as "Unpaid" (LIVE-D24), so the two sort together.
        "status": SortKey(
            [case((Invoice.status == InvoiceStatus.ISSUED, InvoiceStatus.UNPAID.value), else_=cast(Invoice.status, String))],
            "asc",
        ),
    },
    default="issue_date",
    tie_break=Invoice.id,
)

PAYMENT_SORT = SortSpec(
    keys={
        "payment_date": SortKey([Payment.payment_date], "desc"),
        "created": SortKey([Payment.created_at], "desc"),
        "modified": SortKey([Payment.updated_at], "desc"),
        "receipt_number": SortKey([Payment.receipt_number], "desc", nullable=True),
        "patient": SortKey([func.lower(Patient.full_name)], "asc", needs="patient"),
        "amount": SortKey([Payment.amount], "desc"),
        "method": SortKey([cast(Payment.payment_method, String)], "asc"),
        "status": SortKey([cast(Payment.status, String)], "asc"),
    },
    default="payment_date",
    tie_break=Payment.id,
)


def _like(term: str) -> str:
    """LIKE pattern for a typed search term; % and _ typed by the user stay literal."""

    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class InvoiceRepository(BaseRepository[Invoice]):
    """Repository for clinic-scoped Invoice operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Invoice)

    @staticmethod
    def _filtered(statement, *, patient_id, status, start_date, end_date, search, join_patient, also_status=None):
        """The filters shared by the list and its count, so the total always matches the rows."""

        if join_patient or (search and search.strip()):
            statement = statement.join(Patient, Patient.id == Invoice.patient_id)
        if search and search.strip():
            statement = statement.where(or_(
                Invoice.invoice_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))
        if patient_id is not None:
            statement = statement.where(Invoice.patient_id == patient_id)
        if status is not None:
            statement = statement.where(
                or_(Invoice.status == status, Invoice.status == also_status) if also_status else Invoice.status == status
            )
        if start_date is not None:
            statement = statement.where(Invoice.issue_date >= india_day_start(start_date))
        if end_date is not None:
            statement = statement.where(Invoice.issue_date < india_day_end(end_date))
        return statement

    async def count_invoices(self, *, clinic_id: UUID, patient_id: UUID | None = None,
                             status: InvoiceStatus | None = None, start_date: date | None = None,
                             end_date: date | None = None, search: str | None = None,
                             also_status: InvoiceStatus | None = None) -> int:
        check_range(start_date, end_date)
        statement = self._filtered(
            select(func.count()).select_from(Invoice), patient_id=patient_id, status=status,
            start_date=start_date, end_date=end_date, search=search, join_patient=False, also_status=also_status,
        )
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def sum_outstanding(self, *, clinic_id: UUID, patient_id: UUID | None = None) -> Decimal:
        """What is still to be paid on every open invoice (added up by the database, not on one page)."""

        balance = Invoice.total_amount - Invoice.paid_amount
        statement = select(func.coalesce(func.sum(balance), 0)).where(
            Invoice.status.in_((
                InvoiceStatus.ISSUED, InvoiceStatus.UNPAID, InvoiceStatus.PARTIAL, InvoiceStatus.OVERDUE,
            )),
            balance > 0,
            Invoice.deleted_at.is_(None),
        )
        if patient_id is not None:
            statement = statement.where(Invoice.patient_id == patient_id)
        statement = self._apply_clinic_scope(statement, clinic_id)
        return Decimal(await self.session.scalar(statement) or 0).quantize(Decimal("0.01"))

    async def get_by_id_with_items(
        self,
        invoice_id: UUID,
        *,
        clinic_id: UUID | None = None,
        for_update: bool = False,
    ) -> Invoice | None:
        """Retrieve an invoice with loaded items and payments ensuring clinic isolation."""

        statement = (
            select(Invoice)
            .options(selectinload(Invoice.items), selectinload(Invoice.payments), selectinload(Invoice.patient))
            .where(Invoice.id == invoice_id)
        )
        statement = self._apply_clinic_scope(statement, clinic_id)
        if for_update:
            # populate_existing: take the values as they are under the lock, not
            # the copy this session may have read before it.
            statement = statement.with_for_update().execution_options(populate_existing=True)
        result = await self.session.scalars(statement)
        return result.first()

    async def list_invoices(
        self,
        *,
        clinic_id: UUID | None = None,
        patient_id: UUID | None = None,
        status: InvoiceStatus | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search: str | None = None,
        sort: str | None = None,
        order: str | None = None,
        offset: int = 0,
        limit: int = 100,
        also_status: InvoiceStatus | None = None,
    ) -> list[Invoice]:
        """List invoices with optional patient, status, search and date range filters.

        Newest issue date first unless `sort` / `order` say otherwise (allowlist in
        INVOICE_SORT); the id tie-break keeps OFFSET pages from repeating or skipping.
        """

        check_range(start_date, end_date)
        clauses = INVOICE_SORT.order_by(sort, order)
        effective_limit = min(limit, 500)
        statement = self._filtered(
            select(Invoice).options(selectinload(Invoice.items), selectinload(Invoice.patient)),
            patient_id=patient_id, status=status, start_date=start_date, end_date=end_date,
            search=search, join_patient=INVOICE_SORT.needs(sort) == "patient",
            also_status=also_status,
        )
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(*clauses)
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())


class InvoiceItemRepository(BaseRepository[InvoiceItem]):
    """Repository for clinic-scoped InvoiceItem operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, InvoiceItem)


class PaymentRepository(BaseRepository[Payment]):
    """Repository for clinic-scoped Payment operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Payment)

    async def get_by_id_with_patient(
        self, payment_id: UUID, *, clinic_id: UUID
    ) -> Payment | None:
        """Load a payment and its patient in one query for response serialization."""
        statement = select(Payment).options(joinedload(Payment.patient)).where(
            Payment.id == payment_id, Payment.clinic_id == clinic_id
        )
        result = await self.session.scalars(statement)
        return result.one_or_none()

    @staticmethod
    def _filtered(statement, *, invoice_id, patient_id, start_date, end_date, search, method, status, join_patient):
        """The filters shared by the list and its count, so the total always matches the rows."""

        if join_patient or (search and search.strip()):
            statement = statement.join(Patient, Patient.id == Payment.patient_id)
        if search and search.strip():
            statement = statement.where(or_(
                Payment.receipt_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))
        if invoice_id is not None:
            statement = statement.where(Payment.invoice_id == invoice_id)
        if patient_id is not None:
            statement = statement.where(Payment.patient_id == patient_id)
        if method is not None:
            statement = statement.where(Payment.payment_method == method)
        if status is not None:
            statement = statement.where(Payment.status == status)
        if start_date is not None:
            statement = statement.where(Payment.payment_date >= india_day_start(start_date))
        if end_date is not None:
            statement = statement.where(Payment.payment_date < india_day_end(end_date))
        return statement

    async def count_payments(self, *, clinic_id: UUID, invoice_id: UUID | None = None,
                             patient_id: UUID | None = None, start_date: date | None = None,
                             end_date: date | None = None, search: str | None = None,
                             method: PaymentMethod | None = None, status: PaymentStatus | None = None) -> int:
        check_range(start_date, end_date)
        statement = self._filtered(
            select(func.count()).select_from(Payment), invoice_id=invoice_id, patient_id=patient_id,
            start_date=start_date, end_date=end_date, search=search, method=method, status=status,
            join_patient=False,
        )
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

    async def list_payments(
        self,
        *,
        clinic_id: UUID | None = None,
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
        """List payments with optional invoice, patient, method, status, search and date filters.

        Newest payment date first unless `sort` / `order` say otherwise (PAYMENT_SORT).
        """

        check_range(start_date, end_date)
        clauses = PAYMENT_SORT.order_by(sort, order)
        effective_limit = min(limit, 500)
        statement = self._filtered(
            select(Payment).options(selectinload(Payment.patient)),
            invoice_id=invoice_id, patient_id=patient_id, start_date=start_date, end_date=end_date,
            search=search, method=method, status=status, join_patient=PAYMENT_SORT.needs(sort) == "patient",
        )
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(*clauses)
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
