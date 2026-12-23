# Aarogya Virohan Marketplace

The public store (home, tools, equipment, blog), `/login` and `/account`.

- Content comes from the public store API (`docs/marketplace/API_CONTRACT.md`), read on the server by `lib/server/store-api.ts` and kept for about 5 minutes. When the API cannot be reached, each section shows one calm line.
- Pages are made at request time, so `next build` needs no backend and no env.
- Sign-in: the browser calls the API directly, then hands the token to `/api/session/login`, which checks it and keeps it in an httpOnly cookie. The token is never in localStorage or in an address.
- `/api/platform/*` passes on three GET paths only: `me`, `marketplace/installed`, `subscriptions/mine`.

## Env values

| Name | Where | Use |
|---|---|---|
| `BACKEND_API_URL` | server | API origin, without a path |
| `NEXT_PUBLIC_API_URL` | browser, set before the build | API origin for sign-in and the newsletter. The API must list this website in `CORS_ORIGINS` |
| `NEXT_PUBLIC_CRM_APP_URL` | set before the build | Address of the CRM, for the "Open my tools" and "Open the CRM" buttons |
| `STORE_LAUNCHED` | server | `true` lets search engines in and hides the "sample content" labels |

## Run locally

```sh
npm ci
node tests/fake-api.mjs        # made-up store content on :9005
BACKEND_API_URL=http://localhost:9005 npm run dev   # http://localhost:3005
npm test
```

`tests/fake-api.mjs` lists its options, for example how to use it together with a real local backend.
