# Mail (MAIL-a, MAIL-b)

AV Suite sends two kinds of email:

1. The "Forgot password?" link of the CRM login.
2. The sign-in details of a new buyer: link, email and a temporary password (see "Sign-in details").

Mail is off by default. While it is off, nothing on the login page changes, and **no new clinic can buy
online** (`SIGN_UP_NOT_AVAILABLE`). So turn mail on before payments. Existing clinics can buy without mail.

## Turn it on

Backend variables (Railway). The app reads them once, so restart it after a change.

| Variable | Value |
|---|---|
| `MAIL_ENABLED` | `true` |
| `MAIL_PROVIDER` | `resend` |
| `MAIL_API_KEY` | Resend key with sending access only |
| `MAIL_FROM` | `AV Suite <no-reply@...>`, on a domain verified in Resend |
| `MAIL_REPLY_TO` | Optional |
| `MAIL_APP_URL` | CRM address people open, with `/crm` on the hub. `https` (plain `http` only for localhost outside production) |
| `MAIL_TEST_RECIPIENTS` | Outside production only: the addresses that may get mail, comma separated. Empty: nobody gets mail |

A missing or wrong value switches mail off. The log then has one line such as
`Mail is off: MAIL_FROM is missing or not valid`, never the value. The app always starts.

`ENVIRONMENT` must be exactly `production` on production. With any other value only
`MAIL_TEST_RECIPIENTS` get mail.

In Resend, keep **click tracking and open tracking off** for the domain. Click tracking
replaces the link with one of its own, so the reset token would pass through it.

## Check and turn off

- `GET /api/v1/auth/password-reset/available` answers `{"data": {"available": true}}` when mail is on.
- To turn it off, set `MAIL_ENABLED=false` and restart. Links already sent then answer 503
  `MAIL_OFF`; the admin can still give a temporary password as before.

## How the link works

1. `POST /auth/password-reset/request {email}` gives the same answer for every email. The account
   is looked up after the answer has been sent.
2. An active account gets a link to `{MAIL_APP_URL}/reset-password#token=...`. The part after `#` is not sent
   to any server. The database (`password_reset_tokens`) holds only the SHA-256 of the token.
3. The link works once, for 30 minutes. A newer link ends the older ones, and so does every new password:
   the person's own change, a reset by the clinic admin or AV support, and a new sign-in details mail.
4. `POST /auth/password-reset/confirm {token, new_password}` sets the password, ends every session of
   the person and writes an audit row (`password_change`, `via: email_link`) in up to 5 of their clinics.
   It does not sign in. Two-step sign-in is still asked.

Limits in 15 minutes: 3 requests per email, 20 requests per IP, 20 confirms per IP.

| Answer | Code |
|---|---|
| 400 | `RESET_LINK_INVALID`: used, replaced, too old, unknown, or the account is not active |
| 422 | `PASSWORD_POLICY`: the link stays usable |
| 429 | `RATE_LIMITED` |
| 503 | `MAIL_OFF` |

## Sign-in details

A buyer types no password at checkout. After the payment the clinic and its owner are created, and the
owner gets a mail with a temporary password. It works for 72 hours; at first sign-in the owner must choose
their own password.

- `login_invites` holds one row per such owner: `expires_at`, `sent_at`, `attempts`, `last_error`. Never a
  password. The row goes away when the person chooses a password or gets one from the admin or AV support.
  **No row = no 72 hour limit.**
- Every send makes a new password and ends the one before, so only the newest mail works. Within 60 seconds
  of a send nothing new is sent.
- After 72 hours sign-in answers 400 `TEMP_PASSWORD_EXPIRED` (only when the password was right).
  "Forgot password?" still works then.
- A mail problem never changes the payment: the clinic, its tools and the invoice exist either way.

| `last_error` | Meaning |
|---|---|
| empty | Sent (`sent_at` is set), or the first send is about to start |
| `SENDING` | A send has started. Older than 2 minutes: it was cut off and is tried again |
| `NOT_SENT` | The provider did not take the mail, or outside production the address is not in `MAIL_TEST_RECIPIENTS` |
| `MAIL_OFF` | Mail was off. The password was not changed and no attempt was counted |

### Retries

A mail that did not go out is tried again after 2 minutes, up to 5 attempts:

- after every Razorpay webhook delivery, at most 3 mails;
- by the job `login_details_mail` of `python -m app.scripts.daily_jobs --apply`. It also runs while payments
  are off. Without `--apply` it only counts. While mail is off it succeeds and changes nothing. A mail that
  could not be sent makes the exit code 1.

The buyer can also press "Send again" on the paid page
(`POST /subscriptions/public/checkout/{id}/send-login`), up to 10 attempts in total.

### When a mail does not arrive

1. Ask the buyer to look in the spam folder and to check the masked address on the paid page.
2. Look for the audit action `login_mail.not_sent` in the platform audit log. There is one row per person, at
   the first failure, with the reason. For the current state, look at the person's `login_invites` row.
3. `MAIL_OFF`: turn mail on; the retries send it. `NOT_SENT`: the log has
   `Mail not sent after ...: <status>`; check the domain and the key in Resend.
4. `sent_at` is set but nothing arrived: look for a bounce in Resend. The buyer can press "Send again" or use
   "Forgot password?".
5. The buyer needs to get in now, or the address is wrong: in Control Center, reset the owner's password and
   pass the temporary password on. It has no 72 hour limit, and the mailed one stops working.

## Sending

Mail goes through the provider's HTTPS API, because Railway can block SMTP. One attempt takes at most
10 seconds. There is at most one retry, with the same `Idempotency-Key`, so a mail is not sent twice.
If both attempts do not work, the log has `Mail not sent after 2 attempt(s): <status or error type>`;
the person can ask again, and sign-in details are retried (see above).

Addresses, links, tokens and the key are never logged. Local only: `DEBUG=true` prints all SQL with its
values, so keep it off on a server.

## Code

- `backend/app/services/mail/`: settings, layout, provider interface, Resend, a fake sender for tests.
  To send another kind of mail: `build_message(...)`, then `send_mail(message, idempotency_key=...)`.
- `backend/app/services/password_reset.py`: the reset link. Routes are in `api/v1/auth.py`.
- `backend/app/services/login_invites.py`: the sign-in details. `deliver(user_id)` is the only way to send them.
- `backend/app/services/credentials.py`: `end_old_sign_in` ends old links and the 72 hour limit. Call it for
  every new password that is not a mailed one.
- CRM: `/forgot-password`, `/reset-password`, and the link on `/login`.
