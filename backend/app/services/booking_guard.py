"""Rate limits for the public patient form, in the shared database table the
sign-in limiter uses (services/login_guard.py), so two workers count together.

Two counters, checked at different moments on purpose:
- per client IP, on every attempt, before the body is read;
- per clinic, only for a form that passed every check, so junk requests cannot
  use up a clinic's allowance and shut real patients out.

The IP limit is generous because patients scanning the QR at reception share the
clinic's Wi-Fi. Windows stay within the limiter's 15 minute pruning age.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException, status

from app.services.platform_rate_limit import consume_limits

FORM_WINDOW = timedelta(minutes=15)
FORM_IP_LIMIT = 20
FORM_CLINIC_LIMIT = 60
TOO_MANY = "We have received many forms just now. Please wait a few minutes and try again."


async def _consume(scope: str, value: str, limit: int) -> None:
    result = await consume_limits([(scope, value, limit, FORM_WINDOW)])
    if not result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "RATE_LIMITED", "message": TOO_MANY},
            headers={"Retry-After": str(max(1, int(result.retry_after)))},
        )


async def enforce_form_ip_limit(ip: str) -> None:
    await _consume("patient-form-ip", ip, FORM_IP_LIMIT)


async def enforce_form_clinic_limit(clinic_id: UUID) -> None:
    await _consume("patient-form-clinic", str(clinic_id), FORM_CLINIC_LIMIT)
