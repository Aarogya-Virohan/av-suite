# Tool 03 Psycho-Social Screening: Review Points

One place to see what was decided and what must be looked at again, and when. Details stay in Decisions.md (S-D), Known_Limitations.md (S-L) and Pending.md (P). This file links to them and does not repeat them. Update it in the same commit as any new decision or limitation.

Last updated: 17 Dec 2026 (S-D-041). Before: 10 Nov 2026 (S-D-040; P-08, P-14 and the deploy rows checked against `release/crm-oct` 68adf0d).

## 1. Decision index

Status: **Onkar** = decided by Onkar. **Founders** = decided by the founders on 7 Nov 2026 (P-03). **Sign-off** = proposal, waiting for Onkar's sign-off (P-07). **Fact** = verified, nothing to decide.

| ID | Decision | Status |
|---|---|---|
| S-D-001 | Branch from `dev` at 770bc875 | Onkar |
| S-D-002 | Reuse product key `psycho-social-screening` | Sign-off |
| S-D-003 | Pure, versioned scoring engine in `backend/app/screening/` | Onkar |
| S-D-004 | Published instrument wording, one DASS-21 instruction adapted for screens (DASS-21 part removed, S-D-041) | Sign-off |
| S-D-005 | PHQ-9 item 9 above 0 sets the risk flag and forces referral | Founders (F1 = 1A) |
| S-D-006 | Difficulty question kept, not scored | Sign-off |
| S-D-007 | DASS-21 fully scored and validated (removed, S-D-041) | Onkar |
| S-D-008 | Lowest PHQ-9 and GAD-7 band labelled "None-minimal" | Sign-off |
| S-D-009 | Patients are not product-gated | Fact |
| S-D-010 | One link, one session per screener, token stored only as a hash | Sign-off |
| S-D-011 | Capabilities; admin sees no individual results | Founders (F3 = enhanced 3A) |
| S-D-012 | No entitlement granted by migration | Sign-off |
| S-D-013 | Completed sessions immutable, also in the database | Sign-off |
| S-D-014 | Staff API shape | Sign-off |
| S-D-015 | Audit events carry no clinical values | Sign-off |
| S-D-016 | Consent text `2026-11-07.pilot1`, pilot only until the DPDP legal check | Founders (F6 = 6B) |
| S-D-017 | Risk answer visible to the provider before submit | Founders (with F1) |
| S-D-018 | Public screener routes, in-process rate limits, client IP header | Onkar (header choice: Sign-off) |
| S-D-019 | Standalone app `frontend/psychosocial` on the CRM theme | Onkar |
| S-D-020 | Frontend tooling versions (Node types 22); next and vitest superseded by S-D-030 | Sign-off |
| S-D-021 | Patient screener behaviour and wording | Founders (F2 messages), rest Sign-off |
| S-D-022 | Validation report generated from the tests | Sign-off |
| S-D-023 | App icon and vitest scope fixes | Sign-off |
| S-D-024 | Deletion on request by the clinic admin | Onkar (admin only), rest Sign-off |
| S-D-025 | Score trend and PDF summary, never stored | Sign-off |
| S-D-026 | Repeat schedules with a Due list, no scheduler | Onkar (no scheduler), rest Sign-off |
| S-D-027 | Default repeat per screener; thresholds read-only | Onkar (scope), rest Sign-off |
| S-D-028 | Anonymised statistics with a minimum cell of 5 | Onkar (minimum 5), rest Sign-off |
| S-D-029 | Referral contact directory; contacts archived, never deleted; name and role copied onto each referral | Sign-off |
| S-D-030 | Next.js 16.4.4 and vitest 5.1.0 for security advisories; production audit 0 | Sign-off |
| S-D-031 | DASS-21 retired for new links, past results kept | Founders |
| S-D-032 | Sent links page: status only for admins, cancel an unopened link | Founders (F3), layout Sign-off |
| S-D-033 | Priority review pinned until a provider opens the result | Founders (F4 = 4A), data model Sign-off |
| S-D-034 | Links stop when the clinic's screening product is not enabled | Sign-off |
| S-D-035 | "Healthcare provider" wording and the founders' patient messages | Founders |
| S-D-036 | Results access only for treating providers; no self-grant except a solo owner | Onkar |
| S-D-037 | Consent-only link after a withdrawal | Founders (Q7 = 7B), flow Sign-off |
| S-D-038 | Warning before sending the same screener again within 14 days | Sign-off |
| S-D-039 | Provider-shared report: advice, plain score summary, resources; year of birth check | Founders (F2 follow-up), checks Sign-off |
| S-D-040 | Next.js 16.4.5, same release as the CRM; production audit 0 | Onkar |
| S-D-041 | DASS-21 fully removed (0 rows on production and staging) | Founders |

## 2. Before merge and deploy

Nothing here is optional for the first deploy. Work through it in order.

| # | Point | Source | Owner |
|---|---|---|---|
| 1 | Set `SCREENER_CLIENT_IP_HEADER=X-Real-IP` on Railway | P-04, S-D-018 | Onkar |
| 2 | Before migrating, check the target database: `alembic current` must show a revision from `dev`, and `\dt` and `\dT` must match it. A stale revision stamp on an empty database made a local upgrade fail on 22 Oct. Production needs no manual run: the Railway backend service runs `alembic upgrade head` as its pre-deploy command, so migrations run on every deploy (Onkar checked Settings > Deploy on 10 Nov 2026). For a local database, run `alembic upgrade head`; it must end at the single head of the merged branch (row 4). | PR #33 | Onkar |
| 3 | Create the Vercel project for `frontend/psychosocial` and add its origin to `CORS_ORIGINS` | P-01, P-11 | Onkar |
| 4 | Re-check the merge with the latest `dev`: the same 10 pre-existing failures and a single Alembic head. Once `release/crm-oct` reaches `dev`, merging `dev` into PR #33 gives two heads, `f2b6c8d0a134` (CRM) and `b8d4f0c6e3a1` (Tool 03), and `alembic upgrade head` fails with multiple heads, including in the Railway pre-deploy. Add a merge revision with both as `down_revision` in the same change. Expect one conflict, in the imports of `backend/app/api/v1/users.py` (trial merge of `release/crm-oct` 68adf0d on 10 Nov): keep both lines, `from app.screening.access import check_clinical_grant` and `from app.services.audit import log_event_safely`. | PR #33 | Us |
| 5 | Install `psycho-social-screening` for the pilot clinic only | S-D-012 | Onkar |
| 6 | Done 7 Nov: consent text approved for the pilot (6B). The DPDP legal check is due before a wider launch | F6, S-D-016, P-15 | Founders |
| 7 | Done 7 Nov: F1 = 1A | F1, S-D-005 | Founders |
| 8 | Onkar signs off the "Sign-off" rows in section 1 | P-07 | Onkar |
| 9 | Done 7 Nov (8B): our team creates staff logins for a screening-only clinic | Q8, S-L-010 | Founders |
| 10 | Run `npm audit --omit=dev` in `frontend/psychosocial` on the day of the merge: it must show 0 findings. Advisories for `next` changed twice in two weeks (S-D-030). Never `npm audit fix --force`. | S-D-030 | Us |
| 11 | Compare thresholds with `AV_Suite_Clinical_Reference_v1.xlsx` once uploaded; published norms win | P-05, S-L-003 | Onkar, then us |
| 12 | The exercise library and the posture tool still run `next` 16.2.4, and the backend `requirements.txt` still has Pillow 10.4.0, pillow-heif 0.18.0 and protobuf 4.25.9. CRM and Tool 03 are on `next` 16.4.5. Not a blocker for Tool 03, but it should not wait for it. | P-14 | Onkar to assign |
| 13 | Done 8 Nov: results access only for treating providers (S-D-036) | S-L-008, S-D-016 | Onkar |

## 3. After deploy, during the pilot

Look at these with real use, not before.

| # | Point | Source |
|---|---|---|
| 1 | Check that the screener rate limiter sees real client IPs on Railway (not the proxy's), by reading the request logs after a few patient sessions | S-D-018, P-04 |
| 2 | Check how long Railway and Vercel keep request logs, since link tokens appear in URLs | S-L-004 |
| 3 | Do providers open the app often enough to see Priority review and due screeners? The 4B email is next | S-L-014, S-L-020, P-16 |
| 4 | Is the "Just once" wording clear when a screener already repeats? | S-L-016 |
| 5 | Statistics: with real volumes, is a minimum cell of 5 enough, and does the whole-group-in-one-band case happen? | S-D-028, S-L-017 |
| 6 | Do admins use Sent links to chase patients who have not answered? | S-D-032 |
| 7 | Patients in the CRM recycle bin cannot have their screening data deleted | S-L-011 |
| 8 | Audit events stay after a deletion; confirm this with the DPDP legal review | S-L-012, F6 |
| 9 | PDF and CSV file names are built in the browser; expose Content-Disposition when the CRM Project next changes CORS | S-L-013 |
| 10 | Do patients who withdrew come back when asked, and do providers ask only when the patient said so? | S-D-037 |
| 11 | Is the 14-day warning overridden often? If yes, the window or the wording needs a look | S-D-038 |
| 12 | Do providers share reports, which resources do they pick, and do patients open them? Opens are counted per share | S-D-039 |
| 13 | CRM permission grid lacks the six screening keys, and a failed permissions load in the CRM lets Save wipe all of a user's overrides | P-08 |

## 4. Before scale (more clinics, more replicas, more data)

Fine at pilot size. Each one needs work before Tool 03 runs at scale.

| # | Point | Source |
|---|---|---|
| 1 | The rate limiter is per process; with more than one replica, move the counters to a shared store (Redis or Postgres) | S-L-001 |
| 2 | Column-level encryption needs a key-management decision; today it is disk encryption plus HTTPS | S-L-002 |
| 3 | Statistics are counted in Python per request; move to SQL GROUP BY with an index on `(clinic_id, status, completed_at)` | S-L-018 |
| 4 | The Due list and patient schedules are evaluated per request; measure the query cost with real numbers of schedules | S-D-026 |
| 5 | The PDF renders in a worker thread inside the API process; with heavy use, move rendering to a queue or a separate worker | S-D-025 |
| 6 | Shared `get_client_ip()` used by public booking trusts spoofable headers (CRM Project) | P-10 |
| 7 | Staff accounts for screening-only clinics without the CRM | S-L-010 |
| 8 | Clinic-editable referral thresholds, if the founders allow them | P-13, S-L-015 |
| 9 | The 10 pre-existing backend failures and the enum drift on `dev` (CRM Project) | P-09 |
