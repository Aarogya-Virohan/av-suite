import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { SESSION_FILE, STATE_FILE, T, signInOverApi } from "./tests/helpers";

// One sign-in for the whole run (the sign-in form allows 8 tries in 5 minutes
// per account, successful ones included). Every AV app keeps the session in
// localStorage under the same two keys, so one token signs the demo user in on
// the CRM, Exercise Library, Posture and Screening. Tests start signed in; only
// the login test (01) signs in through the form on purpose.
export default async function globalSetup() {
  const token = await signInOverApi();
  const origins = [T.crm, T.el, T.posture, T.screening].map((url) => ({
    origin: new URL(url).origin,
    localStorage: [
      { name: "token", value: token },
      { name: "userEmail", value: T.email },
    ],
  }));
  mkdirSync(dirname(STATE_FILE), { recursive: true });
  writeFileSync(STATE_FILE, JSON.stringify({ cookies: [], origins }));
  writeFileSync(SESSION_FILE, JSON.stringify({ api: T.api, email: T.email, token }));
}
