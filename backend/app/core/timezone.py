from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

CLINIC_TZ = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def clinic_today() -> date:
    """Today's date on the clinic's wall clock (IST). The server runs in UTC,
    where it is still yesterday until 05:30 in India."""

    return utc_now().astimezone(CLINIC_TZ).date()
