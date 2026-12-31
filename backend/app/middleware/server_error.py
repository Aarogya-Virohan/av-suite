"""Turn an unexpected error into an answer the browser may read (BT-D7).

Starlette answers an unhandled exception outside every other middleware, so that
answer has no CORS headers. The browser then hides it and the screens say "check
your internet connection". This middleware sits directly inside CORSMiddleware.

The error is still logged with its traceback. The ERROR log line is also what
sends it to Sentry (core/observability.py: event_level=ERROR, text removed).
"""

from __future__ import annotations

import json
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

_BODY = json.dumps(
    {"detail": {"code": "SERVER_ERROR", "message": "Something went wrong on our side. Please try again."}}
).encode()


class ServerErrorMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def noting(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, noting)
        except Exception as exc:
            if started:
                raise  # the answer is already on its way: only the server can cut it off
            logger.error("Unhandled error in %s", scope.get("method"), exc_info=exc)
            await send(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(_BODY)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": _BODY})
