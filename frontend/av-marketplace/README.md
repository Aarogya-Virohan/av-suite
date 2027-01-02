# Aarogya Virohan Marketplace

The public store (home, tools, equipment, blog), `/login` and `/account`.

- Content comes from the public store API (`docs/marketplace/API_CONTRACT.md`), read on the server by `lib/server/store-api.ts` and kept for about 5 minutes. When the API cannot be reached, each section shows one calm line.
- Pages are made at request time, so `next build` needs no backend and no env.
- Sign-in: the browser calls the API directly, then hands the token to `/api/session/login`, which checks it and keeps it in an httpOnly cookie. The token is never in localStorage or in an address.
- `/api/platform/*` passes on only the exact pairs of method and path in `lib/server/platform.ts`. Ids must be UUIDs, a POST must come from this website, and its body is rebuilt from the expected fields.

## Paying

- The contract is `docs/marketplace/SUBSCRIPTIONS_API.md`. There is no flag here: while `GET /subscriptions/public/tool-prices` does not answer 200 with a price, the store shows "Price at launch" and "Online payment is not open yet."
- Every amount in the cart comes from `POST /public/quote`. A new clinic's browser asks the API directly (its limits count per visitor), a signed-in clinic goes through `/api/platform`.
- The cart is a modal `<dialog>`, so it closes before Razorpay opens. `checkout.js` is loaded only when somebody pays.
- `lib/payment.ts` runs one payment at a time and opens the same checkout again after a closed window. `lib/follow.ts` asks until a payment is confirmed. Until then nothing offers to pay again.
- `/paid` is for a new clinic. A reload needs only the checkout id in sessionStorage; localStorage holds which cart entries were paid for. Form data is never stored.

## Env values

| Name | Where | Use |
|---|---|---|
| `BACKEND_API_URL` | server | API origin, without a path |
| `NEXT_PUBLIC_API_URL` | browser, set before the build | API origin for sign-in, the newsletter and buying as a new clinic. The API must list this website in `CORS_ORIGINS` |
| `NEXT_PUBLIC_CRM_APP_URL` | set before the build | Address of the CRM, for the "Open my tools" and "Open the CRM" buttons |
| `STORE_LAUNCHED` | server | `true` lets search engines in and hides the "sample content" labels |

## Run locally

```sh
npm ci
node tests/fake-api.mjs        # made-up store content on :9005
BACKEND_API_URL=http://localhost:9005 npm run dev   # http://localhost:3005
npm test
```

`tests/fake-api.mjs` lists its options, for example how to use it together with a real local backend, or `FAKE_PAY=1` for prices and payments. `tests/browser.mjs` runs the paying pages in a real browser with a fake Razorpay window; how to start it is written at its top.
