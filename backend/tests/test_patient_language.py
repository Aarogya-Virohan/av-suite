"""LANG-PAT: staff set a patient's preferred language when adding or editing a patient."""

import pytest
from httpx import AsyncClient

from app.core.config import settings
from tests.i18n_fixtures import production, staging, test_registry  # noqa: F401
from tests.test_l2_security import register
from tests.test_patient_form import add_patient, approve, form, send, storage  # noqa: F401

API = f"{settings.API_V1_PREFIX}/patients"


@pytest.fixture
async def headers(client):
    """A clinic of its own, so these patients never fill the shared admin clinic's patient list."""
    _, own, _ = await register(client)
    return own


def body(**extra):
    return {"first_name": "Asha", "last_name": "Verma", "phone": "9876543210", "age": 41, **extra}


async def make(client: AsyncClient, headers: dict, **extra):
    res = await client.post(API, json=body(**extra), headers=headers)
    assert res.status_code in (200, 201), res.text
    return res.json()["data"]


async def read(client: AsyncClient, headers: dict, patient_id: str):
    res = await client.get(f"{API}/{patient_id}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["data"]["preferred_language"]


@pytest.mark.asyncio
async def test_create_with_a_language(client, headers):
    made = await make(client, headers, preferred_language="hi")
    assert made["preferred_language"] == "hi"
    assert await read(client, headers, made["id"]) == "hi"


@pytest.mark.asyncio
async def test_create_normalizes_the_code(client, headers):
    made = await make(client, headers, preferred_language=" HI-in ")
    assert made["preferred_language"] == "hi"


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [{}, {"preferred_language": None}, {"preferred_language": ""}, {"preferred_language": "  "}])
async def test_create_without_a_language_is_empty(client, headers, extra):
    made = await make(client, headers, **extra)
    assert made["preferred_language"] is None
    assert await read(client, headers, made["id"]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["zz", "english", "h1", "123", "hi<script>"])
async def test_create_with_an_unknown_code_is_422(client, headers, code):
    res = await client.post(API, json=body(preferred_language=code), headers=headers)
    assert res.status_code == 422, res.text


@pytest.mark.asyncio
async def test_create_with_a_language_not_offered_here_is_422(client, headers, test_registry, production):  # noqa: F811
    res = await client.post(API, json=body(preferred_language="aa"), headers=headers)
    assert res.status_code == 422, res.text
    ok = await client.post(API, json=body(preferred_language="hi"), headers=headers)
    assert ok.status_code in (200, 201), ok.text


@pytest.mark.asyncio
async def test_a_language_not_live_yet_is_accepted_on_staging(client, headers, test_registry, staging):  # noqa: F811
    made = await make(client, headers, preferred_language="aa")
    assert made["preferred_language"] == "aa"


@pytest.mark.asyncio
async def test_update_to_another_language(client, headers):
    made = await make(client, headers, preferred_language="hi")
    res = await client.patch(f"{API}/{made['id']}", json={"preferred_language": "ta"}, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["preferred_language"] == "ta"
    assert await read(client, headers, made["id"]) == "ta"


@pytest.mark.asyncio
@pytest.mark.parametrize("cleared", [None, ""])
async def test_update_to_null_clears_the_language(client, headers, cleared):
    made = await make(client, headers, preferred_language="hi")
    res = await client.patch(f"{API}/{made['id']}", json={"preferred_language": cleared}, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["preferred_language"] is None
    assert await read(client, headers, made["id"]) is None


@pytest.mark.asyncio
async def test_update_without_the_field_keeps_the_language(client, headers):
    made = await make(client, headers, preferred_language="hi")
    res = await client.patch(f"{API}/{made['id']}", json={"first_name": "Asha Devi"}, headers=headers)
    assert res.status_code == 200, res.text
    assert await read(client, headers, made["id"]) == "hi"


@pytest.mark.asyncio
async def test_update_with_a_bad_code_is_422_and_changes_nothing(client, headers):
    made = await make(client, headers, preferred_language="hi")
    res = await client.patch(f"{API}/{made['id']}", json={"preferred_language": "zz"}, headers=headers)
    assert res.status_code == 422, res.text
    assert await read(client, headers, made["id"]) == "hi"


# --- a later booking link must not undo what staff chose -----------------------


@pytest.mark.asyncio
async def test_a_booking_link_does_not_replace_the_language_staff_set(client, db_session, storage):  # noqa: F811
    clinic_id, headers, _ = await register(client)
    known = await add_patient(client, headers, preferred_language="ta")
    request_id = (await send(client, clinic_id, form(preferred_language="en"))).json()["data"]["id"]
    res = await approve(client, headers, request_id, patient_id=known["id"], book_appointment=False)
    assert res.status_code == 200, res.text
    assert await read(client, headers, known["id"]) == "ta"


@pytest.mark.asyncio
async def test_a_booking_link_fills_an_empty_language(client, db_session, storage):  # noqa: F811
    clinic_id, headers, _ = await register(client)
    known = await add_patient(client, headers)
    request_id = (await send(client, clinic_id, form(preferred_language="hi"))).json()["data"]["id"]
    res = await approve(client, headers, request_id, patient_id=known["id"], book_appointment=False)
    assert res.status_code == 200, res.text
    assert await read(client, headers, known["id"]) == "hi"
