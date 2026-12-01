"""Real client IP for the CRM sign-in limiter (D-045).

Why not request.client.host alone: the Dockerfile runs uvicorn with
--proxy-headers --forwarded-allow-ips=*, so uvicorn believes the LEFTMOST
X-Forwarded-For entry from anybody. A client that sends its own
"X-Forwarded-For: 1.2.3.4" would then pick the IP the limiter counts.

Order used here (settings in app/core/config.py):
1. CLIENT_IP_HEADER (or SCREENER_CLIENT_IP_HEADER): a header the edge proxy
   always overwrites, such as X-Real-IP on Railway.
2. X-Forwarded-For read from the right. The proxy appends the address it saw,
   so with TRUSTED_PROXY_HOPS = 1 the last entry is trustworthy and whatever a
   client put in front of it is ignored. Only used when TRUST_FORWARDED_FOR is
   true, or unset while running on Railway.
3. The socket peer.

Every value must parse as an IP address; anything else is skipped.
"""

from __future__ import annotations

import ipaddress
import os

from fastapi import Request

from app.core.config import settings

UNKNOWN = "unknown"


def _valid(value: str | None) -> str | None:
    candidate = (value or "").strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def forwarded_for_trusted() -> bool:
    if settings.TRUST_FORWARDED_FOR is not None:
        return bool(settings.TRUST_FORWARDED_FOR)
    return bool(os.environ.get("RAILWAY_ENVIRONMENT_NAME") or os.environ.get("RAILWAY_ENVIRONMENT"))


def trusted_client_ip(request: Request) -> str:
    header = settings.CLIENT_IP_HEADER or settings.SCREENER_CLIENT_IP_HEADER
    if header:
        found = _valid(request.headers.get(header, "").split(",")[0])
        if found:
            return found

    if forwarded_for_trusted():
        entries = [e.strip() for e in request.headers.get("x-forwarded-for", "").split(",") if e.strip()]
        hops = max(1, int(settings.TRUSTED_PROXY_HOPS or 1))
        if entries:
            found = _valid(entries[-hops] if len(entries) >= hops else entries[0])
            if found:
                return found

    if request.client and request.client.host:
        return request.client.host
    return UNKNOWN
