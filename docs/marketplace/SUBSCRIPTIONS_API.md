# Buying tools: API contract for MKT-PAY-WEB (PAY-c)

How the marketplace shows tool prices, prices a cart and starts a payment.

- All paths are under `/api/v1/subscriptions`.
- Success: `{"data": ..., "meta": {}}`.
- Error: `{"data": null, "meta": {"error": {"code", "message", "details"}}}`.
  `message` can be shown to the user. Decide by `code`, never by `message`.
- A body with a wrong shape (missing name, bad email, unknown billing period)
  answers 422 in the FastAPI format: `{"detail": [{"loc", "msg", "type"}]}`.
- Money is an integer in paise. `gst_rate` is a number in percent.
- **All prices in this file are test values.**

## Tool keys

| Key | Sold as |
|---|---|
| `crm` | CRM |
| `exercise-library` | Exercise Library; always includes the prescription tool, one price |
| `posture-tool` | Posture Analysis |
| `psycho-social-screening` | Psychosocial Screening |

`exercise-prescription` and `clinical-decision-support` cannot be bought. Do not
hard-code this list: show what the price list returns.

## Routes

| Method | Path | Login | Limit (per 15 min) |
|---|---|---|---|
| GET | /public/tool-prices | none | 120 per IP |
| POST | /public/quote | none | 120 per IP |
| GET | /public/plans | none | 120 per IP |
| POST | /public/checkout | none | 10 per IP, 5 per email |
| POST | /public/checkout/{id}/confirm | none | 30 per IP |
| GET | /public/checkout/{id} | none | 120 per IP |
| POST | /public/checkout/{id}/send-login | none | 10 per IP, 3 per checkout |
| POST | /checkout | clinic admin | 20 per clinic |
| POST | /checkout/{id}/confirm | clinic admin | 20 per clinic |
| GET | /mine | clinic admin | none |
| POST | /{subscription_id}/cancel | clinic admin | 20 per clinic |
| GET | /{subscription_id}/payment-link | clinic admin | 20 per clinic |

For a new clinic, the public confirm and status routes also give `login_mail` (see section 4).
`/public/plans` lists hand-loaded plans (for example fixed-price bundles) only;
a plan made for a cart never appears there.

## 1. Price list: GET /public/tool-prices

One entry per tool and billing period on sale. A tool or period without a price
is left out. The list can be empty.

```json
{
  "data": [
    {
      "id": "posture-tool",
      "name": "Posture Analysis",
      "price_paise": 100000,
      "price_version": 1,
      "billing_period": "monthly",
      "billing_interval": 1,
      "gst_rate": 18.0,
      "gst_paise": 18000,
      "total_paise": 118000,
      "currency": "INR"
    }
  ],
  "meta": {}
}
```

## 2. Quote: POST /public/quote

```json
{"tools": ["posture-tool", "exercise-library"], "billing_period": "monthly"}
```

```json
{
  "data": {
    "tools": [
      {"id": "exercise-library", "name": "Exercise Library", "price_paise": 150000, "price_version": 1},
      {"id": "posture-tool", "name": "Posture Analysis", "price_paise": 100000, "price_version": 1}
    ],
    "billing_period": "monthly",
    "billing_interval": 1,
    "price_paise": 250000,
    "discount_paise": 0,
    "gst_rate": 18.0,
    "gst_paise": 45000,
    "total_paise": 295000,
    "currency": "INR"
  },
  "meta": {}
}
```

- The order of `tools` in the request does not matter.
- `discount_paise` is always 0 today. Show the line only when it is above 0.
- A quote creates nothing and is not reserved.
- The quote does not know the clinic. Tools the clinic already has are found at
  checkout.

## 3. Checkout

Send EITHER `plan_id` (a plan from `/public/plans`) OR all three of `tools`,
`billing_period` and `expected_total_paise`. Never both.

`expected_total_paise` is the `total_paise` the buyer saw. It is only compared
with the server's own total and never charged.

### New clinic: POST /public/checkout

```json
{
  "tools": ["posture-tool", "exercise-library"],
  "billing_period": "monthly",
  "expected_total_paise": 295000,
  "clinic_name": "Example Physio",
  "first_name": "Asha",
  "last_name": "Rao",
  "email": "asha@example.com",
  "phone": "9876543210",
  "address": "1 Main Road",
  "city": "New Delhi",
  "state": "Delhi",
  "pincode": "110001",
  "gstin": null
}
```

There is no `password` any more. The buyer gets a temporary one by mail after the
payment and chooses their own at first sign-in. A `password` that is still sent
is ignored.

### Existing clinic: POST /checkout

```json
{
  "tools": ["psycho-social-screening"],
  "billing_period": "monthly",
  "expected_total_paise": 94400,
  "billing_state": "Delhi"
}
```

`billing_state` is needed only when the clinic has no valid state saved.

### Answer of both: 201

```json
{
  "data": {
    "checkout_id": "4a0c2a4e-6f0e-4a39-9d0e-0d8a5f0f7a11",
    "razorpay_subscription_id": "sub_example",
    "razorpay_key_id": "rzp_test_example",
    "plan_name": "Exercise Library, Posture Analysis (monthly)",
    "amount_paise": 295000,
    "currency": "INR",
    "expires_at": "2026-12-24T10:00:00+00:00",
    "already_active": []
  },
  "meta": {}
}
```

`already_active` holds product ids that are in use now but did not block the
checkout: they end within 7 days, or they are free access with an end date (see
"Rules for an existing clinic"). The paid period does not start later because of
them; it can be shown as a note.

Then open Razorpay Checkout with `razorpay_subscription_id` and
`razorpay_key_id`, and send its answer to the confirm route:

```json
{"razorpay_payment_id": "pay_example", "razorpay_signature": "<from Razorpay>"}
```

```json
{
  "data": {
    "checkout_id": "4a0c2a4e-6f0e-4a39-9d0e-0d8a5f0f7a11",
    "status": "ready",
    "message": "Payment received. Your tools are ready."
  },
  "meta": {}
}
```

`status` is `waiting`, `processing`, `ready`, `received` or `closed`. The status
route gives the same answer for a new clinic.

## 4. Sign-in details of a new clinic

When a new clinic's checkout is `ready`, the public confirm and status routes add
`login_mail`. No other answer has it.

```json
{
  "data": {
    "checkout_id": "4a0c2a4e-6f0e-4a39-9d0e-0d8a5f0f7a11",
    "status": "ready",
    "message": "Payment received. Your tools are ready.",
    "login_mail": {"email": "a***@example.com", "state": "sent"}
  },
  "meta": {}
}
```

| `state` | Meaning | What to show |
|---|---|---|
| `sent` | The mail has gone out | Look in your inbox; offer "Send again" |
| `sending` | It is on its way | Ask the status route again in a few seconds |
| `not_sent` | It did not go out yet; it is tried again | Offer "Send again" |
| `done` | No longer needed: an own password was chosen, or AV support gave one | Offer sign-in |

The full address is never given.

### Send again: POST /public/checkout/{id}/send-login

No body; an address in the body is ignored. The answer is 200 with only the
`login_mail` block:

```json
{"data": {"login_mail": {"email": "a***@example.com", "state": "sent"}}, "meta": {}}
```

A new mail holds a new password, and the one before stops working. Within 60
seconds of the last send nothing new goes out and the current state comes back,
so wait a minute before offering the button again. The answer can take about 20
seconds when the mail service is slow; the same is true for confirm.

## 5. The clinic's own subscriptions

### List: GET /mine

Reads only our own data; Razorpay is not asked. Newest first.

```json
{
  "data": {
    "subscriptions": [
      {
        "id": "0b0f6a0e-3f0b-4a59-8f43-6b1f0f6f5d10",
        "plan_name": "Posture Analysis (monthly)",
        "billing_period": "monthly",
        "billing_interval": 1,
        "total_paise": 118000,
        "currency": "INR",
        "tools": [{"id": "posture-tool", "name": "Posture Analysis"}],
        "status": "payment_due",
        "paid_until": "2026-12-24T10:00:00+00:00",
        "cancel_at_period_end": false,
        "can_cancel": true,
        "payment_action": "update_payment"
      }
    ]
  },
  "meta": {}
}
```

| `status` | Meaning |
|---|---|
| `starting` | Not collecting yet |
| `active` | Paid and renewing |
| `payment_due` | The last debit did not go through; see `payment_action` |
| `ending` | Cancelled; the paid period still runs until `paid_until` |
| `ended` | Over |

- `can_cancel` is false for `ending` and `ended`.
- `cancel_at_period_end` is true exactly while `status` is `ending`. It is kept
  for older readers; use `status`.
- `payment_action`: `update_payment` = offer the payment link below;
  `buy_again` = Razorpay has stopped trying, offer the tools again; `null` =
  nothing to do.
- `paid_until` is the end of the paid period. The tools stay open for 7 more days.

### Cancel: POST /{subscription_id}/cancel

No body. The mandate is cancelled at Razorpay at once, not at the end of the
cycle, so nothing more is debited. Access does not change: the tools stay open
until the date they already have (paid period plus 7 days). A debit that lands
around the cancel is recorded and extends that date. A cancel cannot be undone;
to continue, buy the tools again.

The answer is 200 with the subscription as in the list, normally `ending`.
Calling it again is safe and gives 200. After a 502 the subscription may still be
live: ask the user to try again.

### Update the payment method: GET /{subscription_id}/payment-link

Only while a debit has not gone through (`payment_action` is `update_payment`):

```json
{"data": {"url": "https://rzp.io/i/example"}, "meta": {}}
```

Ask for the link when the user clicks, open it, and do not keep it. After a 409
load `/mine` again: the payment may have gone through meanwhile.

## Rules for an existing clinic

- Send only the tools to add. They become a separate subscription; the running
  one is not changed.
- One chosen tool in use for more than 7 more days, without an end date, or in a
  subscription that still collects money refuses the whole cart
  (`ALREADY_ACTIVE`, which names only the refused tools).
- Exception for `tools` checkouts: free access with an end date. A tool in use
  for more than 7 more days can still be bought when that access was not paid
  for and ends within 28 days (monthly cart) or 365 days (yearly cart). Paid
  access, access without an end date and longer free access stay refused, and so
  does every tool in a subscription that still collects money. The Exercise
  Library has two parts, the library and the prescription tool; each part with
  more than 7 days left must meet this.
- A tool in a cancelled subscription is refused while its paid period runs and the
  tool stays open for more than 7 more days, also when AV support has saved the
  tool in Control Center since. After that it can be bought again.
- The paid period starts at once. Remaining free days are not added on top.
- When a payment failed and the old subscription stopped, all its tools are
  bought again together (`TOOLS_MISSING` names the ones to add). The old
  subscription is cancelled after the new payment.
- If a tool named by `TOOLS_MISSING` is itself `ALREADY_ACTIVE`, adding it does
  not help. The way out: cancel the old subscription in My account, then buy
  again.
- One checkout is open per clinic. The same cart gives the same checkout back;
  another cart closes the unpaid one.

## Error codes

### Quote and both checkouts (tools)

| Status | Code | `details` | What to do |
|---|---|---|---|
| 422 | CART_EMPTY | | Ask for at least one tool |
| 422 | CART_DUPLICATE_TOOL | `tools`: keys | Send each key once |
| 422 | TOOL_NOT_FOR_SALE | `tools`: keys | Remove them; load the price list again |
| 422 | TOOL_PRICE_MISSING | `tools`: keys | Not on sale for this period; load the price list again |
| 422 | GST_RATES_DIFFER | | Buy the tools separately |
| 422 | CART_ABOVE_LIMIT | | Above Rs 15,000 with GST; choose fewer tools |
| 422 | CART_NOT_AVAILABLE | | Show the message (AV support) |

### Both checkouts

| Status | Code | `details` | What to do |
|---|---|---|---|
| 422 | CHECKOUT_CHOICE_INVALID | | Send a plan or tools, not both, not half |
| 409 | PRICE_CHANGED | `quote`: a full quote | Show the new total; on yes, send it again with the new total |
| 404 | NOT_FOUND | | `plan_id` is unknown, not on sale, or a cart plan |
| 409 | PAYMENT_RECEIVED | | Money is already here. Never offer to pay again |
| 502 | PAYMENT_PROVIDER_UNAVAILABLE | | Try again in a few minutes |

### New clinic only

| Status | Code | `details` | What to do |
|---|---|---|---|
| 422 | STATE_INVALID | `field`: state | Choose the state from the list |
| 422 | GSTIN_INVALID | `field`: gstin | GSTIN and state must match |
| 409 | EMAIL_TAKEN | `field`: email | Offer sign-in |
| 503 | SIGN_UP_NOT_AVAILABLE | | Show the message. Nothing was created or charged |

### Existing clinic only

| Status | Code | `details` | What to do |
|---|---|---|---|
| 409 | ALREADY_ACTIVE | `tools`: `[{id, name}]` (empty `details` for a `plan_id`) | Remove these tools |
| 409 | TOOLS_MISSING | `tools`: `[{id, name}]` | Offer to add them. If one of them is then ALREADY_ACTIVE: cancel the old subscription in My account, then buy again. Or AV support |
| 409 | CHECKOUT_IN_PROGRESS | | Try again in a moment |
| 422 | BILLING_STATE_REQUIRED | `field`: billing_state | Ask for the state |
| 401 / 403 | (existing login, role and suspended-clinic answers) | | Clinic admin only |

### Confirm and status

| Status | Code | What to do |
|---|---|---|
| 400 | PAYMENT_NOT_CONFIRMED | Show the message; access follows by itself if money was taken |
| 404 | NOT_FOUND | Unknown checkout |

### Cancel and payment link

| Status | Code | What to do |
|---|---|---|
| 404 | NOT_FOUND | Unknown subscription, or not one of this clinic |
| 409 | PAYMENT_UPDATE_NOT_NEEDED | Payment link only: show the message and load `/mine` again |
| 502 | PAYMENT_PROVIDER_UNAVAILABLE | Try again in a few minutes |

### Send again

| Status | Code | What to do |
|---|---|---|
| 404 | NOT_FOUND | Unknown checkout, or not one of a new clinic |
| 409 | CHECKOUT_NOT_READY | The account does not exist yet; ask the status route |
| 409 | LOGIN_ALREADY_SET | Offer sign-in |
| 409 | LOGIN_MAIL_LIMIT | 10 mails were tried; show the message (AV support) |
| 503 | LOGIN_MAIL_NOT_AVAILABLE | Mail is off; show the message |

### Sign-in: POST /api/v1/auth/login

| Status | Code | What to do |
|---|---|---|
| 400 | TEMP_PASSWORD_EXPIRED (in `detail.code`) | The mailed password is older than 72 hours; show `detail.message` |

### Every route

| Status | Code | What to do |
|---|---|---|
| 429 | RATE_LIMITED | `details.retry_after` is in seconds |
| 503 | PAYMENTS_NOT_AVAILABLE | Payments are off (the default). Hide buying |

## Invoices of the clinic

Clinic admin only; the clinic comes from the token. Both routes also work while
payments are off, so they never answer `PAYMENTS_NOT_AVAILABLE`.

### List: GET /invoices

Newest first, no limit on calls. No invoices = an empty list.

```json
{
  "data": {
    "invoices": [
      {
        "id": "5d1c4a52-7d0b-4e0c-9f0b-0f6c5b1c2a10",
        "number": "AVS-2627-000001",
        "issued_at": "2026-12-24T10:00:00+00:00",
        "description": "AV Suite subscription: Posture Analysis (monthly)",
        "total_paise": 118000,
        "currency": "INR",
        "refunded_paise": 0
      }
    ]
  },
  "meta": {}
}
```

- `refunded_paise` is the sum of the refunds of that payment that went through.
- A payment can be without an invoice; then it is not in the list.

### PDF: GET /invoices/{invoice_id}/pdf

`application/pdf` as an attachment named `<number>.pdf`. 20 per 15 minutes per
clinic. The first download builds and stores the file; every later one returns
that same file, whatever has changed since. The first one can take a few seconds.

| Status | Code | What to do |
|---|---|---|
| 401 / 403 | (existing login, role and suspended-clinic answers) | Clinic admin only |
| 404 | NOT_FOUND | Unknown invoice, or not one of this clinic |
| 409 | INVOICE_NOT_READY | Show the message (AV support); trying again does not help |
| 429 | RATE_LIMITED | `details.retry_after` is in seconds |
| 503 | INVOICE_FILE_UNAVAILABLE | Show the message; try again in a few minutes |

## Loading prices (AV team)

`backend/app/scripts/load_tool_prices.py` explains the YAML file. It is a dry run
until `--apply` is added.
