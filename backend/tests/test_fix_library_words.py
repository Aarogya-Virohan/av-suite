"""LIVE-D12: messages of the library and prescriptions carry no technical words."""

from __future__ import annotations

import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.product import WorkspaceProduct
from app.enums.product import EntitlementStatus
from tests.test_prescription_pdf import _setup

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX


async def _with_library(db: AsyncSession):
    clinic, user, patient, exercise, headers = await _setup(db)
    db.add(WorkspaceProduct(clinic_id=clinic.id, product_id="exercise-library", status=EntitlementStatus.ENABLED))
    await db.commit()
    return clinic, patient, exercise, headers


async def test_not_found_in_plain_words(client: AsyncClient, db_session: AsyncSession) -> None:
    _clinic, patient, exercise, headers = await _with_library(db_session)
    gone = uuid.uuid4()
    item = {"exercise_id": str(exercise.id)}
    rx = {"patient_id": str(gone), "items": [item]}
    answers = [
        await client.get(f"{API}/exercises/{gone}", headers=headers),
        await client.put(f"{API}/exercises/{gone}", headers=headers, json={"title": "x"}),
        await client.delete(f"{API}/exercises/{gone}", headers=headers),
        await client.post(f"{API}/prescriptions", headers=headers, json=rx),
        await client.get(f"{API}/prescriptions/{gone}", headers=headers),
        await client.patch(f"{API}/prescriptions/{gone}", headers=headers, json={"status": "active"}),
        await client.delete(f"{API}/prescriptions/{gone}", headers=headers),
        await client.post(f"{API}/prescriptions/{gone}/pdf", headers=headers),
        await client.get(f"{API}/prescriptions/{gone}/pdf/download", headers=headers),
    ]
    for res in answers:
        assert res.status_code == 404
        assert re.fullmatch(r"This (exercise|patient|prescription|PDF) could not be found\.", res.json()["detail"])
