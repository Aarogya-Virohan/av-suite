from app.models.base import Base, TimestampMixin, UUIDMixin, SoftDeleteMixin
from app.models.clinic import Clinic, ClinicPlanTier
from app.models.organization import Organization, OrganizationMembership
from app.models.user import User
from app.models.membership import Membership
from app.models.user_permission import UserPermission
from app.models.product import (
    PlatformBundle,
    PlatformBundleProduct,
    Product,
    WorkspaceProduct,
)
from app.models.patient import Patient, PatientStatus
from app.models.exercise import Exercise
from app.models.exercise_photo import ExercisePhoto
from app.models.exercise_image import ExerciseImage
from app.models.exercise_translation import ExerciseTranslation
from app.models.exercise_category import ExerciseCategory, exercise_category_links
from app.models.prescription import Prescription, PrescriptionItem
from app.models.av_condition import AvCondition
from app.models.exercise_template import ExerciseTemplate, ExerciseTemplateItem
from app.models.posture_session import PostureSession, PostureMeasurement

# --- CRM models ---
from app.models.lead import Lead
from app.models.appointment import Appointment
from app.models.booking import AppointmentRequest, RequestDocument
from app.models.treatment import TreatmentSession, SoapAssessment
from app.models.billing import Package, PatientPackage, Invoice, InvoiceItem, Payment
from app.models.document import PatientDocument
from app.models.audit import AuditLog
from app.models.psychosocial import (
    PsychosocialAssignment,
    PsychosocialClinicSetting,
    PsychosocialConsent,
    PsychosocialConsentRequest,
    PsychosocialLinkRequest,
    PsychosocialReferralAction,
    PsychosocialReferralContact,
    PsychosocialSchedule,
    PsychosocialSession,
    PsychosocialSessionReview,
    PsychosocialSharedReport,
)
from app.models.clinic_fee_item import ClinicFeeItem
from app.models.document_numbering import DocumentCounter, PsychosocialReport
from app.models.user_security import PasswordResetToken, UserRecoveryCode
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionDocumentCounter,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SubscriptionRefund,
    SubscriptionToolPrice,
    WebhookEvent,
)
from app.models.marketplace_store import (
    StoreToolPage,
    StoreCategory,
    StoreBrand,
    StoreProduct,
    ContentPost,
    StoreSiteItem,
    NewsletterSignup,
    StoreOrder,
    StoreOrderItem,
    LoginInvite,
)

__all__ = [
    "DocumentCounter",
    "PsychosocialReport",
    "Base",
    "TimestampMixin",
    "UUIDMixin",
    "SoftDeleteMixin",
    "Clinic",
    "ClinicPlanTier",
    "Organization",
    "OrganizationMembership",
    "User",
    "UserRecoveryCode",
    "PasswordResetToken",
    "Membership",
    "UserPermission",
    "Product",
    "PlatformBundle",
    "PlatformBundleProduct",
    "WorkspaceProduct",
    "Patient",
    "PatientStatus",
    "Exercise",
    "ExercisePhoto",
    "ExerciseImage",
    "ExerciseTranslation",
    "ExerciseCategory",
    "exercise_category_links",
    "Prescription",
    "PrescriptionItem",
    "AvCondition",
    "ExerciseTemplate",
    "ExerciseTemplateItem",
    "PostureSession",
    "PostureMeasurement",
    "Lead",
    "Appointment",
    "AppointmentRequest",
    "RequestDocument",
    "TreatmentSession",
    "SoapAssessment",
    "Package",
    "PatientPackage",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "PatientDocument",
    "AuditLog",
    "PsychosocialAssignment",
    "PsychosocialSession",
    "PsychosocialConsent",
    "PsychosocialReferralAction",
    "PsychosocialSchedule",
    "PsychosocialClinicSetting",
    "PsychosocialReferralContact",
    "PsychosocialSessionReview",
    "PsychosocialConsentRequest",
    "PsychosocialLinkRequest",
    "PsychosocialSharedReport",
    "ClinicFeeItem",
    "SubscriptionPlan",
    "CheckoutSession",
    "Subscription",
    "SubscriptionPayment",
    "WebhookEvent",
    "SubscriptionInvoice",
    "SubscriptionRefund",
    "SubscriptionToolPrice",
    "SubscriptionDocumentCounter",
    "StoreToolPage",
    "StoreCategory",
    "StoreBrand",
    "StoreProduct",
    "ContentPost",
    "StoreSiteItem",
    "NewsletterSignup",
    "StoreOrder",
    "StoreOrderItem",
    "LoginInvite",
    "PlatformOperator",
    "PlatformAuditLog",
    "PlatformAuthRateLimit",
    "UsageEvent",
<<<<<<< HEAD
    "AetherRuntimeControl",
    "AetherTokenReservation",
    "AetherProviderLease",
=======
    "SaveOnceKey",
>>>>>>> origin/dev
]

from app.models.platform import PlatformOperator, PlatformAuditLog, PlatformAuthRateLimit
from app.models.usage_event import UsageEvent
<<<<<<< HEAD
from app.models.aether import AetherRuntimeControl, AetherTokenReservation, AetherProviderLease
=======

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column


class SaveOnceKey(Base):
    """One finished save, so that a repeated one is not stored twice
    (app/middleware/save_once.py). Rows live for a day."""

    __tablename__ = "save_once_keys"

    # SHA-256 of person (or public page), method, path and the browser's key.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    clinic_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("clinics.id", ondelete="CASCADE"), nullable=True, index=True
    )
    attempt: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    body_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
>>>>>>> origin/dev
