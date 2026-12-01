"""Login protection for the CRM sign-in (pipeline report E2, P0).

Two shared counters, kept in the database so they stay correct with several
uvicorn workers or replicas (same table and pattern as the platform login):

- per account (lower-cased email): 8 attempts per 5 minutes
- per client IP: 80 attempts per 5 minutes (real client IP, see app/core/client_ip.py)

Every attempt counts, successful or not, because each one costs a bcrypt
check. Failed password checks also leave an audit row in the clinic's audit
log (email only, never the password).
"""

from __future__ import annotations

import logging
import math
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException, Request, status

from app.core.client_ip import trusted_client_ip
from app.core.database import AsyncSessionLocal
from app.services.audit import log_event_safely
from app.services.platform_rate_limit import consume_limits

logger = logging.getLogger(__name__)

LOGIN_WINDOW = timedelta(minutes=5)
LOGIN_ACCOUNT_LIMIT = 8
LOGIN_IP_LIMIT = 80
# Change-password asks for the current password, so a stolen token could be used
# to guess it. Every call counts (like sign-in): 6 per account and 60 per IP in 10 minutes.
PASSWORD_CHANGE_WINDOW = timedelta(minutes=10)
PASSWORD_CHANGE_ACCOUNT_LIMIT = 6
PASSWORD_CHANGE_IP_LIMIT = 60


def client_ip(request: Request) -> str:
    """Caller IP for the limiter: see app/core/client_ip.py (a client-sent
    X-Forwarded-For is never believed, unlike uvicorn's --proxy-headers)."""
    return trusted_client_ip(request)


def _too_many(retry_after: float) -> HTTPException:
    seconds = max(1, math.ceil(retry_after))
    minutes = max(1, math.ceil(seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail={
            "code": "RATE_LIMITED",
            "message": f"Too many sign-in attempts. Please wait {minutes} {unit} and try again.",
        },
        headers={"Retry-After": str(seconds)},
    )


async def enforce_login_limit(email: str, ip: str) -> None:
    """Count this attempt; raise 429 with a clear message when over the limit."""
    result = await consume_limits(
        [
            ("crm-login-account", email.strip().lower(), LOGIN_ACCOUNT_LIMIT, LOGIN_WINDOW),
            ("crm-login-ip", ip, LOGIN_IP_LIMIT, LOGIN_WINDOW),
        ]
    )
    if not result.allowed:
        raise _too_many(result.retry_after)


async def enforce_password_change_limit(user_id: UUID, ip: str) -> None:
    """Count this change-password attempt; raise 429 when over the limit."""
    result = await consume_limits(
        [
            ("crm-chpw-account", str(user_id), PASSWORD_CHANGE_ACCOUNT_LIMIT, PASSWORD_CHANGE_WINDOW),
            ("crm-chpw-ip", ip, PASSWORD_CHANGE_IP_LIMIT, PASSWORD_CHANGE_WINDOW),
        ]
    )
    if not result.allowed:
        raise _too_many(result.retry_after)


async def record_failed_password_change(user_id: UUID, clinic_id: UUID) -> None:
    """Audit a wrong current password on change-password, in its own session
    (the request session is rolled back when the answer is an error)."""
    try:
        async with AsyncSessionLocal() as session:
            await log_event_safely(
                session, clinic_id, user_id, "password_change_failed", "user", user_id,
                {"reason": "bad_current_password"},
            )
    except Exception as exc:  # never let auditing change the answer
        logger.warning("Could not audit failed password change: %s", exc)


async def record_failed_login(user_id: UUID, email: str, clinic_ids: list[UUID]) -> None:
    """Audit a wrong password for an existing account, in its own session.

    The request session is rolled back when login answers 401, so a row added
    there would be lost. Unknown emails belong to no clinic and get no row (the
    limiter above already bounds them). Details hold the email only.
    """
    try:
        async with AsyncSessionLocal() as session:
            for clinic_id in clinic_ids[:5]:
                await log_event_safely(
                    session, clinic_id, user_id, "login_failed", "user", user_id,
                    {"email": email.strip().lower(), "reason": "bad_password"},
                )
    except Exception as exc:  # never let auditing change the login answer
        logger.warning("Could not audit failed login: %s", exc)
