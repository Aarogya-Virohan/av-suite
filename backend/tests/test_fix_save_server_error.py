"""BT-D7: an unexpected error is an answer the browser may read, and it is still reported."""

import logging

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.middleware.server_error import ServerErrorMiddleware

ORIGIN = settings.cors_origins_list[0]


@pytest.fixture
def broken():
    # Built here, so that the words are not in the source line of the traceback.
    words = "patient " + "As" + "ha" + " 98123" + "45678"

    async def boom():
        raise RuntimeError(words)

    app.dependency_overrides[get_db] = boom
    yield app
    app.dependency_overrides.pop(get_db, None)


async def call(target, path=f"{settings.API_V1_PREFIX}/marketplace/public/products", **kw):
    async with AsyncClient(transport=ASGITransport(app=target, **kw), base_url="http://test") as c:
        return await c.get(path, headers={"Origin": ORIGIN})


async def test_500_has_cors_headers_and_plain_words(broken, caplog):
    with caplog.at_level(logging.ERROR):
        r = await call(broken)
    assert r.status_code == 500
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert r.json() == {"detail": {"code": "SERVER_ERROR", "message": "Something went wrong on our side. Please try again."}}
    assert "Asha" not in r.text
    assert any(rec.exc_info and rec.exc_info[0] is RuntimeError for rec in caplog.records)


async def test_sentry_gets_it_once_and_without_patient_data(broken):
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    from app.core.observability import scrub_event

    seen = []

    def keep(event, hint):
        seen.append(scrub_event(event, hint))

    client = sentry_sdk.Client(
        dsn="https://key@localhost/1", before_send=keep, send_default_pii=False, include_local_variables=False,
        max_request_body_size="never", integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
    )
    with sentry_sdk.isolation_scope() as scope:
        scope.set_client(client)
        assert (await call(broken)).status_code == 500
    assert len(seen) == 1
    assert seen[0]["exception"]["values"][-1]["type"] == "RuntimeError"
    assert "Asha" not in str(seen) and "9812345678" not in str(seen)


async def test_an_answer_that_already_started_is_not_replaced():
    inner = FastAPI()

    @inner.get("/half")
    async def half():
        from fastapi.responses import StreamingResponse

        async def parts():
            yield b"one"
            raise RuntimeError("broken in the middle")

        return StreamingResponse(parts())

    inner.add_middleware(ServerErrorMiddleware)
    with pytest.raises(BaseException):
        await call(inner, "/half")
