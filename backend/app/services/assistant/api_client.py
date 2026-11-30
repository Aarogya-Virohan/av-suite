from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx

MAX_AV_SUITE_RESPONSE_BYTES = 256 * 1024


class FixedRouteApiClient:
    """GET-only client for an explicit set of AV Suite API routes."""

    ROUTES = {
        "appointments.list": "/api/v1/appointments",
        "patients.search": "/api/v1/patients",
        "patients.detail": "/api/v1/patients/{patient_id}",
        "analytics.my_performance": "/api/v1/analytics/my-performance",
    }
    QUERY_KEYS = {
        "appointments.list": {
            "offset", "limit", "date", "start_date", "end_date", "therapist",
            "patient", "status", "order",
        },
        "patients.search": {"search", "status", "page", "page_size"},
        "patients.detail": set(),
        "analytics.my_performance": {"period", "start_date", "end_date"},
    }

    def __init__(
        self,
        base_url: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 8.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(3.0, timeout_seconds))

    async def get(
        self,
        route: str,
        *,
        user_token: str,
        params: dict[str, Any] | None = None,
        path_params: dict[str, str] | None = None,
    ) -> Any:
        if route not in self.ROUTES:
            raise ValueError("Unapproved AV Suite API route")
        if not set(params or {}).issubset(self.QUERY_KEYS[route]):
            raise ValueError("Unapproved AV Suite query parameter")
        template = self.ROUTES[route]
        expected_params = {"patient_id"} if "{patient_id}" in template else set()
        supplied_params = set(path_params or {})
        if supplied_params != expected_params:
            raise ValueError("Invalid AV Suite path parameters")
        normalized_path_params = dict(path_params or {})
        if expected_params:
            try:
                normalized_path_params["patient_id"] = str(UUID(normalized_path_params["patient_id"]))
            except (ValueError, TypeError) as exc:
                raise ValueError("Invalid AV Suite patient identifier") from exc
        path = template.format(**normalized_path_params)
        headers = {"Authorization": f"Bearer {user_token}"}
        try:
            if self._client is None:
                async with httpx.AsyncClient(follow_redirects=False) as client:
                    body = await self._read_bounded(
                        client, f"{self._base_url}{path}", params, headers
                    )
            else:
                body = await self._read_bounded(
                    self._client, f"{self._base_url}{path}", params, headers
                )
            return json.loads(body)
        except (httpx.TimeoutException, httpx.RequestError, httpx.HTTPStatusError, ValueError):
            # Do not log or return response bodies, URL query values, or tokens.
            raise

    async def _read_bounded(
        self,
        client: httpx.AsyncClient,
        url: str,
        params: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> bytes:
        body = bytearray()
        async with client.stream(
            "GET", url, params=params, headers=headers, timeout=self._timeout,
            follow_redirects=False,
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_AV_SUITE_RESPONSE_BYTES:
                    raise ValueError("AV Suite response exceeded the configured size limit")
                body.extend(chunk)
        return bytes(body)
