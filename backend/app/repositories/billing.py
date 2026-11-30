from __future__ import annotations

from datetime import date, datetime, time, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.enums.billing import InvoiceStatus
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

        statement = self._apply_clinic_scope(statement, clinic_id).offset(offset).limit(effective_limit)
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


def _like(term: str) -> str:
    """LIKE pattern for a typed search term; % and _ typed by the user stay literal."""

    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class InvoiceRepository(BaseRepository[Invoice]):
    """Repository for clinic-scoped Invoice operations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository bound to session."""

        super().__init__(session, Invoice)

    async def count_invoices(self, *, clinic_id: UUID, patient_id: UUID | None = None,
                             status: InvoiceStatus | None = None, start_date: date | None = None,
                             end_date: date | None = None, search: str | None = None) -> int:
        statement = select(func.count()).select_from(Invoice)
        if search and search.strip():
            statement = statement.join(Patient, Patient.id == Invoice.patient_id)
            statement = statement.where(or_(
                Invoice.invoice_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))
        if patient_id is not None: statement = statement.where(Invoice.patient_id == patient_id)
        if status is not None: statement = statement.where(Invoice.status == status)
        if start_date is not None:
            statement = statement.where(Invoice.issue_date >= datetime.combine(start_date, time.min, tzinfo=timezone.utc))
        if end_date is not None:
            statement = statement.where(Invoice.issue_date <= datetime.combine(end_date, time.max, tzinfo=timezone.utc))
        statement = self._apply_clinic_scope(statement, clinic_id)
        return int(await self.session.scalar(statement) or 0)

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
            statement = statement.with_for_update()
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
        offset: int = 0,
        limit: int = 100,
    ) -> list[Invoice]:
        """List invoices with optional patient, status, search and date range filters."""

        effective_limit = min(limit, 500)
        statement = select(Invoice).options(selectinload(Invoice.items), selectinload(Invoice.patient))

        if search and search.strip():
            statement = statement.join(Patient, Patient.id == Invoice.patient_id).where(or_(
                Invoice.invoice_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))

        if patient_id is not None:
            statement = statement.where(Invoice.patient_id == patient_id)

        if status is not None:
            statement = statement.where(Invoice.status == status)

        if start_date is not None:
            start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
            statement = statement.where(Invoice.issue_date >= start_dt)

        if end_date is not None:
            end_dt = datetime.combine(end_date, time.max, tzinfo=timezone.utc)
            statement = statement.where(Invoice.issue_date <= end_dt)

        # Newest first, id as tie-break: without a total order OFFSET pages can
        # repeat or skip rows (N1 checkpoint 1).
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(Invoice.issue_date.desc(), Invoice.id.desc())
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

    async def count_payments(self, *, clinic_id: UUID, invoice_id: UUID | None = None,
                             patient_id: UUID | None = None, start_date: date | None = None,
                             end_date: date | None = None, search: str | None = None) -> int:
        statement = select(func.count()).select_from(Payment)
        if search and search.strip():
            statement = statement.join(Patient, Patient.id == Payment.patient_id)
            statement = statement.where(or_(
                Payment.receipt_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))
        if invoice_id is not None: statement = statement.where(Payment.invoice_id == invoice_id)
        if patient_id is not None: statement = statement.where(Payment.patient_id == patient_id)
        if start_date is not None:
            statement = statement.where(Payment.payment_date >= datetime.combine(start_date, time.min, tzinfo=timezone.utc))
        if end_date is not None:
            statement = statement.where(Payment.payment_date <= datetime.combine(end_date, time.max, tzinfo=timezone.utc))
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
        offset: int = 0,
        limit: int = 100,
    ) -> list[Payment]:
        """List payments with optional invoice, patient, search and date range filters."""

        effective_limit = min(limit, 500)
        statement = select(Payment).options(selectinload(Payment.patient))

        if search and search.strip():
            statement = statement.join(Patient, Patient.id == Payment.patient_id).where(or_(
                Payment.receipt_number.ilike(_like(search), escape="\\"),
                Patient.full_name.ilike(_like(search), escape="\\"),
            ))

        if invoice_id is not None:
            statement = statement.where(Payment.invoice_id == invoice_id)

        if patient_id is not None:
            statement = statement.where(Payment.patient_id == patient_id)

        if start_date is not None:
            start_dt = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
            statement = statement.where(Payment.payment_date >= start_dt)

        if end_date is not None:
            end_dt = datetime.combine(end_date, time.max, tzinfo=timezone.utc)
            statement = statement.where(Payment.payment_date <= end_dt)

        # Newest first, id as tie-break (see list_invoices).
        statement = (
            self._apply_clinic_scope(statement, clinic_id)
            .order_by(Payment.payment_date.desc(), Payment.id.desc())
            .offset(offset)
            .limit(effective_limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())
