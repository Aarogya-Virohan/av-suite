"""Newsletter sign-up and unsubscribe. The email is never written to a log."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import BaseAppException
from app.models.marketplace_store import NewsletterSignup

SOURCE = "website"


class _Unlogged(str):
    """An ordinary string for the database, hidden where SQL parameters are printed
    (DEBUG=true makes SQLAlchemy log every statement with its values)."""

    def __repr__(self) -> str:
        return "'[removed]'"


async def sign_up(db: AsyncSession, email: str) -> None:
    """One atomic upsert, so two sign-ups at the same moment cannot clash.

    An active sign-up is left alone. After an unsubscribe the row becomes active
    again with a new consent time; the token stays, so links in older mails work.
    """
    now = datetime.now(timezone.utc)
    statement = insert(NewsletterSignup).values(
        email=_Unlogged(email.lower()),
        consent_at=now,
        source=SOURCE,
        unsubscribe_token=secrets.token_urlsafe(32),
    )
    statement = statement.on_conflict_do_update(
        index_elements=[NewsletterSignup.email],
        set_={"unsubscribed_at": None, "consent_at": now, "updated_at": now},
        where=NewsletterSignup.unsubscribed_at.is_not(None),
    )
    try:
        await db.execute(statement)
    except DBAPIError:
        # The text of a database error repeats the values, so it must not travel on.
        raise BaseAppException(
            "We could not save this right now. Please try again in a few minutes.",
            "SERVICE_UNAVAILABLE",
            503,
        ) from None


async def unsubscribe(db: AsyncSession, token: str) -> None:
    """An unknown token is not an error, and the caller is not told."""
    if "\x00" in token:  # Postgres refuses NUL in text
        return
    await db.execute(
        update(NewsletterSignup)
        .where(NewsletterSignup.unsubscribe_token == token, NewsletterSignup.unsubscribed_at.is_(None))
        .values(unsubscribed_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )


async def counts(db: AsyncSession) -> dict[str, int]:
    total, active = (
        await db.execute(
            select(
                func.count(NewsletterSignup.id),
                func.count(NewsletterSignup.id).filter(NewsletterSignup.unsubscribed_at.is_(None)),
            )
        )
    ).one()
    return {"total": total, "active": active}
