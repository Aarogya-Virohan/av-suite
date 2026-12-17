import uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from sqlalchemy import String, Enum, ForeignKey, Boolean, Integer, CheckConstraint, DateTime, Text, text
from app.enums.user import UserRole
from app.models.base import Base, TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "name_prefix IN ('Dr.', 'Mr.', 'Ms.', 'Mrs.')", name="ck_users_name_prefix"
        ),
        CheckConstraint(
            "mfa_enabled = false OR mfa_secret IS NOT NULL",
            name="ck_users_mfa_enabled_needs_secret",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("clinics.id", ondelete="CASCADE"), nullable=True
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
            name="user_role",
            length=50,
        ),
        nullable=False,
    )
    # Optional title shown before the name on screens. Not used by report letterheads.
    name_prefix: Mapped[str | None] = mapped_column(String(10), nullable=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # D-045: true after a temporary password was set (new clinic owner, reset by
    # staff / AV support). The CRM answers 403 PASSWORD_CHANGE_REQUIRED on every
    # route except change-password until the person picks their own password.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Bumped by a password change or reset. Access tokens carry it ("tv") and a
    # token with an older value is refused, so every other session signs out.
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    # Two-step login (lane AUTH-a: columns only, nothing uses them yet). The
    # secret is Fernet-encrypted text. NEVER return any mfa_* column in an API
    # answer (tests/test_auth_a_migration.py checks the schemas and the routes).
    mfa_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    # Last authenticator step accepted, so a code cannot be used twice.
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    clinic = relationship("Clinic", back_populates="users", foreign_keys=[clinic_id])
    memberships = relationship(
        "Membership",
        back_populates="user",
        foreign_keys="Membership.user_id",
        cascade="all, delete-orphan",
    )
    organization_memberships = relationship(
        "OrganizationMembership",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    patient_profile = relationship("Patient", back_populates="user", uselist=False)
    prescriptions_given = relationship("Prescription", back_populates="physio")
    permission_overrides = relationship(
        "UserPermission",
        foreign_keys="UserPermission.user_id",
        back_populates="user",
        cascade="all, delete-orphan",
    )
