"""A date of birth is compared with today's date in India, not in UTC."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from app.core import timezone as clinic_time
from app.schemas.age_dob import AgeOrDob
from app.schemas.patient import PatientCreate, PatientUpdate

SCHEMAS = [
    lambda dob: PatientCreate(first_name="Neha", last_name="Gupta", date_of_birth=dob),
    lambda dob: PatientUpdate(date_of_birth=dob),
    lambda dob: AgeOrDob(date_of_birth=dob),
]


def _freeze(monkeypatch, *when):
    moment = datetime(*when, tzinfo=timezone.utc)
    monkeypatch.setattr(clinic_time, "utc_now", lambda: moment)


# 00:00, 02:30 and 05:29 IST on 3 December: still 2 December in UTC.
@pytest.mark.parametrize("utc", [(2026, 12, 2, 18, 30), (2026, 12, 2, 21, 0), (2026, 12, 2, 23, 59)])
@pytest.mark.parametrize("build", SCHEMAS)
def test_today_in_india_is_accepted_before_utc_midnight_catches_up(monkeypatch, utc, build):
    _freeze(monkeypatch, *utc)
    assert clinic_time.clinic_today() == date(2026, 12, 3)
    assert build("2026-12-03").date_of_birth == date(2026, 12, 3)
    with pytest.raises(ValidationError, match="cannot be in the future"):
        build("2026-12-04")


@pytest.mark.parametrize("build", SCHEMAS)
def test_just_before_midnight_in_india_tomorrow_is_still_the_future(monkeypatch, build):
    _freeze(monkeypatch, 2026, 12, 2, 18, 29)
    assert build("2026-12-02").date_of_birth == date(2026, 12, 2)
    with pytest.raises(ValidationError, match="cannot be in the future"):
        build("2026-12-03")


@pytest.mark.parametrize("build", SCHEMAS)
def test_the_oldest_year_follows_the_indian_year(monkeypatch, build):
    # 01:00 IST on 1 January 2027, still 2026 in UTC.
    _freeze(monkeypatch, 2026, 12, 31, 19, 30)
    assert build("1897-06-01")
    with pytest.raises(ValidationError, match="not valid"):
        build("1896-06-01")
