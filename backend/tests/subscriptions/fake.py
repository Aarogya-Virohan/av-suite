"""An in-memory Razorpay behind httpx.MockTransport. No network."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

import httpx

KEY_ID = "rzp_test_fakekey"
KEY_SECRET = "fake-key-secret"
WEBHOOK_SECRET = "fake-webhook-secret"
DAY = 86400


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:14]}"


class FakeRazorpay:
    def __init__(self):
        self.subs: dict[str, dict] = {}
        self.invoices: dict[str, dict] = {}
        self.payments: dict[str, dict] = {}
        self.plans: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail: list[tuple[str, str]] = []  # (method, path part): answer 500 once

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def pay(self, sub_id, *, amount, currency="INR", payment_status="captured",
            start=None, days=30, status="active"):
        """One debit: a paid invoice and its payment."""
        start = int(start or time.time())
        end = start + days * DAY
        payment_id, invoice_id = _id("pay"), _id("inv")
        self.payments[payment_id] = {
            "id": payment_id, "amount": amount, "currency": currency,
            "status": payment_status, "invoice_id": invoice_id, "created_at": start,
        }
        self.invoices[invoice_id] = {
            "id": invoice_id, "subscription_id": sub_id, "payment_id": payment_id,
            "status": "paid", "billing_start": start, "billing_end": end,
            "paid_at": start, "created_at": start,
        }
        sub = self.subs[sub_id]
        sub.update(status=status, current_start=start, current_end=end,
                   paid_count=sub["paid_count"] + 1)
        return payment_id

    def of(self, method: str, part: str) -> int:
        return sum(1 for m, p in self.calls if m == method and part in p)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path.removeprefix("/v1/")
        self.calls.append((method, path))
        for item in list(self.fail):
            if item[0] == method and item[1] in path:
                self.fail.remove(item)
                return httpx.Response(500, json={})
        body = json.loads(request.content) if request.content else {}
        parts = path.split("/")
        params = request.url.params

        if method == "POST" and path == "plans":
            plan = {"id": _id("plan"), **body}
            self.plans[plan["id"]] = plan
            return httpx.Response(200, json=plan)
        if method == "POST" and path == "subscriptions":
            sub = {"id": _id("sub"), "status": "created", "paid_count": 0,
                   "current_start": None, "current_end": None, "remaining_count": 100,
                   "created_at": int(time.time()), **body}
            self.subs[sub["id"]] = sub
            return httpx.Response(200, json=sub)
        if method == "POST" and parts[-1] == "cancel":
            sub = self.subs[parts[1]]
            if sub["status"] in ("cancelled", "completed", "expired"):
                return httpx.Response(400, json={})
            if body["cancel_at_cycle_end"]:
                if sub["status"] != "active":
                    return httpx.Response(400, json={})
                sub["cancel_scheduled"] = True
            else:
                sub["status"] = "cancelled"
            return httpx.Response(200, json=sub)
        if path == "invoices":
            items = [i for i in self.invoices.values()
                     if i["subscription_id"] == params["subscription_id"]]
            return httpx.Response(200, json={"items": items})
        if path == "subscriptions":
            return httpx.Response(200, json={"items": list(self.subs.values())})
        if path == "payments":
            return httpx.Response(200, json={"items": list(self.payments.values())})
        store = {"subscriptions": self.subs, "invoices": self.invoices,
                 "payments": self.payments}[parts[0]]
        if parts[1] not in store:
            return httpx.Response(400, json={})
        return httpx.Response(200, json=store[parts[1]])


def checkout_signature(payment_id: str, sub_id: str) -> str:
    return hmac.new(KEY_SECRET.encode(), f"{payment_id}|{sub_id}".encode(), hashlib.sha256).hexdigest()


def webhook_signature(body: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
