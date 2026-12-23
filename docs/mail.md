# Mail (MAIL-a)

AV Suite can send email for one thing: the "Forgot password?" link of the CRM login.
It is off by default. While it is off, nothing on the login page changes.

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
3. The link works once, for 30 minutes. A newer link ends the older ones.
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

## Sending

Mail goes through the provider's HTTPS API, because Railway can block SMTP. One attempt takes at most
10 seconds. There is at most one retry, with the same `Idempotency-Key`, so a mail is not sent twice.
If both attempts do not work, the log has `Mail not sent after 2 attempt(s): <status or error type>`;
the person can ask again.

Addresses, links, tokens and the key are never logged. Local only: `DEBUG=true` prints all SQL with its
values, so keep it off on a server.

## Code

- `backend/app/services/mail/`: settings, layout, provider interface, Resend, a fake sender for tests.
  To send another kind of mail: `build_message(...)`, then `send_mail(message, idempotency_key=...)`.
- `backend/app/services/password_reset.py`: the rules above. Routes are in `api/v1/auth.py`.
- CRM: `/forgot-password`, `/reset-password`, and the link on `/login`.
