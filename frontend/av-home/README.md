# AV Home

Sign-in, tool launcher and marketplace for AV Suite. Dev: `npm run dev` (port 3006).

Environment (names only):

- `NEXT_PUBLIC_API_URL`: API origin, same as the CRM.
- `NEXT_PUBLIC_SUPPORT_WHATSAPP`: support number for "Request access" (country code, digits). Empty: cards say "Ask AV support to enable this tool."
- `NEXT_PUBLIC_BASE_PATH`: set (e.g. `/home`) only when the hub origin serves this app; then tools open at `/crm`, `/posture`, `/exercises`, `/screening` and the sign-in is shared.
- `NEXT_PUBLIC_CRM_APP_URL`, `NEXT_PUBLIC_POSTURE_APP_URL`, `NEXT_PUBLIC_EXERCISE_APP_URL`, `NEXT_PUBLIC_SCREENING_APP_URL`: tool addresses when the app runs on its own URL.

Prices: `PRICES` in `src/lib/products.ts`. Tool sets: `TOOL_BLOCKS` in the same file.
