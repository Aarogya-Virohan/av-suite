# Tool 03 Psycho-Social Screening: Decisions

Format: context, choice, reason, decided by. Status "pending sign-off" means it is built as the safe default and can still change.

Founders' answers arrived on 7 Nov 2026 (P-03): F1 = 1A, F2 = refined 2A, F3 = enhanced 3A, F4 = 4A now and 4B next, F5 = 5A, F6 = 6B, Q7 = 7B, Q8 = 8B now and 8A later. They also dropped DASS-21 for new links. S-D-031 to S-D-035 record what changed because of them.

A one-line index of every decision, and the points to review before deploy, during the pilot and before scale, is in Review_Points.md.

## S-D-001 Branch base
- Context: Tool 03 work starts on its own branch.
- Choice: `feat/tool03-psychosocial` from `origin/dev` at `770bc87507a541ae93700751c517de21c7dca708` (20 Oct 2026). Alembic head at that commit: `a8c4e2f1d903` (single head).
- Decided by: Onkar (handoff).

## S-D-002 Reuse the existing product key `psycho-social-screening`
- Context: the handoff proposed a new key `psychosocial-screening`. The repo already registers `psycho-social-screening` in `backend/app/core/products.py`, in migration `6b0f1d2c3a4e`, in `d0c1b2a3f4e5` (allowed clinic types) and in `frontend/av-marketplace/data/products.ts`.
- Choice: use `psycho-social-screening`. No new product row. Capability prefix mapping for it gets added in `PRODUCT_CAPABILITY_PREFIXES` when the capabilities land.
- Reason: a second key would split entitlements and break the marketplace card.
- Decided by: proposal, pending Onkar sign-off.

## S-D-003 Engine location and shape
- Choice: generic engine in `backend/app/screening/`. Instrument definitions are frozen Python dataclasses with an `id` and `version`, registered in `registry.py`. Scoring (`scoring.py`) is pure: no DB, no IO.
- Reason: definitions are reviewed in code and covered by tests. Sessions will store `instrument_id`, `instrument_version`, raw responses and computed results, so old results stay explainable. Tool 04 instruments plug in the same way.
- Decided by: Onkar (handoff section 8).

## S-D-004 Instrument wording is verbatim from the published forms
- PHQ-9 and GAD-7: item text, stems and the four options follow the published Pfizer forms, including the em-dashes inside PHQ-9 items 6 and 8 (fidelity to the instrument wins over our no-em-dash writing rule). Both are free to reproduce, no permission needed.
- DASS-21: item text and options from the Lovibond 1995 short form. One adaptation: the instruction says "choose the option" instead of "circle a number 0, 1, 2 or 3", because there is nothing to circle on screen. The DASS is public domain per its authors; we must reference the DASS website (done in `licence_note`, to be shown in the UI footer).
- Decided by: proposal, pending Onkar sign-off on the DASS instruction adaptation.

## S-D-005 PHQ-9 item 9 risk rule (founder question F1)
- Context: the SRS has no rule for item 9 (thoughts of self-harm).
- Choice: any answer above 0 on item 9 sets `risk_item_flag = true` and forces `referral_flag = true`, whatever the total.
- Decided by: founders, 7 Nov 2026 (F1 = 1A).

## S-D-006 Functional difficulty question kept, not scored
- Context: both published PHQ-9 and GAD-7 forms end with "how difficult have these problems made it...". It is not part of the score.
- Choice: included as an optional, unscored item (`phq9_difficulty`, `gad7_difficulty`) so the physio sees it. It never changes the total or the band.
- Decided by: proposal, pending Onkar sign-off.

## S-D-007 DASS-21 fully scored and validated
- Context: SRS section 6 lists DASS-21 scoring validation as a stretch goal for v1.0.
- Choice: scored and tested to the same bar as PHQ-9 and GAD-7. Subscale = sum of 7 items x 2, Lovibond 1995 cut-offs. Referral at Severe or above on any subscale (SRS 4.1.3).
- Decided by: Onkar (handoff plan step 2).

## S-D-008 Band labels
- PHQ-9 and GAD-7 lowest band is labelled "None-minimal" (Kroenke 2001 / Spitzer 2006 wording) where the SRS table says "None". Score ranges are identical.
- Decided by: proposal, pending Onkar sign-off.

## S-D-009 Patients are not product-gated
- Context: a clinic may buy Tool 03 without CRM.
- Finding (verified in `core/products.py`): `patients.*` capabilities are platform-core and are not in `CAPABILITY_PRODUCT_MAP`, so a screening-only clinic can still list and pick patients. No change needed for the patient picker.
- Decided by: verified fact, recorded for the build.

## S-D-010 Data model: one link, one session per screener
- Context: a physio can assign several screeners at once (SRS 4.1.1). One link per screener would mean several WhatsApp messages for one patient.
- Choice: `psychosocial_assignments` is the link (hashed token, expiry, status). Each assigned screener is a row in `psychosocial_sessions` with its own status, raw responses (JSONB), `instrument_id`, `instrument_version` and computed result. The patient fills them in the assigned order on one link.
- The token is `secrets.token_urlsafe(32)` and only its SHA-256 is stored, so a database leak does not expose working links. The link is shown once when it is created. If it is lost, the physio issues a new link, which kills the old one.
- Consent (`psychosocial_consents`) and referral actions (`psychosocial_referral_actions`) are append-only logs.
- Decided by: proposal, pending Onkar sign-off.

## S-D-012 No entitlement granted by migration
- Context: CRM lesson, new products need an explicit grant decision.
- Choice: migration `b3d7e1f0c2a9` creates tables only. A clinic gets `psycho-social-screening` through the existing marketplace install flow (`services/marketplace.py install_product`), the same as other add-on tools. No existing clinic gets it silently.
- Decided by: proposal, pending Onkar sign-off.

## S-D-013 Immutability enforced in the database too
- Choice: a Postgres trigger (`trg_psychosocial_sessions_immutable`) rejects any UPDATE of a session row whose status is already `completed`. DELETE stays allowed, which the deletion-on-request flow needs. The same SQL is attached to the model, so test databases built with `create_all()` have the trigger as well.
- Verified: the API test tries a raw UPDATE on a completed row and expects the error, and a manual check on a database built through the full Alembic chain gave the same error, while cascade DELETE still worked.
- Decided by: proposal, pending Onkar sign-off.

## S-D-011 Capabilities and the admin default (founder question F3)
- New keys in `core/rbac.py`: `screening.assign` (None/All), `screening.view` (None/Own/All), `screening.refer` (None/Own/All). Own means sessions the user assigned. All three map to the `psycho-social-screening` product in `core/products.py`, so a clinic without the product gets `PRODUCT_NOT_ENTITLED`.
- Shared file change: `_admin_template()` now leaves `screening.view` and `screening.refer` at None (`ADMIN_TEMPLATE_EXCLUDED`). SRS 3.2 says administrators never see individual responses. Admins keep `screening.assign`, so they can send links (F5 default) but cannot open results.
- Therapists start at None for everything, like every other module in this repo. An admin grants the screening keys per physio. Every grant is audited by the existing permissions endpoint.
- Gap found: the CRM permission grid (`frontend/crm/src/config/permissions.ts`) is a hardcoded list of 64 keys, so the new keys do not show there. The Tool 03 app will carry its own small access page for this (SRS 4.3.1). The CRM list needs the 3 keys later (Pending P-08).
- Decided by: founders, 7 Nov 2026 (F3 = enhanced 3A: admins send links and see their status, never scores, answers or flags; see S-D-032). F5 = 5A: providers and admins send links.

## S-D-014 Staff API shape
- Assign: `POST /api/v1/patients/{id}/psychosocial/sessions` with `{instruments, expires_in_days}` (1 to 30, default 7, F5 = 5A, founders 7 Nov). Returns the assignment and `screener_path` (`/screener/{token}`), path only. The app that hosts the screener adds its own origin, so the backend needs no frontend URL setting.
- Review: patient list, clinic worklist (`GET /psychosocial/sessions`, filter by status and flagged, risk-item rows first, which covers the F4 default "flagged badge in the session list"), session detail with every item, the answer label, the reasons for any flag and the baseline compare (first completed session of the same screener).
- Cancel only while nothing is answered (SRS 4.1.1 "not yet started"). Re-issue link kills the old token.
- Referral action log only on a completed, flagged session. Actions: referred_gp, referred_psychologist, referred_psychiatrist, already_under_care, patient_declined, monitor_and_rescreen, other, plus an optional note.
- CDSS read contract v1: `GET /patients/{id}/psychosocial/summary` gives the latest completed session per screener plus `referral_flag` and `risk_item_flag` (SRS 5.1). Supporting input only.
- Decided by: proposal, pending Onkar sign-off.

## S-D-015 Audit events carry no clinical values
- Events: `psychosocial.assigned`, `.cancelled`, `.link_reissued`, `.consent_granted`, `.consent_withdrawn`, `.completed`, `.result_viewed`, `.referral_logged`. Details hold ids and screener names only, never a score, band or flag, because admins can read the audit log (SRS 3.2). Opening a result is audited because it is sensitive data.
- Decided by: proposal, pending Onkar sign-off.

## S-D-017 Risk answer visible before submit
- Context: if a patient answers PHQ-9 item 9 above zero and then closes the page, the session never completes and no flag would show.
- Choice: every staff view computes `partial_risk` for in-progress sessions from the saved answers, so the physio sees it without a submit. The final flags are still written only on submit.
- 7 Nov: the Priority review list (S-D-033) also covers a risk answer followed by a withdrawal, which cancels the session.
- Decided by: founders, 7 Nov 2026, with F1 = 1A.

## S-D-016 Consent (founder question F6)
- The consent text lives in the backend (`app/screening/consent.py`) with a version string. Every consent row stores that version, so we can always show which wording a patient agreed to. A new version asks the patient again on their next link.
- Consent is per patient, asked before the first screener and again only when the text version changes (SRS 4.2.1). No answer is saved without it (`CONSENT_REQUIRED`).
- Withdrawal from the screener page records a `withdrawn` row, cancels every open link for that patient and blocks new links (`CONSENT_WITHDRAWN`). Completed results stay until a deletion request (S-L-005).
- Text status: `2026-11-07.pilot1`, the founders' own wording (7 Nov), replacing draft `2026-10-20.draft1`. Patients who agreed to the draft are asked again on their next link, because `consent_satisfied` checks the version.
- Approved for pilot clinics only. A legal check under the DPDP Act is required before a wider launch (P-15).
- Decided by: founders, 7 Nov 2026 (F6 = 6B).
- 9 Dec 2026: the text is now `2026-12-09.pilot2`. "Administrative staff cannot see your answers or scores" became "Front desk staff cannot see your answers or scores", because an admin sees answers by default and front desk never does. Earlier consent records keep their own version and are not changed; patients are asked again on their next link.

## S-D-018 Public screener routes and rate limiting
- Routes under `/api/v1/screener/{token}`: GET (questions and saved answers, no patient identity, no session ids, no scores), `/consent`, `/withdraw`, `/answers` (auto-save, one call per answer), `/submit`. Added to the ClinicGate public allowlist (shared file change).
- Answers are accepted strictly in order: only the next unanswered item. Re-sending the same answer is a no-op (safe retry). A different value for a saved item gets `ANSWER_LOCKED` (SRS 4.2.2). A row lock stops two fast taps from both claiming the next item. Re-sending a submit that already went through returns the same reply, so a dropped response loses nothing.
- Repo check first, as asked: there is no rate limiter in the repo, and the Turnstile check in `api/v1/booking.py` is a form CAPTCHA, not a rate limiter, so there was nothing to reuse. No new dependency was added (Onkar, 20 Oct).
- Limiter: in-process sliding window in `app/screening/rate_limit.py`, on the public routes only. Two keys per request: per link token 200 requests per 15 minutes, per client IP 600 per 15 minutes. All three screeners on one link take about 50 requests, so a real patient stays far below both. Memory is capped at 20,000 tracked keys. A blocked call gets 429 `RATE_LIMITED` with `Retry-After`.
- Client IP: the shared `get_client_ip()` trusts `CF-Connecting-IP` and the leftmost `X-Forwarded-For` from any caller, so it is not used. The limiter reads only the header named in the new optional setting `SCREENER_CLIENT_IP_HEADER`, otherwise `request.client.host`. Checked by running uvicorn with the Dockerfile flags (`--proxy-headers --forwarded-allow-ips=*`): `request.client.host` becomes the leftmost `X-Forwarded-For` entry. That is the real client only if Railway's edge replaces any client-sent `X-Forwarded-For`. Railway staff answers on this disagree. A Railway moderator says `X-Real-IP` is written at the edge and cannot be spoofed. Recommendation: set `SCREENER_CLIENT_IP_HEADER=X-Real-IP` on Railway before merge (Pending P-04). Spoofed IPs can only dodge the per-IP limit. The per-token limit and the 32-byte token still hold.
- Decided by: Onkar (in-process, no dependency, per token and per IP); header choice is a proposal pending Onkar.

## S-D-019 Standalone app `frontend/psychosocial` with CRM tokens copied verbatim
- Approved by Onkar (20 Oct): separate app, local build and test only. Onkar adds the Vercel project and the CORS origin at deploy time.
- `globals.css`, `brand.tsx`, `SlideOver.tsx` and `cn.ts` are verbatim copies from `frontend/crm` at commit `619502675d60dacd0226c074cb1b506258c9f955`, so a diff shows any drift. App-only CSS is in `app.css`. The CRM SlideOver uses `animate-fade-in` and `animate-slide-in-right`, which the CRM never defines. This app defines them in `app.css`.
- Same login and token storage key (`token`) as the CRM and Exercise Library. Gating comes from `/me` (`capabilities`, `active_products`).
- Pages: Screenings worklist (Needs attention includes unsubmitted risk answers), patient page (send screener, history, new link, cancel), result page (risk banner, score, severity, baseline, every answer, referral log), Access (SRS 4.3.1, because the CRM grid lacks the new keys), Add patient (for clinics without the CRM), public screener.
- Decided by: Onkar (app), proposal for the page set.

## S-D-020 Frontend tooling versions
- Shared dependencies are pinned to the CRM lockfile versions (Next 16.3.2, React 19.2.4, Tailwind 4.3.3, TanStack Query 5.101.4).
- Two deliberate differences. `vitest` is 3.2.4: npm 10.9 crashes (`Cannot read properties of null (reading 'edgesOut')`) on install with vitest 4 or 5. And `@types/node` is 22: vitest needs it, and the CRM lockfile has the same peer conflict with 20. Unit tests cover pure logic only. UI behaviour is covered by Playwright 1.56.0.
- Decided by: proposal, pending Onkar sign-off.
- Superseded on 3 Nov 2026 by S-D-030 for `next`, `eslint-config-next` and `vitest`.

## S-D-021 Patient screener behaviour
- One question per screen. Large option buttons work as a radio group (arrow keys, screen reader). The patient picks an option, then presses Next. Next saves the answer, and from then on it cannot change (SRS 4.2.2).
- Answers save in the background in order, so the next question shows at once (SRS 3.5). A dropped call retries with backoff, and Send waits until every answer is saved. If the server disagrees (`ANSWER_LOCKED` or `OUT_OF_ORDER`), the page reloads its state from the server.
- The patient never sees a score. After submit everyone sees the same calm message (S-D-035; until 7 Nov a referral flag added a line, which the founders' F2 answer removed). When the PHQ-9 item 9 risk flag is set, they also see Tele-MANAS (14416 or 1-800-891-4416, 24x7, verified on PIB 11 Feb 2026) and 112 for immediate danger, as tap-to-call links, on the screen only, never by WhatsApp or email.
- Patient-facing titles are plain ("How you have been feeling"). Question and option text is the published wording. The DASS website reference shows on DASS-21 screens.
- Decided by: founders, 7 Nov 2026 (F2 = refined 2A) for the messages; proposal, pending Onkar sign-off, for the rest.

## S-D-022 Scoring validation report is generated from the tests
- Context: SRS section 7, deliverable 02 asks for a document or test output showing correct PHQ-9 and GAD-7 scores for at least 5 inputs each, matched against published norms.
- Choice: `docs/screening/Scoring_Validation_Report.md` is generated by `backend/tests/screening/validation_report.py`. It runs the hand-written golden cases from `test_scoring.py` and every possible score through the production scoring function and prints expected and actual values side by side. The generator exits with an error on any mismatch. `test_validation_report.py` fails when the committed report no longer matches the engine, so the report cannot silently go stale.
- Coverage: 12 PHQ-9 cases, 8 GAD-7 cases, 10 DASS-21 cases, every total for each instrument, and invalid input, 153 checks in all.
- Verified: changing the GAD-7 Moderate band to 10 to 13 made the generator report 2 failures and made both report tests fail.
- Decided by: proposal, pending Onkar sign-off.

## S-D-023 Fixes found while re-running the frontend checks (22 Oct)
- App icon: the app had no favicon, so every page made the browser request `/favicon.ico` and log a 404 console error. The Playwright tests fail on any console error, and on a re-run 4 of 6 failed for this reason alone. Choice: `src/app/icon.png`, a copy of `public/brand/av-logo-mark.png`, which Next serves as the page icon. After the fix: 6 of 6 pass, twice. The CRM has no favicon either. That is noted here only, it is not changed from this branch.
- Vitest scope: there was no vitest config, so `npm test` also collected `e2e/screening.spec.ts` and exited with status 1 even though the 4 unit tests passed. Choice: `vitest.config.ts` limits vitest to `src/**/*.test.{ts,tsx}`. After the fix: `npm test` exits 0 with 4 of 4.
- Decided by: proposal, pending Onkar sign-off.

## S-D-024 Deletion on request (SRS 3.2)
- Context: SRS 3.2 says patients must be able to request deletion of their screening history, and the consent text tells them they can ask the clinic. Until now that needed a manual database step (S-L-005).
- Who: the clinic admin. A new capability `screening.delete` (None/All) is in the admin template and starts at None for therapists and front desk. Deletion cannot be undone, so one accountable role handles it (Onkar, 22 Oct). The admin still cannot see any answers or scores: the screen shows counts only. A clinic can grant `screening.delete` to another user through the permissions endpoint, and the grant is audited. The Tool 03 Access page does not show it.
- What is deleted, in one transaction: every link, every screener session (answers and results, including completed ones; the immutability trigger blocks UPDATE, not DELETE), every referral action and every consent record of that patient in that clinic.
- What is kept: if the patient's latest consent decision is a withdrawal, that one record stays (status, text version, date, with its link reference cleared). Without it, a clinic could send a new screener to a patient who said no. The patient profile itself is not touched.
- Audit: one `psychosocial.data_deleted` event with the admin's user id and the counts removed. No scores, bands, flags or screener names.
- API: `GET /patients/{id}/psychosocial/data` (counts and whether a withdrawal is on file) and `POST /patients/{id}/psychosocial/data/delete` with `{"confirm": "DELETE"}`. Any other confirm value is rejected with 422. Running it twice is safe.
- UI: a "Delete screening data" card on the patient page for holders of `screening.delete`. The drawer lists what is deleted and what stays, and the delete button unlocks only after typing DELETE.
- Verified: 7 backend tests in `test_deletion.py` check every table in the database before and after, a second patient's data staying intact, the kept withdrawal, 403 without the capability, 404 across clinics, and the audit details. Mutation checks (keep logic removed, consents not deleted, a clinical word in the audit details, the wrong capability) each made at least one test fail. Playwright runs the admin flow at 390 px and 1440 px and confirms both old links return 404 afterwards.
- Limits: S-L-011 (patients in the CRM recycle bin), S-L-012 (earlier audit events stay).
- Decided by: Onkar (admin only); the rest is a proposal, pending Onkar sign-off.

## S-D-025 Score trend and PDF summary (SRS 4.1.2, 4.1.4, 3.5)
- Trend: `app/screening/trend.py` builds one series per scored scale from completed sessions, oldest first. Points use the score stored at submit time. Bands and the referral line come from the published instrument definition (PHQ-9 and GAD-7 from 10, DASS-21 depression 21, anxiety 15, stress 26). The API (`GET /patients/{id}/psychosocial/trend`, `screening.view`) and the PDF both use it, so they always agree.
- Chart: drawn as SVG in the app, no new chart library. X is spaced by date, so 24 months of results spread by time, not by count. Bands are named on the chart and points carry a title, and a hidden table lists every result for screen readers (SRS 3.6). Values are printed on the points up to 12 results. On phones the chart keeps a minimum width and scrolls inside its card so labels stay readable; the page itself does not scroll sideways (checked in E2E 5).
- PDF: `GET /patients/{id}/psychosocial/report.pdf` (`screening.view`, same Own/All scope as the app). Rendered with WeasyPrint in a worker thread, streamed with `Cache-Control: no-store`, never stored, never on a public path. Content per SRS 4.1.4: trend charts, every completed session with scores, bands and flags, every referral action with note and author, plus clinic name, patient details, report ID, generation time and author, a disclaimer and a signature line. Individual answers are left out: the SRS does not ask for them and they stay one click away in the app. With Own scope the PDF says it includes only the user's own screenings.
- Look: brand constants and fonts are imported from the posture PDF module, the same way the prescription PDF does on `dev`. Nothing in the posture module changes.
- Audit: `psychosocial.report_generated` with the patient id and the number of sessions. No clinical values.
- Verified: 9 backend tests (series order, published referral lines, scope, clinic isolation, 24 monthly results with the PDF in under 15 s, headers, audit, report content, empty patient, HTML escaping). Five mutation checks (newest first, scope ignored, escaping removed, audit renamed, referral line off by one band) each failed at least one test. A 28-session, 24-month report was rendered and read page by page (about 2.5 s). Playwright downloads the PDF on phone and desktop and checks the file starts with %PDF.
- Decided by: proposal, pending Onkar sign-off.

## S-D-026 Repeat schedules and the Due list (SRS 4.1.1 recurring)
- Context: SRS 4.1.1 asks for screeners that repeat at an interval. Links reach the patient through the physio's WhatsApp, and the system cannot send WhatsApp itself. A link created by a scheduler would sit unused, so a scheduler or cron job adds moving parts for no gain.
- Choice: no scheduler. A schedule (`psychosocial_schedules`, migration `c4e8a2b6d1f3` on top of `b3d7e1f0c2a9`) stores the patient, the screener and the interval. The physio picks "Repeat" in the send drawer (just once, every 2, 4, 6, 8 or 12 weeks; the API accepts 1 to 52 weeks). One active schedule per patient and screener; sending again with another interval changes it. "Stop repeating" sets `stopped_at` and keeps the row.
- When it is due: last completed result of that screener + interval, or straight away if it was never answered and no link is open (cancelled or expired). While a link with that screener is open it is "waiting". If the patient's latest consent decision is a withdrawal it is "paused" and never due. Patients removed in the CRM are left out of the Due list.
- Where it shows: a "Due again" tab on Screenings (most overdue first, no results in it) and a banner on the patient page with "Send due screeners", which opens the send drawer with the due screeners ticked. Both need `screening.assign`, so an admin who sends links sees what is due but still no results.
- Deletion on request now also removes the patient's schedules (S-D-024).
- Audit: `psychosocial.schedule_set` (screeners and interval) and `psychosocial.schedule_stopped`. No clinical values.
- Verified: 12 backend tests (every state in the pure function including the boundary day, interval change, waiting, cancelled and expired links, withdrawn and removed patients, stop and restart, access, clinic isolation), the deletion tests now count schedules, six mutation checks each caught. Playwright runs the whole flow at 390 px and 1440 px. It caught a stale schedule card after a cancel, fixed in the same delivery. Migration upgrade, downgrade and upgrade again checked on an empty database; `alembic check` shows only the old enum drift (P-09).
- Decided by: Onkar (due list, no scheduler, 22 Oct); details are a proposal pending his sign-off.

## S-D-027 Clinic configuration (SRS 4.3.2)
- Context: SRS 4.3.2 asks for clinic-wide default screening intervals per instrument, and for configurable referral thresholds whose defaults match the published norms, with any clinic change confirmed.
- Default intervals: a new table `psychosocial_clinic_settings` (migration `d5f9b3c7e2a4` on top of `c4e8a2b6d1f3`), one row per clinic and screener, holding `default_repeat_weeks` (1 to 52, or empty for just once). The admin sets it on a new Settings page. It only prefills the Repeat field in the send drawer, and the sender can still change it. Changing a default never edits repeats that are already running.
- Prefill rule: one link has one repeat, so the default is used only when every ticked screener shares it. If they differ, the field stays at Just once and the drawer names each default. A screener that already repeats for this patient never gets the default, because sending with a repeat replaces the running interval (S-D-026). Without this rule, "Send due screeners" would quietly move a patient from, say, every 2 weeks to the clinic default. The drawer says which repeat is running and that Just once keeps it. While the patient's schedules are still loading nothing is prefilled.
- Thresholds: shown read-only on the same page, built from the instrument definitions (`app/screening/thresholds.py`) so the page cannot drift from scoring. A test checks the page's referral line against the scoring engine at every possible score. Editing is not built: it changes who gets a referral recommendation, which is a clinical decision for the founders, and PHQ-9 item 9 (F1) is still open. What editing would need is listed in Pending P-13.
- Access: new capability `screening.configure` (None/All), in the admin template, None for therapists and front desk. It holds clinic settings only, no patient data. The CRM permission grid does not list it yet (P-08), and the Tool 03 Access page does not manage it.
- API: `GET /psychosocial/settings` and `PUT /psychosocial/settings/{instrument_id}` (`screening.configure`). `GET /psychosocial/instruments` now also returns each screener's `default_repeat_weeks` for the send drawer.
- Audit: `psychosocial.settings_updated` with the screener and the value before and after. Saving an unchanged value writes nothing.
- Verified: 16 backend tests in `test_settings.py`, 6 new vitest cases for the prefill rule, and Playwright E2E 7 at 390 px and 1440 px (admin saves defaults, physio sees the prefill and the mixed-default hint, a running 4-week repeat stays at 4 weeks after the admin changes the default to 2 weeks and the due screener is sent again).
- Decided by: Onkar (start with 4.3.2, 22 Oct); read-only thresholds and the prefill rule are a proposal, pending Onkar sign-off.

## S-D-028 Anonymised clinic statistics (SRS 4.3.3)
- Context: SRS 4.3.3 asks for clinic statistics (sessions completed, band distribution, referral flag rate), all anonymised, filtered by date range and screener, with CSV export. SRS 3.2 says administrators see only anonymised, aggregated data.
- What is counted: completed screeners of the clinic whose completion date falls in the range. Dates are Indian calendar days (IST). The default range is the last 90 days, and the longest is three years. Open, cancelled and expired links are not counted. Bands come from the result stored at submit time, so an older result keeps the band it was scored with. Results of patients later moved to the CRM recycle bin are still counted, since nothing identifies them here.
- Small-cell rule (Onkar, 22 Oct: minimum 5): with fewer than 5 completed in the period only the total is shown. Any band count from 1 to 4 is hidden. If exactly one band is hidden, the smallest other non-zero band is hidden too, so the hidden one cannot be worked out from the total. The referral figure is hidden when either the flagged or the not-flagged count is from 1 to 4. Zero is always shown. The rules live in one pure module, `app/screening/aggregates.py`.
- Access: new capability `screening.aggregates` (None/All), in the admin template, None for therapists and front desk. The response holds only totals, labels and counts: no patient ids, names, session ids or scores. A test checks the response keys and that no UUID appears in it.
- API: `GET /psychosocial/aggregates?from=&to=&instrument=` and `GET /psychosocial/aggregates.csv` with the same parameters. The CSV carries exactly what the screen shows, with hidden cells written as "hidden". It is streamed with `no-store` and never stored. The file name is built in the browser, as for the PDF (S-L-013).
- Audit: `psychosocial.aggregates_exported` with the range and screener. Viewing the page is not audited.
- Verified: 24 backend tests in `test_aggregates.py` (suppression cases, a 5000-case randomised check that a hidden count can never be worked out from the total, referral rule, IST day boundaries at 23:59 and 00:01, other clinics and open links not counted, invalid ranges, CSV content and headers, audit, access). Playwright E2E 8 at 390 px and 1440 px: five patients answer, the counts show; a sixth answers Moderate and the page hides both affected bands and the referral figure; filters; the CSV download.
- Limits: S-L-017 (a whole group in one band), S-L-018 (computed per request in Python).
- Decided by: Onkar (minimum cell 5); the secondary rule, the referral rule and the rest are a proposal, pending Onkar sign-off.

## S-D-029 Referral contact directory (SRS 4.3.1)
- Context: SRS 4.3.1 asks the clinic admin to manage the referral contacts (name, role, contact details) physios use when they log a referral action. Until now the physio could only type a free-text note.
- Data: a new table `psychosocial_referral_contacts` (migration `e7a1c4b9d2f6` on top of `d5f9b3c7e2a4`) with name, role, phone, email and an optional note. At least one of phone or email is required, checked by the API and by a database constraint. Phone: digits with an optional leading +, spaces and hyphens, 6 to 20 digits. Clinic-level data only, no patient information.
- Archive, never delete: an archived contact drops out of the physio's list and can be restored. Nothing deletes a contact, so referral actions that named one keep their link.
- Referral actions: a new optional `contact_id`. The contact's name and role are copied onto the action when it is saved, so the log, the patient page and the PDF summary still say who it was after the contact is edited or archived. Referral actions stay append-only. Only an active contact of the same clinic can be chosen; anything else is refused with `CONTACT_UNAVAILABLE`. Logging an action without a contact still works.
- Access: managing the list uses `screening.configure` (clinic settings, admin template). The physio's picker (`GET /psychosocial/referral-contacts`, active contacts only, with phone and email so they can actually reach them) needs `screening.refer`. No new capability.
- API: `GET` and `POST /psychosocial/settings/referral-contacts`, `PUT /psychosocial/settings/referral-contacts/{id}`, `POST /psychosocial/settings/referral-contacts/{id}/archive` and `/restore`. Saving unchanged values or archiving twice writes nothing.
- UI: a "Referral contacts" card on the Settings page with add, edit, archive and restore. On the result page, "Referred to (optional)" lists active contacts and shows the chosen one's phone, email and note. The referral history on the result page, the patient page and the PDF names the contact.
- Audit: `psychosocial.referral_contact_created`, `_updated` (changed field names only), `_archived`, `_restored`. `psychosocial.referral_logged` now carries the contact id, never contact details or clinical values.
- Deletion on request (S-D-024) is unchanged: it removes the patient's referral actions, including their copy of the contact name. The directory itself is not patient data and stays.
- Verified: 18 backend tests in `test_referral_contacts.py` (create, edit, archive, restore, order, 11 invalid inputs, the database constraint, access, clinic isolation, the copied name and role after an edit and an archive, the PDF, the audit details) and Playwright E2E 9 at 390 px and 1440 px.
- Decided by: proposal, pending Onkar sign-off (Onkar asked for the SRS fields with an optional note, 22 Oct).

## S-D-030 Security upgrade of Next.js and vitest (3 Nov 2026)
- Context: `next` 16.3.2 had critical advisories (remote code execution in image optimization and in `use cache`, SSRF, cache poisoning, information disclosure). The fix version moved while we watched: 16.3.8 was enough on 22 Oct, but by 26 Oct three new advisories needed 16.4.1 or later. vitest 3.2.4 had two critical dev-only advisories.
- Choice: `next` 16.4.4 and `eslint-config-next` 16.4.4 (the latest release on 3 Nov), `vitest` 5.1.0. Exact versions, as before. React, Tailwind and the other shared versions are unchanged.
- Why vitest 5 now: the npm crash that kept vitest on 3.2.4 (S-D-020) no longer happens with npm 10.9.4; `npm ci` and all 24 unit tests pass on 5.1.0. vitest 5 needs Node 22.12 or later for `npm test`. It is a dev tool only: the Vercel build does not run it.
- Audit after the change, 3 Nov: production dependencies 0 findings. Dev dependencies 16 moderate, all one `minimatch` advisory inside the ESLint plugins; npm's only offered fix is a downgrade to eslint 4, so it stays (S-L-019).
- One lint change: `eslint-config-next` 16.4 adds a rule against `window.location.assign` for internal pages. `src/lib/api.ts` keeps it on purpose (a full page load on a 401 also drops the cached patient data of the old session, and the helper runs outside React), so that one line carries a scoped disable with the reason. Behaviour is unchanged.
- New test: Playwright E2E 10 signs in with a token the browser accepts but the server rejects, and checks the app returns to sign-in and clears the stored token. Mutation check: removing the redirect in `api.ts` alone did not fail it, because the staff layout also redirects once the token is gone; removing both made it fail. So the test covers the behaviour, and `api.ts` is the second of two safety nets.
- Verified twice: once in the working tree and once on a clean clone after `git am` (see the tracker for the run). tsc, eslint, 24 unit tests, `next build` and 20 Playwright runs (10 tests at 390 px and 1440 px) pass on both.
- Not in this change: CRM, the exercise library and the posture tool on `dev` are still on vulnerable `next` (the marketplace lockfile already has 16.4.3 and audits clean), and the backend still has Pillow 10.4.0. That is CRM Project code (P-14).
- Decided by: proposal, pending Onkar sign-off (Onkar asked on 3 Nov to start the work the founders' answers do not affect, verified twice).

## S-D-031 DASS-21 retired for new links (7 Nov 2026)
- Context: the founders chose PHQ-9 + GAD-7 only, 16 questions instead of 37. DASS-21 asks about depression and anxiety again and has no self-harm item, so it adds questions without adding the risk check.
- Choice: DASS-21 stays registered (`RETIRED` in `app/screening/registry.py`) so past results still render, score, trend and print. It can no longer be sent: `create_assignment` refuses it with `INSTRUMENT_RETIRED`, the send form and the Settings page list only PHQ-9 and GAD-7, and its default repeat cannot be set. A link sent before the change can still be answered and is scored as before. A DASS-21 repeat schedule shows the state "retired" and is never due; the provider can stop it. Statistics and their filter keep DASS-21 for past data.
- Not changed: the scoring engine, the validation report (DASS-21 checks stay, they prove past results), the DASS-21 band rules.
- PHQ-4 as a shorter first step was mentioned as an option for later, not decided. It would need a separate self-harm question.
- Decided by: founders, 7 Nov 2026.

## S-D-032 Sent links: status for admins, never clinical data (F3)
- Context: F3 = enhanced 3A. Admins do the paperwork, so they need to see who has not answered, without seeing any result. Before this, an admin could send a link but not see or cancel it (S-L-007).
- Choice: `GET /psychosocial/assignments` (needs `screening.assign`) lists every link of the clinic, newest first, with patient name, screeners, sent date, sender, expiry, a status (pending, expired, completed, cancelled) and whether it can still be cancelled. The response model has no score, band, answer or flag field, and a test checks the exact field set. Filter by status, paged.
- UI: a "Sent links" page. Staff who can send but not see results (admins by default) land there after sign-in. A completed row shows "Clinical data restricted to treating provider." unless the user may see results; the patient page says the same. "Cancel link" uses the existing cancel endpoint and only shows while nothing is answered.
- Decided by: founders, 7 Nov 2026 (F3 = enhanced 3A). Page layout: proposal, pending Onkar sign-off.

## S-D-033 Priority review until a provider opens the result (F4 = 4A)
- Context: F4 = 4A for launch. The founders asked for a widget at the top of the provider's dashboard that keeps a self-harm result pinned until a provider has opened it, because a sorted list can be scrolled past.
- Choice: new append-only table `psychosocial_session_reviews` (migration `f2b6d8a4c1e9` on top of `e7a1c4b9d2f6`). Opening a result that needs review writes one row (who, when). Completed sessions stay immutable; that is why it is a separate table.
- In the list (`GET /psychosocial/priority`, needs `screening.view`, same Own/All scope as the worklist): a completed PHQ-9 with the risk flag; an unsubmitted risk answer (in progress); and a risk answer followed by the patient's withdrawal, which cancels the session. A look at the unsubmitted answers does not count for the submitted result: after submit it comes back until opened again.
- UI: "Priority review" box above the Screenings tabs, refreshed on every visit and every minute, hidden when empty. Admins never see it.
- Deletion on request removes the review rows too (S-D-024).
- Next (4B, not built): an email to the provider that says only that a result needs attention, with no patient name, score or condition. Needs an email provider (P-16).
- Decided by: founders, 7 Nov 2026 (F4 = 4A). Data model: proposal, pending Onkar sign-off.

## S-D-034 Links stop when the clinic's screening product is not enabled
- Context: a link stays valid for up to 30 days. If the clinic's product is disabled or removed in that time, nobody would see new answers, so a self-harm answer could sit unseen.
- Choice: every public screener call checks that `psycho-social-screening` is enabled for the link's clinic, before any other check. If not: 403 `SCREENING_UNAVAILABLE`, and the patient sees "This screening is not available right now. Please contact your healthcare provider directly." Nothing is saved. Turning the product back on makes the same link work again.
- Decided by: proposal, pending Onkar sign-off (raised in the founders' chat as the lapsed subscription case).

## S-D-035 "Healthcare provider" wording and the founders' patient messages (F2, F5)
- Context: the SaaS is for healthcare providers in general, not only physiotherapists.
- Choice: patient-facing text says "healthcare provider" (screener, WhatsApp message, consent, error pages). Staff text says "provider". Instrument wording is unchanged.
- After submit (F2): "Thank you for completing this screening. Your answers have been securely shared with your healthcare provider, who will discuss them with you at your next appointment." On a risk answer the support card adds: "We noticed you might be going through a particularly tough time. Free, confidential support is available 24/7." with Tele-MANAS and 112.
- Fallback pages (F5): already completed, "If you need to update your answers, please contact your healthcare provider."; expired, "For your security, this screening link has expired. Please contact your healthcare provider to request a new link."
- Decided by: founders, 7 Nov 2026.

## S-D-036 Results access only for treating providers (closes S-L-008)
- Context: the pilot consent text (S-D-016) tells patients that administrative staff cannot see their answers or scores. Until now an admin could grant `screening.view` to themselves, or to front desk staff, through the permissions endpoint.
- Choice: `PUT /api/v1/users/{id}/permissions` checks every new or widened grant of `screening.view` or `screening.refer` (`app/screening/access.py`):
  - therapist: allowed;
  - front desk: refused, 403 `SCREENING_CLINICAL_ROLE`;
  - admin: allowed when another user grants it (audited as before), or when the admin is the only active staff member of the clinic (a solo owner who treats patients); refused when an admin grants it to themselves in a clinic with other staff, 403 `SCREENING_SELF_GRANT`.
- Revoking is always allowed. An unchanged existing override is not re-checked, so saving other permissions never fails because of an old grant.
- The Tool 03 Access page no longer offers results access for front desk staff and clears an old grant on save.
- Shared file changed: `backend/app/api/v1/users.py` (one call before the lockout guard). The CRM shows the error message from the structured detail it already reads.
- Decided by: Onkar, 8 Nov 2026 (rule "clinical role plus owner-provider").

## S-D-037 Consent-only link after a withdrawal (Q7 = 7B, closes S-L-006)
- Context: a withdrawal stops every link and blocks new ones. A patient who later changes their mind had no way back.
- Choice: staff with `screening.assign` send a consent-only link from the patient page, only while the patient's latest consent is a withdrawal. The link (`/consent/{token}`, 7 days, token stored only as a SHA-256 hash, new table `psychosocial_consent_requests`, migration `a7c3e9b5d2f8` on `f2b6d8a4c1e9`) shows the current consent text. The patient ticks the box and taps "Yes, I agree", or taps "No, thank you".
- Yes writes a new granted consent row with the current text version, so the next screener needs no second consent and paused repeat schedules start again. No changes nothing else; the provider can ask again later.
- A new link stops the previous open one. The same answer twice is accepted; a changed answer is refused (`ALREADY_ANSWERED`). Expired, cancelled and unknown links, and clinics whose screening product is off, behave as for screener links. Public routes `GET /screener/reconsent/{token}` and `POST /screener/reconsent/{token}/answer` go through the same rate limiter.
- Audit: `psychosocial.reconsent_requested`, `psychosocial.reconsent_granted`, `psychosocial.reconsent_declined`, with no clinical values. Deletion on request removes these links too and keeps the withdrawal.
- The patient page shows the withdrawal, the latest consent link and its state, and hides "Send screener" until the patient opts back in. The drawer asks staff to send the link only when the patient has said they may want to take part again.
- Decided by: founders, 7 Nov 2026 (Q7 = 7B). Flow and wording: proposal, pending Onkar sign-off.

## S-D-038 Warning before sending the same screener again within 14 days
- Context: suggested in the founders' chat. PHQ-9 and GAD-7 ask about the last 2 weeks, so an earlier repeat mostly re-measures the same period.
- Choice: sending a screener that went to the same patient in the last 14 days (not counting cancelled ones) returns 409 `RECENTLY_SENT` with the screeners and dates. The send drawer shows the warning with "Send anyway", which repeats the request with `allow_recent: true`. It is a warning, not a block.
- Decided by: proposal, pending Onkar sign-off.

## S-D-039 Provider-shared report (founders' F2 follow-up)
- Context: the founders chose the "provider-in-the-loop" model (7 Nov): no automatic sharing; after the consultation the provider shares a report with their advice and helpful resources.
- Choice, as the founders described it:
  - A "Share with patient" button on a completed PHQ-9 or GAD-7 result (screening.view, same Own/All scope). It shares the whole link, so PHQ-9 and GAD-7 sent together go together. DASS-21 is not shareable (retired, no patient wording).
  - The form: "Add clinical advice or next steps (This will be visible to the patient)" with 4 quick-fill chips, "Attach resources" with a checklist (Tele-MANAS, sleep hygiene, progressive muscle relaxation, the pain-stress connection, a breathing exercise), and up to 3 links of the provider's own (https only). Advice or at least one resource is required.
  - Delivery: a WhatsApp message with no scores or condition, only the link (`/report/{token}`, 30 days by default, 1 to 30).
  - The patient page shows the provider's advice first, then "PHQ-9 score: 18 out of 27. Elevated indicators of low mood or tiredness.", then "Your prescribed resources". Band names, flags and answers are never sent to the page. Every page ends with the Tele-MANAS and 112 line, shown to everyone so it says nothing about one result.
- Access check: the founders' chat suggested the year of birth. A year of birth alone has about 100 likely values, so it is not the security; the 256-bit link token is. The year is a second check against a link that reaches the wrong person: it is asked when the patient record has a date of birth, and 5 wrong tries lock the link (the provider shares again). A one-time code to the phone is the long-term check (P-19).
- Resources: every link was opened and checked on 9 Nov 2026 (NHS Every Mind Matters sleep page, NHS breathing exercise, UCLH relaxation techniques, Tame the Beast). Tele-MANAS has no verified official web page, so it shows the verified numbers as call buttons. Resources live in `app/screening/share.py`.
- Data: table `psychosocial_shared_reports` (migration `b8d4f0c6e3a1` on `a7c3e9b5d2f8`) stores the advice, chosen resources, own links, expiry, lock and open counts, and only a hash of the token. Scores are read from the completed sessions when the page opens. The provider can stop sharing at any time and sees whether and how often the patient opened it.
- Audit: `psychosocial.report_shared`, `report_opened` (first open), `report_locked`, `report_revoked`, without scores. Deletion on request removes shared reports.
- Decided by: founders, 7 Nov 2026 (flow, form, wording, order). Year-of-birth lock, link length and resource list: proposal, pending Onkar sign-off.

## S-D-040 Next.js 16.4.5 in `frontend/psychosocial` (10 Nov 2026)
- Context: the CRM Project moved `frontend/crm` to `next` 16.4.5 and reported 16.4.4 as still vulnerable (P-14).
- Choice: `next` and `eslint-config-next` 16.4.5, exact versions, the same release as the CRM. `package.json` and `package-lock.json` only; no code change.
- Audit, 10 Nov: `npm audit --omit=dev` shows 0 findings on 16.4.5. The same audit on the old 16.4.4 lockfile also showed 0 findings: npm's advisory data lists the latest `next` advisories for 16.0.0 to 16.4.0 only. So this is a patch update that keeps Tool 03 on the same `next` as the CRM, not a fix for a finding npm reports today.
- Verified: tsc, eslint, 26 unit tests, `next build`. Playwright not run for this change (version only).
- Decided by: Onkar, 10 Nov 2026.

## S-D-041 DASS-21 fully removed (17 Dec 2026)
- Context: DASS-21 was retired for new links on 7 Nov 2026 (S-D-031) but stayed registered so past results could still render. It was still visible in Clinic stats (the screener filter and "All screeners").
- Checked on 17 Dec 2026: production and staging have 0 rows with `instrument_id` 'dass21' in `psychosocial_sessions`, `psychosocial_schedules` and `psychosocial_clinic_settings`. No past result needs the DASS-21 code.
- Choice: DASS-21 is removed from the product: the instrument definition, its registry entry, threshold source, trend order, the `InstrumentId` type (backend schema, psychosocial frontend, CRM API types), its English patient texts, the screener footer, the Clinic stats filter option, and its section of the scoring validation report. Sending "dass21" to the assign or settings routes is now a 422 validation error and creates nothing. An assign request holds at most 2 screeners.
- Kept: the general retired mechanism (`RETIRED` is now empty; `is_sendable`, `INSTRUMENT_RETIRED` and the "retired" schedule state stay) and the general support for a questionnaire with several scales (scoring, trend, aggregates, PDF, pages). Tests cover both with a made-up questionnaire that exists only in the tests. PHQ-9 and GAD-7 are unchanged: items, scores, bands, referral rules, the question 9 flag, versions and wording; their output was compared before and after.
- Not changed: S-D-004, S-D-007 and S-D-031 stay as history. No migration.
- How to bring it back: `git revert` the merge of branch `feat/dass-out`. That restores the definition, the tests and this report section together; it would come back retired (S-D-031) unless that is changed too.
- Decided by: founders (S-D-031), removal planned by the Coordinator, 17 Dec 2026.

## S-D-042 Hindi screener: official PHQ-9 / GAD-7 texts and approved consent (18 Dec 2026)
- Context: a patient who picks Hindi saw the consent, PHQ-9 and GAD-7 in English with the "shown in English" notice; only the buttons were Hindi.
- Questionnaires: the official "Hindi for India" PHQ-9 and GAD-7 from https://www.phqscreeners.com (read 18 Dec 2026), copied word for word into `app/screening/instruments/translations.py` for version 1.0.0, Unicode NFC, with the publisher's Hindi licence line.
- One typo of the published GAD-7 file is corrected: item 4 "मे" -> "में".
- The official Hindi GAD-7 has no difficulty question. `gad7_difficulty` uses the official Hindi PHQ-9 difficulty question and its options, as the English GAD-7 uses the same question as the English PHQ-9.
- Consent: the Hindi text in `app/screening/consent.py`, approved by the founders and confirmed by Onkar on 18 Dec 2026. It is stored as version `2026-12-09.pilot2-hi`. `CONSENT_TEXT_VERSION` and the English text are unchanged, so nobody is asked again.
- Not changed: scoring, ids, values, bands, the question 9 flag, the staff result page and the PDF (English). No migration.
- Decided by: founders (consent wording), Onkar (18 Dec 2026). Texts: publisher.

## S-D-043 Support message for every patient, consent pilot3, all languages, share after explaining (19 Dec 2026)
- Support message: every patient sees the same calm message after the last answer, whatever the score, on the shared report page and in the summary PDF: the clinic (with its phone when the clinic has a usable one), Tele-MANAS 14416, and 112. Buttons: clinic (only with a usable phone), 14416, 112. The old title, body and the 1-800 number are gone from this card; the Tele-MANAS item in the share resources is unchanged. The report page and the PDF add the activities line below the message.
- Question 9: a saved PHQ-9 item 9 answer of 1 or more shows the same card from the next screen on. The server decides from the saved answers with `risk_item_rules` (the rule of the staff side), returns one boolean on the answer call and on the page load, so it survives a reload. The page never says which answer it was.
- Clinic phone: a clinic phone is usable when, kept as digits with a leading +, it has 6 to 15 digits. Without one the message has its own no-phone wording in every language and no clinic button. Only the screener page and the opened report get the phone; the year-of-birth gate does not.
- Exercise PDF: the last safety line now says to stop exercising and go to the nearest emergency department, or call 112.
- Consent: paragraph 4 now says that only the patient and the authorised team at the clinic can see the answers, scores and report. Version `2026-12-19.pilot3`; every patient is asked once more on the next link. A yes in one language counts for every language of the same version.
- Languages: Hindi and the 16 other registry languages have the full consent text and the new patient texts. Approved by Onkar on 19 Dec 2026 without native readers. Check: translation, then a separate back-translation to English without the source, compared sentence by sentence; differences in meaning fixed. The official-text rule for PHQ-9 / GAD-7 is unchanged: those stay in English with a notice outside Hindi. The Urdu WhatsApp greeting is now "آداب".
- Share: the provider ticks "I have explained this result to the patient" before sharing; the server refuses a share without it (`EXPLAIN_FIRST`) and the audit entry `psychosocial.report_shared` records it. "Live" flags of the registry are not changed. No migration.
- Decided by: Onkar for the founders, 19 Dec 2026 (approved English texts, all languages); lane HELP-TEXT.

## S-D-044 Only the clinic owner sees screening answers by default (19 Dec 2026)
- Context: every admin of a clinic could see the patients' screening answers. The admin template gave `screening.view` and `screening.refer`, and migration `psyadm20261209` also stored them for the active admins of clinics with Psychosocial on.
- Owner: the clinic's admin who is `org_owner` of the clinic's organisation, else its oldest admin membership (`app/services/clinic_owner.clinic_owner_id`). One rule for the access switch, the owner badge, the password reset and the two-step reset.
- Choice: the admin template no longer holds `screening.view` and `screening.refer`. Only the clinic owner can switch "See screening answers" on for an admin (403 `OWNER_ONLY` otherwise); switching it off stays possible. "Apply standard access" neither gives nor removes it.
- Owner account: someone other than the owner cannot change the owner's tools, access or permissions, apply standard access to the owner, or delete the owner (403 `OWNER_PROTECTED`). The owner's password and two-step sign-in can only be reset by AV support (403 `OWNER_RESET_PLATFORM_ONLY`).
- CRM: an Owner badge in User Management, the access switch locked for anyone but the owner, and a "Please contact today" list on the dashboard and the patient page (from `GET /psychosocial/priority`: risk results nobody has opened yet; it shows only the patient, the time and a link).
- Data: migration `owneracc20261220` (on `mfaprep20261216`) deletes the `screening.view` and `screening.refer` rows with scope "all" or "own" of every admin who is not the owner of that clinic. A "none" row and every other row stay. The downgrade changes nothing; the owner can give the access back in Settings > User Management.
- Production, 21 Dec 2026: the migration log said "2 rows deleted for 1 admins (not the owner) in 1 clinics". A dump was taken before the merge. Checked on production the same night: an admin who is not the owner sees "Screening answers are not turned on for you"; the owner sees the answers; after the owner switched the access on, the admin saw them; it was switched off again.
- Shipped in #142.
- Decided by: Onkar, 19 Dec 2026; lane OWNER-ACCESS.

## S-D-045 Publisher texts of PHQ-9 / GAD-7 are kept as printed (20 Dec 2026)
- Context: the official PHQ-9 and GAD-7 texts from https://www.phqscreeners.com were added for the patient languages that have a publisher file (#143, after the Hindi texts of S-D-042).
- Choice: the publisher's wording is kept as printed. Only clear printing errors are corrected: a missing, wrong or stray letter, or a joined word. No word is replaced by another. Printed double spaces become single spaces.
- Corrections: for the languages of #143, commit `d059ff8` (20 Dec 2026). Hindi GAD-7 item 4 "मे" -> "में" (S-D-042). Urdu GAD-7 (added with #144): the quote mark printed for the tanween in تقریباً and فوراً, the missing hamza in تناو, the joined ہوجانا split, and the first two lines of the licence note, printed in the wrong order, swapped.
- Not changed: scoring, item ids, values, bands and the question 9 flag. Scoring never reads the translations. No migration.
- Rule in code: `app/screening/instruments/translations.py` (module docstring).
- Shipped in #143 (into `feat/lang`), in production with #136 (21 Dec 2026). Patients are offered these languages since #145 (21 Dec 2026).
- Decided by: Onkar, 20 Dec 2026.

## S-D-046 Our own translation where the publisher has no text (20 Dec 2026)
- Context: the publisher has PHQ-9 only in Bengali, Assamese and Odia, GAD-7 only in Urdu, and neither in Nepali. A patient who picks a language must not get an English form (Onkar, 18 Dec 2026).
- Choice (founders, option B, 20 Dec 2026): our own translation fills only the missing lines.
  - GAD-7 in Bengali, Assamese and Odia: items 1 to 7 are ours. The instructions, answer options, difficulty question, its options and the licence line are the publisher's own PHQ-9 lines of the same language.
  - GAD-7 in Urdu: only the difficulty question and its options are ours (the publisher's GAD-7 files have no difficulty question).
  - PHQ-9 in Urdu: items 1 to 9 and the difficulty question are ours. The instructions, answer options and licence line are the publisher's own GAD-7 lines in Urdu.
  - PHQ-9 and GAD-7 in Nepali: every line is ours.
- Method: made with AI, without native readers (Onkar, 19 Dec 2026): two separate translations, merged, a back-translation to English made without the source, compared sentence by sentence, then a separate review. Question 9 is plain, keeps both parts and has no examples.
- Marking: every entry with at least one line of ours has `own=True`. Only tests read it; no page, API answer or PDF shows it. These texts are never called official or validated anywhere (founders, 20 Dec 2026).
- Not changed: scoring, item ids, values, bands and the question 9 flag. No migration.
- Still open: send the texts and the method to the publisher (questions@phqscreeners.com), as the publisher asks for every new translation. The email must say that AI was used.
- Shipped in #144 (into `feat/lang`), in production with #136 (21 Dec 2026). Patients are offered these languages since #145 made every registry language live (21 Dec 2026).
- Decided by: founders (option B) and Onkar, 20 Dec 2026; lane LANG-OWN.
