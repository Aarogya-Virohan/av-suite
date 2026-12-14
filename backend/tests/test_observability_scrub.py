"""Sentry events must never carry patient data (lane B0-SAFETY)."""
from __future__ import annotations

import json
from unittest import mock

from app.core import observability

PATIENT_NAME = "Meera Kulkarni"
PHONE = "+919812345678"
EMAIL = "meera.kulkarni@example.com"
SECRETS_IN_EVENT = [
    PATIENT_NAME,
    PHONE,
    EMAIL,
    "Bearer eyJhbGciOi",
    "sessionid=abc123",
    "token=xyz",
    "98123",
]


def _dirty_event() -> dict:
    return {
        "event_id": "1" * 32,
        "level": "error",
        "message": f"Could not save {EMAIL}",
        "logentry": {"message": "Failed for %s", "params": [PATIENT_NAME, PHONE]},
        "request": {
            "url": "https://api.example.test/api/v1/patients?phone=98123",
            "method": "POST",
            "query_string": f"name={PATIENT_NAME}&phone={PHONE}",
            "data": {"name": PATIENT_NAME, "phone": PHONE, "email": EMAIL},
            "headers": {
                "Authorization": "Bearer eyJhbGciOi",
                "Cookie": "sessionid=abc123",
                "X-Forwarded-For": "10.0.0.1",
            },
            "cookies": {"sessionid": "abc123"},
        },
        "user": {
            "id": "user-1",
            "email": EMAIL,
            "username": PATIENT_NAME,
            "ip_address": "10.0.0.1",
            "phone": PHONE,
        },
        "extra": {"patient": PATIENT_NAME},
        "breadcrumbs": {
            "values": [
                {"category": "httplib", "message": "POST /patients", "data": {"body": PHONE}},
                {"category": "query", "message": f"loaded {PATIENT_NAME}", "data": {"token": "xyz"}},
                {"category": "app", "message": "clinic opened", "data": {"phone": PHONE}},
            ]
        },
        "exception": {
            "values": [
                {
                    "type": "ValueError",
                    "value": f"bad patient {PATIENT_NAME} {PHONE} {EMAIL}",
                    "stacktrace": {
                        "frames": [
                            {
                                "filename": "app/services/x.py",
                                "lineno": 10,
                                "function": "save",
                                "vars": {"patient_name": PATIENT_NAME, "phone": PHONE},
                            }
                        ]
                    },
                }
            ]
        },
    }


def test_scrub_removes_every_patient_field():
    cleaned = observability.scrub_event(_dirty_event(), {})
    assert cleaned is not None
    dumped = json.dumps(cleaned)
    for secret in SECRETS_IN_EVENT:
        assert secret not in dumped, secret


def test_scrub_removes_request_data_headers_cookies_query():
    cleaned = observability.scrub_event(_dirty_event(), {})
    request = cleaned.get("request", {})
    for key in ("data", "headers", "cookies", "query_string"):
        assert key not in request
    assert "?" not in request.get("url", "")


def test_scrub_keeps_only_user_id():
    cleaned = observability.scrub_event(_dirty_event(), {})
    assert cleaned["user"] == {"id": "user-1"}


def test_scrub_without_user_or_request_does_not_fail():
    cleaned = observability.scrub_event({"level": "error", "message": "boom"}, {})
    assert cleaned["level"] == "error"


def test_scrub_drops_http_breadcrumbs_and_all_breadcrumb_data():
    cleaned = observability.scrub_event(_dirty_event(), {})
    crumbs = cleaned["breadcrumbs"]["values"]
    assert all(c.get("category") != "httplib" for c in crumbs)
    assert all("data" not in c for c in crumbs)


def test_scrub_removes_local_variables_and_extra():
    cleaned = observability.scrub_event(_dirty_event(), {})
    frames = cleaned["exception"]["values"][0]["stacktrace"]["frames"]
    assert all("vars" not in f for f in frames)
    assert "extra" not in cleaned


def test_scrub_replaces_free_text_messages():
    cleaned = observability.scrub_event(_dirty_event(), {})
    assert cleaned["message"] == observability.REMOVED
    assert cleaned["logentry"] == {"message": observability.REMOVED}
    assert cleaned["exception"]["values"][0]["value"] == observability.REMOVED


def test_scrub_keeps_error_type_and_location_for_debugging():
    cleaned = observability.scrub_event(_dirty_event(), {})
    value = cleaned["exception"]["values"][0]
    assert value["type"] == "ValueError"
    assert value["stacktrace"]["frames"][0]["function"] == "save"


def test_init_sentry_does_nothing_without_dsn():
    fake = mock.Mock(SENTRY_DSN="", SENTRY_ENVIRONMENT="", ENVIRONMENT="production")
    with mock.patch("sentry_sdk.init") as init:
        assert observability.init_sentry(fake) is False
        init.assert_not_called()


def test_init_sentry_uses_safe_options():
    fake = mock.Mock(
        SENTRY_DSN="https://public@o0.ingest.sentry.io/1",
        SENTRY_ENVIRONMENT="",
        ENVIRONMENT="production",
    )
    with mock.patch("sentry_sdk.init") as init:
        assert observability.init_sentry(fake) is True
    kwargs = init.call_args.kwargs
    assert kwargs["send_default_pii"] is False
    assert kwargs["traces_sample_rate"] == 0
    assert kwargs["include_local_variables"] is False
    assert kwargs["max_request_body_size"] == "never"
    assert kwargs["before_send"] is observability.scrub_event
    assert kwargs["environment"] == "production"


def test_sentry_environment_overrides_app_environment():
    fake = mock.Mock(
        SENTRY_DSN="https://public@o0.ingest.sentry.io/1",
        SENTRY_ENVIRONMENT="staging-api",
        ENVIRONMENT="staging",
    )
    with mock.patch("sentry_sdk.init") as init:
        observability.init_sentry(fake)
    assert init.call_args.kwargs["environment"] == "staging-api"
