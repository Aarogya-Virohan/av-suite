# Payments in the Control Center (PAY-REFUND)

Support sees every payment a clinic made for AV Suite. An Owner can refund one.
Money is an integer in paise. The envelope and the errors are as in
`SUBSCRIPTIONS_API.md`. All amounts here are test values.

| Permission | Who | What |
|---|---|---|
| `platform.payments.read` | Owner, Support | list and detail |
| `platform.payments.manage` | Owner | refund, stop the auto-debit |

## Routes (under `/api/v1/platform/payments`)

| Method | Path | Works while payments are off |
|---|---|---|
| GET | `` | yes |
| GET | `/{id}` | yes |
| POST | `/{id}/refund` | no: 503 `PAYMENTS_NOT_AVAILABLE` |
| POST | `/{id}/stop-auto-debit` | no: 503 `PAYMENTS_NOT_AVAILABLE` |

### List and detail

Query: `clinic` (part of the name), `clinic_id`, `status` (`paid`,
`partly_refunded`, `refunded`, `disputed`, `other`), `needs_attention`, `page`,
`page_size`. Newest first.

`attention` is a list of `{code, text}`; `text` is ready to show.

| Code | When |
|---|---|
| `not_opened` | checkout `paid` with a `last_error`, or `paid_not_provisioned` |
| `amount_mismatch` | the amount received is not the price |
| `disputed` | a dispute is open |
| `charged_after_replacement` | an old subscription was charged after its replacement, not refunded |
| `refund_failed` | a refund failed and none was made after it |
| `refund_open` | a refund is open for more than a day |
| `auto_debit_running` | a refund should have stopped the auto-debit (chosen by the operator, or refunded in full in the Razorpay dashboard) and it still runs |

The first two end once the payment is refunded in full.

The detail adds the refunds, the tools, whether the auto-debit runs and, only
without a clinic, a masked email. Phone, card and UPI data are never given.

### Refund

```json
{
  "amount_paise": 50000,
  "expected_left_paise": 118000,
  "reason": "Bought by mistake",
  "stop_subscription": false,
  "close_tools": false
}
```

- `amount_paise`: left out = all that is left. At least 100.
- `expected_left_paise` (required): `left_paise` as the operator saw it. It is only compared.
- `stop_subscription`: left out = true when nothing is left after this refund, else false.

| Code | Status | Meaning |
|---|---|---|
| `NOT_REFUNDABLE` | 409 | the payment is not `captured` |
| `REFUND_CHANGED` | 409 | another refund was made since the page was read |
| `REFUND_TOO_HIGH` | 409 | more than what is left |
| `REFUND_REFUSED` | 409 | Razorpay said no; no money was sent and the amount is free again |

A 200 with `refund_status: "requested"` means that Razorpay has not confirmed.
`message` says the whole result in plain words.

## Why it cannot pay out twice

1. The payment is locked while the refund is checked and saved. Open and
   processed refunds plus the new one must stay within the amount.
2. Every refund changes what is left. A double click or a second operator still
   sends the old `expected_left_paise` and gets `REFUND_CHANGED`, also when the
   first refund is already finished.
3. The row is committed before Razorpay is called. Its id is the idempotency key
   and stands in the notes (`av_refund_id`). The body is built from the row only,
   so a retry is identical.
4. After a timeout, 5xx, 429 or 409 the row stays `requested` and its amount stays
   reserved. Before a retry the refunds of the payment are read from Razorpay and
   matched by the note. It is sent again only when it is not there.
5. After a 400 the list is read too, before the amount is freed: the refusal may be
   caused by an earlier try that did arrive.

**Do not refund by hand in the Razorpay dashboard while a refund here waits for
Razorpay.** Such a refund does not carry our note, so the daily job would still
send ours if enough of the payment is left.

## After the refund

- **Auto-debit**: cancelled at Razorpay at once, as in the clinic's own cancel, and
  recorded with the operator. The clinic's own log gets a row without a user. If it
  fails, the refund counts, `auto_debit` is `still_running`, and
  `/stop-auto-debit` (body: `reason`) tries again.
- **Close tools**: products of this subscription with source `purchase` are switched
  off. Left open and named: products covered by another subscription with a running
  paid period (one that still debits counts through its 7 days of grace; one whose
  last payment was refunded in full does not count), and products whose source is
  not `purchase`. While Razorpay has not confirmed the refund nothing is closed.
- **Credit note**: a processed refund of a payment with an invoice gets
  `AVC-<FY>-<6 digits>` in the same transaction. The year is that of the moment we
  record it, in Indian time. There is no PDF yet.
- **Buying again**: days of a cancelled subscription whose latest payment was
  refunded in full no longer block. A tool that is still open does.

## Webhook and daily job

Refund events read all refunds of the payment. A refund matches by Razorpay id,
then by our note. One with neither becomes a row without an operator, "Refunded in
the Razorpay dashboard". Unknown payments get no row. `processed` and `failed` are
never left again; the one exception is a `failed` that was only our reading of a 400
and has no Razorpay id: if Razorpay holds that refund after all, Razorpay wins.

The daily job (`open_refunds`) finishes refunds older than 2 minutes without a final
state. A dry run only counts them.

Audit actions, target `subscription_payment`: `payment.refund_requested`,
`payment.refund_<status>`, `payment.auto_debit_stopped`,
`payment.auto_debit_still_running`, `payment.tools_closed`.
