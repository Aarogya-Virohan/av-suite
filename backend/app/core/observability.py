"""Error reporting to Sentry with no patient data (lane B0-SAFETY).

Rules:
- Nothing is sent unless SENTRY_DSN is set.
- Request bodies, query strings, headers, cookies, local variables and extra
  data never leave the server. Only the error type, code location
  and a user id (if any) are sent.
- Error messages and log text are replaced by "[removed]" because they can quote
  patient values; the error type and code location are kept.
- Tracing and profiling stay off.
"""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Breadcrumb categories that carry network traffic.
_HTTP_BREADCRUMB_CATEGORIES = {"httplib", "http", "httpx", "requests", "starlette", "fastapi"}

# Free text (error messages, log lines) can quote patient values, for example a
# database error that repeats a phone number. A name cannot be found by a
# pattern, so free text is removed. The error type, file, line and function stay.
REMOVED = "[removed]"


def _scrub_frames(stacktrace: dict | None) -> None:
    if not isinstance(stacktrace, dict):
        return
    for frame in stacktrace.get("frames") or []:
        if isinstance(frame, dict):
            frame.pop("vars", None)


def scrub_event(event: dict, hint: dict | None = None) -> dict | None:
    """Sentry before_send hook: remove everything that could hold patient data."""
    request = event.get("request")
    if isinstance(request, dict):
        for key in ("data", "headers", "cookies", "query_string", "env"):
            request.pop(key, None)
        url = request.get("url")
        if isinstance(url, str):
            request["url"] = url.split("?", 1)[0].split("#", 1)[0]

    user = event.get("user")
    if isinstance(user, dict):
        event["user"] = {"id": user["id"]} if "id" in user else {}

    event.pop("extra", None)

    crumbs = event.get("breadcrumbs")
    values = crumbs.get("values") if isinstance(crumbs, dict) else crumbs
    if isinstance(values, list):
        kept = []
        for crumb in values:
            if not isinstance(crumb, dict) or crumb.get("category") in _HTTP_BREADCRUMB_CATEGORIES:
                continue
            crumb.pop("data", None)
            crumb.pop("message", None)
            kept.append(crumb)
        if isinstance(crumbs, dict):
            crumbs["values"] = kept
        else:
            event["breadcrumbs"] = kept

    exception = event.get("exception")
    if isinstance(exception, dict):
        for value in exception.get("values") or []:
            if isinstance(value, dict):
                _scrub_frames(value.get("stacktrace"))
                if "value" in value:
                    value["value"] = REMOVED

    threads = event.get("threads")
    if isinstance(threads, dict):
        for thread in threads.get("values") or []:
            if isinstance(thread, dict):
                _scrub_frames(thread.get("stacktrace"))

    if "message" in event:
        event["message"] = REMOVED
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        event["logentry"] = {"message": REMOVED}

    return event


def init_sentry(settings: Any) -> bool:
    """Start Sentry if SENTRY_DSN is set. Returns True when it was started."""
    dsn = (getattr(settings, "SENTRY_DSN", "") or "").strip()
    if not dsn:
        return False

    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    environment = (getattr(settings, "SENTRY_ENVIRONMENT", "") or "").strip() or settings.ENVIRONMENT
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=os.getenv("RAILWAY_GIT_COMMIT_SHA") or None,
        send_default_pii=False,
        traces_sample_rate=0,
        include_local_variables=False,
        max_request_body_size="never",
        before_send=scrub_event,
        # Log lines may contain patient names; send ERROR logs as events, not as breadcrumbs.
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
    )
    logger.info("Sentry error reporting enabled")
    return True
