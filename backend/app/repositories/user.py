from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):  # pyright: ignore[reportInvalidTypeArguments] - SQLAlchemy Mapped primary keys satisfy the repository contract at runtime.
    """Repository for clinic-scoped users."""

    def __init__(self, session: AsyncSession) -> None:
        """Create a user repository bound to the active session."""

        super().__init__(session, User)

    async def get_by_email(self, email: str) -> User | None:
        """Return a user by email address."""

        result = await self.session.scalars(select(User).where(User.email == email))
        return result.one_or_none()

    async def is_active_member(self, user_id: UUID, clinic_id: UUID) -> bool:
        """Whether this person works in this clinic now (AUD-06, D-051).

        Membership decides, not users.clinic_id: that is only the clinic the
        account was made in, and one person can work in two."""

        found = await self.session.scalar(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.user_id == user_id,
                Membership.clinic_id == clinic_id,
                User.is_active.is_(True),
            )
        )
        return found is not None
