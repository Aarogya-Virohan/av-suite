# Exercise Library: Decisions and Known Limitations

Decisions and limitations for `frontend/exercise-library` and the prescription backend (exercises, prescriptions, prescription PDF). Kept apart from `docs/crm/Decisions.md` so the two products never clash on numbering or merges. IDs here: `EL-D-NNN` and `EL-L-NN`.

Earlier history in `docs/crm/Decisions.md`: D-021 (Exercise Library redesign and prescription PDF rebuild, 20 Oct 2026) and limitations L-34 to L-38.

---

## [EL-D-001] Founders' feedback, batch 1: head-to-toe library, dropdown filter, paging, stepper, quick picks, editable guidance

- **Date**: 2026-10-24
- **Context**: Founders' feedback of 23 Oct 2026 on the live Exercise Library: order the library head to toe by joints; replace the body part chips with a dropdown because there will be 30+ categories; bring back up/down buttons for sets, reps and hold alongside typing; let therapists tap to choose note phrases that grow over time with what they write; add more red flags. The library is expected to grow to a few thousand exercises.
- **Found while checking the code**: `GET /exercises` had no `ORDER BY`, so offset paging could repeat or skip rows; the app loaded at most 100 exercises and built the body part list from that first page only (L-35); the redesign of 20 Oct had replaced the number inputs with text inputs, which removed the up/down arrows.
- **Decision**:
  - Backend: one head-to-toe list (`app/services/body_regions.py`) orders the exercise list (region, body part, title, id: a total order, so paging is stable) and the new `GET /exercises/body-parts` (every visible body part with its count, empty body part counted as "Other", "Other" last). Filtering by "Other" now also returns exercises without a body part.
  - Backend: new `GET /prescriptions/note-suggestions` returns phrases from this clinic's own exercise notes (split at commas, semicolons, line breaks) and patient guidance (split into sentences), most used first. OWN scope sees only the user's own prescriptions. Nothing is invented (D-008).
  - Frontend: body part dropdown (searchable, multi-select, counts, head-to-toe, picked parts as removable pills, instant filtering); pages of 30 loaded on scroll with a "Load more" fallback; header shows the full total; up/down buttons on sets, reps and hold, typing and arrow keys still work; tap-to-add note chips under each exercise; "Guidance for the patient" is now an editable field (starts with the text every prescription had so far) with its own quick picks, saved in `physio_notes` and printed on the PDF; clearing it leaves the box out of the PDF.
- **Our call, founders can change**: the exact head-to-toe sequence (head, neck, shoulder, arm to hand, upper back, chest, spine, core, lower back, pelvis, hip, glutes, thigh, knee, leg, calf, ankle, foot, full body, then unknown names A to Z, then Other). Red flags: no list is shipped; clinics build their own through the quick picks until the founders give a reviewed list (EL-L-03).
- **API**: additive only. Existing requests and responses unchanged except the list order of `GET /exercises`, which was undefined before.
- **Verified**: backend `pytest` on a fresh Postgres: base dev 64be1e9 309 pass / 10 known environment failures; this branch 314 pass / the same 10 (5 new tests: head-to-toe ranks, phrase ranking, stable paging, body parts with clinic isolation and "Other", suggestions with clinic isolation and OWN scope). Frontend `tsc`, `eslint` and `next build` clean. Playwright on the production build at 1440 and 390 px against a local backend with 55 exercises: 55/55 loaded by scrolling with no duplicates and the same order as the API, dropdown order equal to the API, multi-select and "Other" counts correct, stepper, chips, guidance, save, PDF text, reopen and clear; no page errors and no failed calls.
- **Affected Files**: `backend/app/services/body_regions.py`, `backend/app/repositories/exercise.py`, `backend/app/api/v1/exercises.py`, `backend/app/services/prescription_suggestions.py`, `backend/app/api/v1/prescriptions.py`, `backend/tests/test_exercise_library_ux.py`, `frontend/exercise-library/src/**`

---

## [EL-D-002] Founders' feedback, batch 2: prescription PDF letterhead, co-branding and therapist name

- **Date**: 2026-10-24
- **Context**: Founders' feedback of 23 Oct 2026 on the prescription PDF: change "Physical Therapy & Rehabilitation" to "Exercise Prescription Tool"; our single logo top-left on every report; use the space where "Admin2 User" shows for the clinic's branding, and keep only our branding when the clinic is not onboarded; clinics have no digital signature, so remove the signature section and show the treating therapist; the date belongs at the top.
- **Found while checking the code**: "Admin2 User" is the test account's real name, printed as "Prescribed by". The CRM settings page saves the clinic logo in `clinics.branding_logo_url` as a data URI of any `image/*` file up to 200 KB, and the settings API accepts any string, so the value can also be SVG, a remote URL or not an image at all. On 24 Oct both production clinics had no logo stored. The letterhead band was 100% wide plus 28 mm of padding, so its right edge ran off the page (hidden before because the right column was short).
- **Decision**:
  - New shared letterhead `backend/app/services/report_letterhead.py`: Aarogya Virohan white wordmark top-left on every page with the subtitle "Exercise Prescription Tool"; the clinic name on the right with the clinic logo on a white tile next to it. Other reports can adopt it in their own work; the posture module is not changed.
  - Clinic logo: every value is decoded and re-encoded as a PNG of at most 400 px with Pillow before it reaches the PDF. PNG, JPEG, WebP and GIF data URIs are accepted; an https URL is downloaded with the exercise image rules (public hosts only, 6 s timeout, 8 MB cap). SVG, plain http, relative paths and anything unreadable are dropped, and the clinic name is shown without a logo.
  - No clinic on the prescription: the right side stays empty (Aarogya Virohan only). A clinic without a usable logo still shows its name, because the patient needs to know which clinic prescribed.
  - "Selectable" branding is automatic: the clinic logo shows when one is stored. No per-PDF toggle unless the founders ask for one.
  - Signature and date lines removed. "Treating therapist: <name>" is printed under the safety note (the prescriber). The date stays in the patient box at the top, in IST.
  - Letterhead uses `box-sizing: border-box`, so the right side sits inside the page margin.
- **API and data**: no change. No migration.
- **Verified**: backend `pytest` on a fresh Postgres: base `release/el-oct` 010bd96 314 pass / 10 known environment failures; this branch 325 pass / the same 10 (11 new tests: wording present and absent, AV-only, logo used, four raster formats re-encoded, twelve bad values dropped, remote URL through the fetcher, private host and size cap blocked, and a PDF generated through the API with a logo stored on the clinic in the DB). A mutation that allowed plain http logos made a test fail. Real PDFs rasterised and every page checked: 2-page prescription with a WebP logo and a long clinic name, AV-only, and an SVG logo falling back to the name.
- **Not verified**: live rendering on Railway (checked after the round reaches dev). Exercise images show "Image not available" locally because the container cannot reach Blogger.
- **Affected Files**: `backend/app/services/report_letterhead.py`, `backend/app/services/prescription_pdf.py`, `backend/app/services/prescription_service.py`, `backend/tests/test_prescription_pdf.py`

---

## [EL-D-003] Exercise media, batch 3: picture and demo video read apart, no migration yet

- **Date**: 2026-10-24
- **Context**: `exercises.video_url` holds every media link (EL-L-05). The founders want personalised exercise photos from two angles (feedback item 2, question Q2 still open) and the library will grow to a few thousand exercises from the image pipeline.
- **Found while checking**: production data on 24 Oct: 12 global exercises with Blogger picture links (no file extension), 8 clinic exercises with video file links, 1 empty; no relative names such as `hamstring.mp4` remain. The library card put video links into an `<img>`, so the 8 clinic videos never showed anywhere. The prescription PDF downloaded every video link (up to 8 MB or the 6 s timeout) only to fail reading it as a picture. The open CDSS branch adds four migrations chained from `a8c4e2f1d903`, the same head a new migration here would use.
- **Decision**:
  - No migration in this batch. The media model depends on the founders' answer to Q2 (likely a media table with kind and angle, not one more column), so a column now would mean a second migration and a second data move. It also avoids two alembic heads while the CDSS branch is open.
  - New `backend/app/services/exercise_media.py` splits the stored link when it is read: a video is an https link whose path ends in a video extension (.mp4, .mov, .m4v, .webm, .m3u8, .ogv) or that points to YouTube or Vimeo; any other https link is a picture; anything that is not an absolute https link is neither.
  - API: `ExerciseRead` gains read-only `image_url` and `demo_video_url`. `video_url` is unchanged in requests, responses and the database, so existing clients keep working. Values sent for the new fields on create or update are ignored.
  - Prescription PDF fetches only `image_url`; video links are never downloaded.
  - Library card: picture from `image_url`; an exercise with only a video shows a "Watch video" tile that opens the video in a new tab (`noopener noreferrer`). This is a new visible control; the card looked the same as "no image" before.
- **Later, with the founders' answer**: a proper media model (picture, video, clinic photos from two angles, consent where a patient appears) in its own migration, chained after whichever head `dev` has then.
- **Verified**: backend `pytest` on a fresh Postgres: base `release/el-oct` a9c1483 325 pass / 10 known environment failures; this branch 349 pass / the same 10 (24 new: 21 split cases, API fields and unchanged `video_url` and DB value, create ignores the computed fields, PDF asks only for the picture link). Using `video_url` for the PDF again made the PDF test fail. Frontend `tsc`, `eslint`, `next build` clean. Playwright on the production build at 1440 and 390 px against a local backend: picture card uses `image_url`, video card shows the tile with the right link, a relative name shows the no-image icon, the tile opens a new tab; no page errors, no failed calls.
- **Not verified**: live. Whether the 12 Blogger and 8 video links in production all start with https (http links are now shown as neither).
- **Affected Files**: `backend/app/services/exercise_media.py`, `backend/app/schemas/exercise.py`, `backend/app/services/prescription_service.py`, `backend/tests/test_exercise_media.py`, `frontend/exercise-library/src/lib/api.ts`, `frontend/exercise-library/src/components/library/ExerciseCard.tsx`

---

## [EL-D-004] Clinic photos of an exercise, front and side

- **Date**: 2026-10-27
- **Context**: Founders' feedback item 2 (23 Oct 2026): admin or therapist can take a picture of an exercise from two angles to personalise it. Answer to question 2 (27 Oct): option A, the clinic adds its own photos of the exercise and only that clinic sees them. Photos of patients are out of scope.
- **Decision**:
  - New table `exercise_photos` (migration `c1e5f7a9b3d2`): clinic, exercise, angle (`front` or `side`), storage key, size, uploader. One photo per clinic, exercise and angle. Works for global exercises too; the photo belongs to the clinic, not to the exercise.
  - API: `PUT` and `DELETE /exercises/{id}/photos/{angle}` need `exercises.edit` (admins by default; a therapist only when the admin grants it, no role template changed). `GET /exercises/{id}/photos/{angle}` needs `exercises.view` and returns the JPEG for the caller's clinic only (`Cache-Control: private`). The list and detail responses carry `photos` (angle, size, `updated_at`) for the caller's clinic.
  - Every upload is decoded and re-encoded as JPEG with Pillow: EXIF data (GPS, camera, time) is dropped, the long side is capped at 1600 px, only JPG, PNG and WebP of at least 200 px are accepted, 10 MB at most.
  - Files go to the private bucket under `exercise-photos/<clinic>/<exercise>/<angle>-<random>.jpg`. No silent local fallback (Railway's disk is wiped on deploy): when storage is down the upload returns 503. A replaced or removed photo's file is deleted from the bucket (new `delete_file` in the shared `app/core/storage.py`, additive only). `EXERCISE_PHOTOS_LOCAL_DIR` is for local runs and must not be set on Railway.
  - Library: the card shows the clinic's front photo before the library picture, with a "Clinic photo(s)" tag; users with `exercises.edit` get a camera button that opens front and side slots (add, replace, remove; on phones the file picker offers the camera). The dialog says "Use photos of the exercise only. Do not upload photos of patients."
  - PDF: the clinic's photos replace the library picture (two side by side when both angles exist); the library picture is then not downloaded.
- **Migration order**: the open CDSS branch also chains from `a8c4e2f1d903`. Whichever of the two reaches dev second points its first migration's `down_revision` at the other's last revision and is tested again (noted in the migration file).
- **Verified**: backend `pytest` on a fresh Postgres: base `release/el-oct` 934a2b9 349 pass / 10 known environment failures; this branch 361 pass / the same 10 (12 new: EXIF removed and size capped, PNG with transparency, bad, tiny, GIF and oversize files refused, upload, view, list, replace (old file removed), delete, other clinic sees nothing and cannot delete, no photo on another clinic's own exercise, therapist with view only can see but not add, with `exercises.edit` can add, no storage gives 503 and saves nothing, bucket key and delete on replace, PDF uses both photos and skips the library picture). Mutations: dropping the clinic filter and writing EXIF back each made a test fail. Migration: upgrade, downgrade, upgrade on a fresh database; `alembic check` shows no difference for `exercise_photos` (two enum differences on `clinics.type` and `memberships.role` exist on the base too). Frontend `tsc`, `eslint`, `next build` clean. Playwright on the production build at 1440 and 390 px: camera button for the admin, bad file shows the error, front and side upload, remove, Escape closes, card shows the clinic photo after a reload, a therapist with view only sees the photo and no camera button; no page errors. Real PDF rasterised: two photos side by side, one photo, library picture.
- **Not verified**: live upload to the Supabase bucket (tested with a fake bucket and local disk); phone camera capture on a real device.
- **Affected Files**: `backend/alembic/versions/c1e5f7a9b3d2_exercise_photos.py`, `backend/app/models/exercise_photo.py`, `backend/app/models/__init__.py`, `backend/app/services/exercise_photos.py`, `backend/app/core/storage.py`, `backend/app/api/v1/exercises.py`, `backend/app/schemas/exercise.py`, `backend/app/services/prescription_service.py`, `backend/app/services/prescription_pdf.py`, `backend/tests/test_exercise_photos.py`, `frontend/exercise-library/src/**`

---

## [EL-D-005] Exercise categories: tag groups, filter panel and counts

- **Date**: 2026-10-27
- **Context**: Founders' feedback item 1 (23 Oct 2026) asked for 30+ categories. Answer to question 1 (27 Oct): use the same filter groups and category names as the reference platform the team uses, so we have the same number of categories; our exercise text and images are our own. The reference platform does not have one category list: every exercise carries tags from several groups and each group is a filter. The names were noted by hand from its filter panel (no data taken from it).
- **Decision**:
  - 11 groups, 222 values: Joint/Region 25, Position 11, Movement 22, Equipment 73, Difficulty 3, Specialty 18, Objective 43, Condition 12, Property of water 8, Assistance 2, Age group 5. The list lives in `app/services/exercise_categories.py`. Joint/Region runs head to toe, Difficulty from easy to hard, "No equipment" first, the rest alphabetical.
  - Objective completed on 30 Oct from a search for every letter a to z in the reference panel: 6 values added (BRRM (modified), Postural drainage, Swallowing, Taping, Tonal management, Traction). The seed migration has not reached production, so its frozen copy was updated in place.
  - Tables `exercise_categories` (group, name, order, active) and `exercise_category_links` (exercise, category), migration `d2f6a8c0e4b1` chained after `c1e5f7a9b3d2`. The migration seeds the list from its own frozen copy; a test checks the copy matches the module. Every category id is a uuid5 of group and name in a fixed namespace, so ids are the same on every database and tags can be written by id.
  - API: `GET /exercises/categories` returns the groups in panel order with each value's count over the exercises the clinic can see (its own and global). `GET /exercises?category=<id>` (repeat or comma separated): any value inside a group matches, every group must match. `POST` and `PUT /exercises` take `category_ids`: omitted keeps, a list replaces, an empty list clears; an unknown or inactive id gives 422 and nothing is saved. List, detail, create and update return each exercise's `categories`.
  - Library: the body part dropdown is replaced by a Filters panel (behaviour change): every group with counts, search inside groups longer than 6, show all, values with no exercises shown in grey, ticks apply straight away, ticked values stay as removable pills under the search with Clear all. Cards show the Joint/Region categories and fall back to the old body part.
  - `body_part` stays: the list order and `GET /exercises/body-parts` still use it, and older clients keep working.
- **Verified**: backend `pytest` on a fresh Postgres: base `feat/el-photos` 758bb51 361 pass / 10 known environment failures; this branch 368 pass / the same 10 (7 new: list matches the migration, list shape and fixed ids, groups and clinic-scoped counts, OR inside a group and AND across groups with search, bad and unknown ids refused, create and update set, keep, replace and clear, unknown or inactive ids save nothing and inactive values are hidden). Mutations: OR across groups, counts not limited to the clinic, and no id check each made a test fail. Migration: upgrade, downgrade, upgrade on a fresh database, 216 rows; `alembic check` shows only the two enum differences that exist on the base too. Frontend `tsc`, `eslint`, `next build` clean. Playwright on the production build at 1440 and 390 px against the 21 exercises of production (13 global from the seed migration, 4 per clinic) with draft tags: 17 visible, Cervical 6, Cervical and Retraction 2, Cervical or Shoulder 10, Clear all back to 17, Equipment shows all 73, Escape closes; no page errors, no failed calls.
- **Not verified**: live. The draft tags used in the local test are not in the repo and are not clinical decisions.
- **Affected Files**: `backend/alembic/versions/d2f6a8c0e4b1_exercise_categories.py`, `backend/app/models/exercise_category.py`, `backend/app/models/__init__.py`, `backend/app/services/exercise_categories.py`, `backend/app/services/exercise_category_service.py`, `backend/app/services/exercise_service.py`, `backend/app/repositories/exercise.py`, `backend/app/schemas/exercise.py`, `backend/app/api/v1/exercises.py`, `backend/tests/test_exercise_categories.py`, `frontend/exercise-library/src/**`

---

## [EL-D-006] Bigger exercise pictures in the library and on the prescription PDF

- **Date**: 2026-10-27
- **Context**: Onkar, 27 Oct, after the batch 1 to 3 release went live: the picture on the PDF the patient gets is too small to follow, and in the library it cannot be opened large. The new exercise pictures are wide (three numbered steps in one image).
- **Decision**:
  - PDF: each exercise card shows its number, name and body part, then the picture across the card (up to 60 mm high, about 85 mm wide for the current pictures; it was 40 x 32 mm beside the text), then the dose, steps and note. Two exercises fit on a page. Pictures are embedded at up to 1400 px (was 560) so they stay sharp.
  - Library: bigger thumbnail; clicking it opens the picture full size in a viewer (Escape, the close button or a click outside closes it).
  - No API or database change. Built on dev 60a0219, separate from `feat/el-photos` and `feat/el-categories` (those also change the card and the PDF and will need this merged in).
- **Verified**: pytest on dev 60a0219 369 pass / 10 known environment failures; this branch 370 / the same 10 (1 new test: picture above the dose, 60 mm, 1400 px; putting 560 px back makes it fail). Real PDFs rendered with three of the new pictures: 3 exercises on 2 pages, 6 on 3, every page looked at. Exercise Library `tsc`, `eslint`, `next build` clean; Playwright at 1440 and 390 px: viewer opens, picture 1024 x 721 on desktop and full width on a phone, Escape and outside click close it, no page errors.
- **Live**: since 27 Oct 2026 (dev 0c5212d).
- **Merged with EL-D-004** (29 Oct, `release/el-nov`): clinic photos use this layout. One photo sits across the card like a library picture; two photos sit side by side in the same area, each up to half the width and 60 mm high. In the library the clinic photo opens in the same full-size viewer.
- **Affected Files**: `backend/app/services/prescription_pdf.py`, `backend/tests/test_prescription_pdf.py`, `frontend/exercise-library/src/components/library/ExerciseCard.tsx`, `frontend/exercise-library/src/components/library/ImageViewer.tsx`

---

## [EL-D-007] Import of the AV exercise master list

- **Date**: 2026-10-30
- **Context**: Onkar, 30 Oct: every exercise of the AV master sheet (1507 rows, AV-EX-0001 to AV-EX-1500 plus 7 rows with another id format) goes into the library, with no duplicates. Images follow later with the image pipeline.
- **Decision**:
  - Migration `f4a9c2e7b1d3` (after `d2f6a8c0e4b1`) adds 1442 global exercises: id `md5('AV-EX-xxxx')::uuid`, title from the sheet, `body_part` from the sheet category, description empty (the sheet holds image prompts, not patient instructions), `is_free` true, no picture.
  - Not inserted (65 rows): 17 already in the library (5 renamed originals and 12 added on 27 Oct); 20 that repeat another sheet row under a reworded name (for example "Wall angel" and "Wall angels", "Supported mini squat" and "Mini squat (supported)"), keeping the name that fits the `<exercise> (<variant>)` pattern; 14 "(supported)" copies of exercises that are already supported; 7 rows without an AV-EX id (left out until they get one); 7 that are the same as an original exercise.
  - Those 7 originals are renamed to the sheet name instead of getting a second row, so saved prescriptions keep their exercise: CHIN TUCKS to Chin tuck, PENDULUM EXERCISE to Pendulum, the two cervical isometrics to Cervical flexion isometric and Cervical extension isometric, GLUTE SQUEEZE to Glute set, SCAPULAR SQUEEZES to Scapular retraction, WALL SLIDES to Wall angels (its description is a wall angel).
  - The insert skips any title that a global exercise already has (case and spaces ignored), and ids that exist, so a second run adds nothing. Downgrade removes only imported rows that no prescription or clinic photo uses.
- **Verified**: 11 parametrized checks on the frozen list (sheet numbers, id format and uniqueness, titles unique as written and with word order, plurals and punctuation ignored, no clash with the original or production titles, renames point at the right seed rows, column lengths, body part order, counts); adding a repeated or existing exercise to the list makes them fail. On a copy of production's exercise rows (25 global): 1467 after upgrade, no repeated title; downgrade with one imported exercise used in a prescription keeps that one (26); upgrade again 1467; a second run on an imported database adds nothing. Fresh database: 1455. Full pytest 400 pass / the same 10 known failures. Library on the production build at 1440 and 390 px: 1455 exercises, search "squat" 39, no page errors or failed calls.
- **Not verified**: live.
- **Affected Files**: `backend/alembic/versions/f4a9c2e7b1d3_import_av_exercise_master_list.py`, `backend/tests/test_exercise_master_import.py`

---

## [EL-D-008] Global exercises read-only for clinics; categories set from the card; titles as written

- **Date**: 2026-10-30
- **Context**: With 1455 shared exercises (EL-D-007), any clinic with `exercises.edit` could rename, re-tag or delete an exercise every clinic sees (EL-L-12). There was also no screen to set categories (EL-L-10). Onkar chose option A on 30 Oct.
- **Decision**:
  - `PUT` and `DELETE /exercises/{id}` on a global exercise give 403 ("part of the AV library") and change nothing. Clinics change only their own exercises. Clinic photos of a global exercise stay allowed (EL-D-004). Global exercises change only through migrations or SQL until an AV staff role exists.
  - Library card: a Categories button (users with `exercises.edit`, own exercises only) opens a dialog with every category group (same boxes as the filter panel) and saves with `category_ids`. Filter counts refresh after a save. In both the dialog and the filter panel a ticked value always shows, also when its group is collapsed.
  - Titles show as written, so "ROM" stays "ROM". Titles mostly in capitals (the older "CHIN TUCKS" style) show in sentence case. Same rule in the library (`lib/displayTitle.ts`) and on the PDF (`display_title`).
- **Verified**: 7 new tests (title, categories, clearing and both on a global give 403 with title and links unchanged; delete of a global gives 403 and the row stays; own exercise changes and deletes; another clinic's exercise stays 404); without the guard 5 fail. 7 title cases, same output from the TypeScript and Python versions. Full pytest 414 pass / the same 10 known failures. `tsc`, `eslint`, `next build` clean. Live API locally: PUT and DELETE on "Chin tuck" give 403, title unchanged. Playwright at 1440 and 390 px: Categories button on the clinic's own exercise only, Knee and Standing saved (card shows Knee, counts 1), dialog reopens with both ticked and visible, clearing works, no page errors.
- **Not verified**: live.
- **Affected Files**: `backend/app/services/exercise_service.py`, `backend/app/api/v1/exercises.py`, `backend/app/services/prescription_pdf.py`, `backend/tests/test_global_exercise_read_only.py`, `backend/tests/test_prescription_pdf.py`, `frontend/exercise-library/src/components/library/CategoryEditDialog.tsx`, `CategoryFilter.tsx`, `ExerciseCard.tsx`, `ExerciseList.tsx`, `ImageViewer.tsx`, `PhotoDialog.tsx`, `components/prescription/ExerciseRow.tsx`, `src/app/page.tsx`, `src/lib/api.ts`, `src/lib/displayTitle.ts`, `src/types/exercise.ts`

---

## [EL-D-009] Exercise templates, minimal version (clinic templates that fill a prescription)

- **Date**: 2026-10-30
- **Context**: Founders asked EL-7 (is a template per exercise or a generic program?) and EL-8 (whose branding?). The reference platform's templates are generic programs (name, description, several exercises). Onkar decided on 30 Oct: clinic templates first, a template only pre-fills a prescription, and a minimal version goes in this release.
- **Decision**:
  - New tables `exercise_templates` (clinic_id, name, description, created_by) and `exercise_template_items` (exercise, position, sets, reps, hold, frequency, note; one row per exercise). Migration `a3d8f1c5e7b2` on `f4a9c2e7b1d3`.
  - `clinic_id` NULL is kept for AV templates shared with every clinic, the same rule as global exercises. They are listed after the clinic's own and are read-only (403). None exist yet; adding them later is data only.
  - API `/exercise-templates`: list, get (needs `exercises.view`), create, replace, delete (need `prescriptions.create`, so no new capability and no role template change). Every exercise must be the clinic's own or global, else 422 and nothing is saved. Same dose bounds as prescriptions, at most 50 exercises, no repeats.
  - Builder: a Templates block under the patient. "Save as template" stores the exercises on screen with their dose, never patient details. "Use" fills a NEW prescription (asks first if there are unsaved exercises, never overwrites a saved one); the physio changes the dose and saves as usual. Own templates can be deleted.
  - Branding (EL-8): a template has none. The PDF is always made from the saved prescription, with the letterhead of EL-D-002.
  - Deleting an exercise drops it from templates (cascade); using a template then reports how many are missing.
- **Verified**: 13 new tests (create, list, get keep order and dose with categories; replace and delete; another clinic gets 404 on all four calls; another clinic's or unknown exercise gives 422 and saves nothing; 6 bad inputs give 422; AV template listed after own and read-only; deleted exercise drops out; migration chain). Migration up, down one, up again on an empty database: one head `a3d8f1c5e7b2`. Full pytest 427 pass / the same 10 known failures. `tsc` and `eslint` clean.
- **Not verified**: the builder in a browser; live.
- **Affected Files**: `backend/app/models/exercise_template.py`, `backend/app/models/__init__.py`, `backend/app/schemas/exercise_template.py`, `backend/app/services/exercise_template_service.py`, `backend/app/api/v1/exercise_templates.py`, `backend/app/api/v1/router.py`, `backend/alembic/versions/a3d8f1c5e7b2_exercise_templates.py`, `backend/tests/test_exercise_templates.py`, `frontend/exercise-library/src/components/prescription/TemplatesPanel.tsx`, `PrescriptionBuilder.tsx`, `src/lib/api.ts`

---

## [EL-D-010] Exercise Library on Next.js 16.4.6 for the security advisories

- **Date**: 2026-11-10
- **Context**: `npm audit --omit=dev` in `frontend/exercise-library` reported 6 advisories: `next` 16.2.4 (critical), `postcss`, `sharp`, `nanoid`, `source-map-js` (high) and `baseline-browser-mapping` (moderate). The CRM moved to 16.4.5 (D-031) and the Posture tool to 16.4.6 (PR #52, already on `dev`).
- **Decision**:
  - `next` and `eslint-config-next` 16.2.4 to 16.4.6 (exact pins, same as Posture on `dev`), then `npm audit fix` inside the existing ranges. Resolved: `postcss` 8.5.23, `sharp` 0.35.5, `nanoid` 3.3.20, `source-map-js` 1.2.2, `baseline-browser-mapping` 2.11.35. `npm audit --omit=dev` now reports 0.
  - No code change. `next.config.ts` is empty and the app uses no `next/image` and no middleware, so the 16.3 and 16.4 changes in those areas do not apply.
  - ESLint with the new config reports one warning (not an error) for `window.location.assign("/login?expired=1")` in `src/lib/api.ts`. Left as it is: a full page load on session expiry is intended.
- **Verified**: `npm ci` (Node 22, npm 10), `tsc`, `eslint` (0 errors), `next build` on 16.4.6. Production build against a local backend on `release/el-nov` (fresh database, migrations to `a3d8f1c5e7b2`) at 1440 and 390 px: login, library loads all 1455 exercises, search "squat" filters the list; page width equals the viewport, no page errors, no failed calls. The test clinic was given the exercise-library and exercise-prescription products by hand (a new clinic has only CRM, see L-30 in the CRM decisions).
- **Not verified**: prescription PDF (made by the backend, not changed here); live.
- **Affected Files**: `frontend/exercise-library/package.json`, `frontend/exercise-library/package-lock.json`

---

## [EL-D-011] Merge dev into release/el-nov with one Alembic merge revision

- **Date**: 2026-11-12
- **Context**: The October CRM round reached `dev` (production) on 11 Nov with migration `f2b6c8d0a134`. `release/el-nov` has its own head `a3d8f1c5e7b2` (exercise templates). Rule of 10 Nov: each later branch merges `dev` and adds one merge revision in the same change, so the two heads never reach production apart.
- **Decision**:
  - Merge `dev` into `release/el-nov` (no file conflicts: the two sides changed no file in common since `a61aa1e`).
  - Merge revision `81ebc274f369` with parents `a3d8f1c5e7b2` and `f2b6c8d0a134`; no schema change.
  - `backend/tests/test_alembic_single_head.py` fails if the chain has more than one head or if either parent drops out.
  - The merge brings `.github/workflows/ci.yml` to this branch, so pull requests into it now run CI (closes EL-L-16).
- **Verified**: fresh database (PostgreSQL 16 and 17.11) and the production schema-only dump of 11 Nov on 17.11 (upgraded to `f2b6c8d0a134` with `dev` code first, as production did): upgrade, one step down, upgrade. The schema is the same before and after, and the production path gives the same schema as a fresh database (columns, constraints, indexes, enums, RLS). Full pytest on PostgreSQL 16: 494 passed and the 10 known failures; `dev` 435 passed and the same 10.
  - `alembic downgrade -1` from a merge revision stops with "Ambiguous walk". One step down is `alembic downgrade a3d8f1c5e7b2`: it removes only the merge row and leaves both parents in `alembic_version`, no schema change.
- **Affected Files**: `backend/alembic/versions/81ebc274f369_merge_el_nov_and_dev_heads.py`, `backend/tests/test_alembic_single_head.py`

---

## [EL-D-012] Library structure: 9 domains and 51 categories as two tag groups; bank import

- **Date**: 2026-11-20
- **Context**: Shivank sir's exercise bank workbook (1,656 rows, sheet "Final Categories") sets 9 domains and 51 categories; his decisions are final (Onkar 19 Nov). Plan: CRM project `claude/ref/el-content-plan.md` v3. The v2 merge sheet had 6 known bugs (SAME collapse, default equipment, cross-region matches, eponyms, clean-up, category).
- **Decision**:
  - Domain and Category are two more groups in `exercise_categories` (`group_key` "domain", "category"; ids uuid5 like EL-D-005), shown first in the filter panel. No new table. `app/services/exercise_structure.py` holds the list and each category's domain.
  - Matcher v4 (prod export 20 Nov vs bank): one-to-one SAME, default-equipment normalisation, body-region hard filter, opposite-movement check, synonym and eponym pass. Result: 252 SAME (on 252 prod rows), 188 VARIANT, 260 REVIEW (near name, all added), 956 NEW; 1,404 new global exercises, total 2,871. Review list (78 rows) and rule-set categories go to Onkar for a spot check.
  - New rows: fixed ids uuid5(BANK_NS, bank Exercise ID), visible, title = the bank's patient-friendly name, `bank_key` = bank ID; matched prod rows get `bank_key` too. Existing rows are never deleted or renamed; the 600 "(supported)" rows stay (C11).
  - Every global exercise gets one domain and one category (bank category for SAME rows, the base row's for "(seated)"/"(supported)" copies, nearest bank row, else rule plus a hand check).
  - The Category list in the panel follows the picked domains (cheap: `parent_id` on category values, filtered in the browser).
- **Migration**: `e7c3a9f1b5d2` (after `6ab832834814`), data frozen in `backend/alembic/data/el_structure_20nov.py`. Downgrade: `alembic downgrade 6ab832834814` removes the two groups, the new rows no Rx / template / clinic photo uses, and the columns.
- **Affected Files**: `backend/alembic/versions/e7c3a9f1b5d2_*.py`, `backend/alembic/data/el_structure_20nov.py`, `backend/app/services/exercise_structure.py`, `exercise_categories.py`, `exercise_category_service.py`, `frontend/exercise-library/src/components/library/CategoryFilter.tsx`

---

## [EL-D-013] Rx mode: PATIENT, CAREGIVER, BLOCKED

- **Date**: 2026-11-20
- **Context**: Plan change C1. Therapist-applied techniques and supervised in-clinic items must never go on a home prescription; caregiver items need a label.
- **Decision**:
  - `exercises.rx_mode`: BLOCKED for bank rows "Therapist-applied" (188) and "Patient (supervised)" (15), and yoga rows with safety rule SR24 until contraindication rules are live; CAREGIVER for "Caregiver" (45); everything else PATIENT. Existing prod rows are all PATIENT (a prod row never takes a therapist or supervised bank row as its match).
  - Replaced by EL-D-020 (23 Dec 2026): POST and PATCH /prescriptions refuse a BLOCKED exercise with 422 and a plain message; nothing is saved. The library card shows "Therapist only" and "Not for home" instead of Add; the builder blocks Save for such rows (they can still arrive from a template).
  - CAREGIVER rows print "Caregiver-assisted" on the PDF card and show the same label in the app.
- **Affected Files**: `backend/app/services/rx_rules.py`, `backend/app/api/v1/prescriptions.py`, `prescription_pdf.py`, `prescription_service.py`, `ExerciseCard.tsx`, `ExerciseRow.tsx`, `PrescriptionBuilder.tsx`

---

## [EL-D-014] Self-Epley: the therapist picks the side

- **Date**: 2026-11-20
- **Context**: Plan change C2. A wrong side or canal can make symptoms worse.
- **Decision**: `exercises.requires_side` (only BAL-FAC-01072, Self-Epley) and `prescription_items.side` ("left" / "right"). Save without a side is refused (422, and the builder asks first). The side prints on the PDF card ("Left side"). A side sent for any other exercise is dropped.
- **Affected Files**: as EL-D-013, plus `backend/app/models/prescription.py`, `backend/app/schemas/prescription.py`, `backend/app/repositories/prescription.py`

---

## [EL-D-015] Prescription PDF: brief description only, stop-pain line, WhatsApp button

- **Date**: 2026-11-20
- **Context**: Plan changes C3 and C5; EL-3.
- **Decision**:
  - Only `exercises.description` (the brief description) prints. The bank's longer "About this exercise" text is not stored on the exercise, so it cannot reach the PDF.
  - The closing safety line now reads: "Stop and contact your physiotherapist if you feel sharp pain, dizziness, chest pain or numbness." Founders can change the wording at any time (one constant). The running footer is unchanged (report_letterhead.py is the CRM lane's).
  - "Send on WhatsApp" in the builder: saves, downloads the PDF, opens wa.me with the existing message to the patient's number (no link in the text, L-4). Without a phone number WhatsApp opens its contact picker.
  - Found while testing: PATCH /prescriptions returned the old items in its response (stale session collection); the prescription is now expired before it is read again.
- **Affected Files**: `prescription_pdf.py`, `prescription_service.py`, `PrescriptionBuilder.tsx`, `src/lib/api.ts`

---

## [EL-D-016] EL-4 data clean and descriptions (Migration B)

- **Date**: 2026-11-20
- **Context**: EL-4; Onkar 20 Nov 06:18: every exercise gets a description, written by four separate chats (D1-D3 on the prod export, D4 on the bank).
- **Decision**:
  - In `e7c3a9f1b5d2`: the 8 Blogspot picture links are cleared (downgrade puts them back); the neck isometric row saved under "Other" gets body part "Neck".
  - Migration B (built 20 Nov, EL-D-017) loads the descriptions by id with `backend/alembic/data/build_el_descriptions.py`: refuses more than 30 words or "prescribed", skips EDIT-SUGGEST rows (clinic text) and test-clinic rows, D1-D3 wins over D4 for a matched row. The neck isometric row gets D2's title. Test-clinic rows are ON-7, not here.
- **Affected Files**: `backend/alembic/data/build_el_descriptions.py`, `backend/tests/test_el_descriptions_builder.py`

---

## [EL-D-017] Migration B: D1-D4 descriptions, HIDDEN "(seated)" copies, neck row rename

- **Date**: 2026-11-20
- **Context**: D1-D4 delivered 20 Nov morning (3,131 rows), so Migration B moved from Saturday to the same day. Onkar decisions 20 Nov 10:30.
- **Decision**:
  - Revision `f3b9d1e5a7c4` (after `e7c3a9f1b5d2`), data frozen in `backend/alembic/data/el_descriptions_20nov.py`, built by `build_el_migration_b.py`: all 2,871 global exercises get a description (8 texts from Onkar 20 Nov 17:47 for rows the D chats could not fill) (max 30 words, no "prescribed", no "the therapist" in PATIENT rows). A row is written only while it still has its 20 Nov value; test-clinic rows untouched (ON-7).
  - desc_p0 (169 rows) is pinned by `desc_p0_mapped.csv`: where a D chat matched it to another row, the mapped row gets its text; a "(seated)/(supported)" copy of the same exercise keeps it; another exercise takes its bank row's D4 text or, with none, Onkar's text. Running and agility prod rows with a bank match take the D4 text.
  - New `rx_mode` value HIDDEN: not in the library list, search, filter counts or body-part list, and refused on an Rx (422); still readable by id for old prescriptions and templates. 73 "(seated)" copies that cannot be done seated are HIDDEN (no delete, no rename). The whole "(seated)" family and the duplicate pairs join C11 (in review).
  - Head-down postural drainage (RES-THO-01340, 01341) BLOCKED; all 5 SR24 rows (incl. Kapalbhati) were already BLOCKED in `e7c3a9f1b5d2`.
  - Row 660 renamed "Neck side-bend isometric (right)" (the posture condition list keeps both names). Body parts from D1-D3 notes (12 rows; the odd value moves to the family's value): Hamstring stretch standing (supported) Legs, Biceps curl Elbow, Double-leg heel raise Ankle & Foot, Cat-camel Thoracic, Glute set + (supported) Hip, Calf raise + (supported) Ankle & Foot, Wall push-up Shoulder, Wall angels (seated / supported) Shoulder, Sit-to-stand (supported) Knee.
  - Seated copies the D1 / D3 notes called odd but that work seated stay visible: Back extension, Good morning, Double / Single knee-to-chest, Standing lumbar extension, Standing lumbar side bend. Seated copies of already-seated exercises (Seated trunk rotation, Table slides etc.) are duplicates, not hidden (C11).
- **Rollback**: `alembic downgrade e7c3a9f1b5d2` puts descriptions, modes, title and body part back.
- **Affected Files**: `backend/alembic/versions/f3b9d1e5a7c4_*.py`, `backend/alembic/data/el_descriptions_20nov.py`, `build_el_migration_b.py`, `app/repositories/exercise.py`, `exercise_category_service.py`, `exercise_structure.py`, `rx_rules.py`, `app/api/v1/exercises.py`, EL frontend types / builder / row

---

## [EL-D-018] Male and female pictures, 48 removals closed, 5 variants renamed

- **Date**: 2026-12-03
- **Context**: Onkar's removal list (48 exercises) and the approved image set (PRODUCTION_FINAL, male and female). Coordinator OK for Phase 2 on 3 Dec 12:11.
- **Decision**:
  - Removal stays "rx_mode HIDDEN, never delete". 43 of the 48 were already hidden by EL-D-017; the 5 "(supported)" jumps (Forward hop, Broad jump, Box jump, Single-leg box jump, Crossover hop) are hidden now. Revision `elimg20261203` after `cred20261201`.
  - New table `exercise_images` (exercise, gender male/female, path in the public bucket `exercise-library`). Files are named by exercise id: `exercises/<exercise id>/<gender>.webp` (WebP quality 78). Global exercises only.
  - Which picture shows: the patient's gender, then the other, then the older `video_url` picture, then none. No patient, "other" or empty gender: male first. A clinic's own photos (EL-D-004) stay above all. The EL screen follows the patient chosen on the prescription; the Rx PDF follows the prescription's patient. The EL "New patient" form got an optional Gender field.
  - 5 visible "(seated)" variants take the name and a new description of what the picture shows: Seated lumbar extension, Seated lumbar side bend, Seated hip abduction with band, Seated hip flexion march with band, Seated hip adduction (ball/pillow squeeze). The 8 hidden renamed rows stay hidden; their pictures are uploaded like those of the other hidden rows.
  - Where a row matched two picture sets, the AV-EX set is used. 19 picture ids with no row in production and the 53 pediatric ones are skipped. Pending exercises are untouched.
  - Pictures are loaded by `backend/scripts/import_exercise_images.py` from the frozen map `scripts/data/el_image_map.csv` (4,369 files, 2,196 exercises). It uploads and writes SQL files that are run in the Supabase SQL editor; it never connects to the database and deletes nothing. The 40 earlier files in the bucket stay.
- **Rollback**: pictures only: `DELETE FROM exercise_images;` (the app falls back to `video_url`). Whole change: `alembic downgrade cred20261201`, then revert the merge.
- **Affected Files**: `backend/alembic/versions/20261203_el_images.py`, `app/models/exercise_image.py`, `app/services/exercise_images.py`, `prescription_service.py`, `prescription_pdf.py`, `app/api/v1/exercises.py`, `app/schemas/exercise.py`, `backend/scripts/import_exercise_images.py`, EL frontend (card, list, builder, add-patient form)

---

## [EL-D-019] 538 new exercises, 9 categories, 4 filter values

- **Date**: 2026-12-23
- **Context**: The founders' sheet has 538 exercises that are not in the library (sha256 `4a10b722...`). Onkar 23 Dec: 67 rows waiting for the founders and 21 pelvic rows without pictures stay out; they are not in the input file.
- **Decision**:
  - Revision `elnew20261223` (after `mktstore20261223`) reads only `backend/alembic/data/el_new_20261223.py`, built by `backend/scripts/el_new/build_el_new.py`: global rows, free, no video, no side, `bank_key` = bank id.
  - **Id rule for new bank exercises**: `uuid5(CATEGORY_NAMESPACE, "exercise:<bank id>")`, e.g. `exercise:MOB-HIP-02236-v1`, with the namespace of EL-D-005. Use it for every later bank import. The 1,404 rows of EL-D-012 keep their ids.
  - A row with the same id and `bank_key` is already added and left alone. The same `bank_key` or the same title (case and spaces ignored) on any other global exercise, hidden ones too, stops the whole migration and names the rows.
  - 9 new categories (60 in all), alphabetical inside their domain: Injury-prevention warm-ups, Paediatric condition-specific, Paediatric handling & positioning, Running retraining (Functional, Gait & ADL); Developmental motor skills, Postural reactions (Neuromuscular Control); Chest physiotherapy, NDT-informed handling, Therapist-assisted stretching (Therapist-applied Techniques).
  - New filter values: position Running, Held by carer; equipment Rebounder, Bolster or wedge. Equipment "Toys", off since `eltags20261210`, is on again (same row). 184 filter values in all. Of the other values only `sort_order` changes.
  - `body_part` from the sheet's joint region, only values the November rows use: Total body = Whole body, Hips = Hip, Cervical = Neck, Lumbar = Lower Back, Ankle and Foot = Ankle & Foot, Wrist and Hand = Hand, Core & pelvis and Pelvic floor = Pelvis, Legs = Balance & Gait (as the November gait rows); Shoulder, Thoracic, Knee, Elbow, Arms keep their name.
  - Movement comes from the title rules only (`title_movements`): 129 titles match, 120 are written. 9 are left out (`MOVEMENT_DROP` in the generator, with the reason). Empty position, equipment, objective and movement cells stay empty.
  - The dose prints in the dose table, so it is removed from 10 home descriptions; a repeated sentence is removed from 2 (`EDITS` in the generator). Numbers that belong to the technique, intensity or safety stay.
  - The sheet's adult / child column is not written: the Age group filter has no values (10 Dec 2026).
- **Rollback**: `alembic downgrade mktstore20261223` removes the links, values and exercises of this revision, switches "Toys" off and puts `sort_order` back. An exercise used in a prescription, a template or a clinic photo stays as HIDDEN; a new value a clinic put on its own exercise is switched off, not deleted. Upgrading again brings both back.
- **Affected Files**: `backend/alembic/versions/20261223_el_new.py`, `backend/alembic/data/el_new_20261223.py`, `backend/scripts/el_new/build_el_new.py`, `app/services/exercise_structure.py`, `exercise_categories.py`, tests

---

## [EL-D-020] Exercises done by the therapist go on a prescription, in an "In clinic" part

- **Date**: 2026-12-23
- **Context**: Onkar, 23 Dec: a doctor could not plan BLOCKED exercises at all. Replaces the refusal in EL-D-013.
- **Decision**:
  - POST and PATCH /prescriptions accept `rx_mode` BLOCKED. HIDDEN is still refused; the side rule stays. No migration and no new column: the part always follows from the exercise's `rx_mode` today, so an older prescription whose exercise became BLOCKED later prints it in the clinic part.
  - Library card: the normal Add button, and "Therapist only" in the info style with "Done by the therapist in the clinic."
  - Builder: two parts, "At home" and "In clinic", each numbered from 1 and shown only when it has rows. An in-clinic row has a note and, if required, the side; no dose and no quick picks. The API needs dose values, so its own defaults (1, 10, 0, Daily) are sent and never shown. The stored order of the items does not change.
  - Only in-clinic rows: "Send on WhatsApp" is off, with a line that says why, and the untouched starting guidance is not shown or sent. Text the doctor typed always is.
  - PDF: home exercises as before, numbered on their own. After them a list "In clinic, with your physiotherapist" with name, side and note, and the line "Your physiotherapist does these with you. Do not try them at home." Never the instructions, a picture, clinic photos or a dose; pictures for these rows are not downloaded. With no home exercise the title is "Treatment Plan". A prescription without in-clinic rows keeps its HTML byte for byte. Three new texts in all 18 languages.
  - Quick picks leave out notes of BLOCKED exercises.
- **Rollback**: before a revert, list the prescriptions that hold BLOCKED exercises (the older code prints those rows as home exercises, with a dose):
  `SELECT p.id, p.number, p.clinic_id, p.created_at, count(*) AS clinic_rows FROM prescriptions p JOIN prescription_items i ON i.prescription_id = p.id JOIN exercises e ON e.id = i.exercise_id WHERE e.rx_mode = 'BLOCKED' GROUP BY p.id ORDER BY p.created_at;`
- **Affected Files**: `rx_rules.py`, `prescription_pdf.py`, `prescription_service.py`, `prescription_suggestions.py`, `app/i18n/locales/*/pdf.json`, `TRANSLATORS.md`, EL frontend (`src/lib/rx-parts.ts`, card, row, builder, templates panel)

---

## [EL-D-021] Ready lists: conditions with phases of exercises

- **Date**: 2026-12-24
- **Context**: Roadmap row 3.41. A physiotherapist opens "Ready lists" next to the prescription, searches a condition, picks a phase and fills a new prescription with its exercises and dose. The lists are written in another lane; this change brings none.
- **Decision**:
  - Revision `condlist20261224` (after `toolprice20261223`): table `av_conditions` (row level security on, no policy) and nullable columns on `exercise_templates`: `condition_id`, `phase_order`, `phase_name`, `timing`, `goals`, `start_when`, `move_on_when`, `precautions`. A phase is a template row with `condition_id`; a check keeps its `clinic_id` NULL and its order and name set. Existing rows are not changed.
  - A phase is not a template: GET, PUT and DELETE /exercise-templates never find one (404). The clinics' own templates stay hidden in the app, as since 14 Dec (back as "Saved lists" since EL-D-027).
  - API, both with `exercises.view` and read only: `GET /condition-lists` (active conditions, phases and the number of exercises, nothing more) and `GET /condition-lists/{key}` (phases with exercises in the shape of the templates API, photos of the caller's clinic only). HIDDEN exercises are left out and counted (`left_out`). An exercise row that is really deleted also leaves the phase and is not counted; global exercises are hidden, never deleted (EL-D-018).
  - Loader `app/scripts/load_condition_lists.py`: target check of `scripts/safety.py`, dry run by default, `--apply` only with `--only`. Files are checked first and all problems are printed together; one problem and nothing is written. Same version = no change (it says so when the file is different), higher version = the phases are replaced in one transaction, lower version = refused. `--retire` hides a list; a higher version brings it back. Format: `app/scripts/condition_lists/README.md`.
  - Stricter than the templates API: a home exercise needs sets, reps and frequency in the file, `frequency` is one of the six translated ones, `red_flags` is needed, a note has at most 500 characters (the field in the app), and an unknown field stops the load.
  - `red_flags`, `summary`, `goals`, `start_when`, `move_on_when` and `precautions` are stored as text with one point per line.
  - Screen: a "Ready lists" row above the exercises opens a dialog. It is shown only when there is at least one list, so with no lists, or a failed request, nothing changes. Red flags stand first, above the phases. "Use this list" always starts a new prescription (a saved one is never overwritten) and asks first when there are unsaved exercises. The guidance text goes back to the starting text, as with "Start new".
- **Open**: notes print on the patient's PDF as written, in English. The stored order is the order of the list, but a saved prescription has no position column, so its order is not promised.
- **Rollback**: hide one list with `--retire <key> --apply`. Whole change: first `alembic downgrade toolprice20261223` while this code is still deployed (deletes the lists and the new columns; the clinics' templates and all prescriptions stay), then `git revert -m 1 <merge>`.
- **Affected Files**: `backend/alembic/versions/20261224_condition_lists.py`, `app/models/av_condition.py`, `exercise_template.py`, `app/schemas/condition_list.py`, `app/services/condition_list_service.py`, `exercise_template_service.py`, `app/api/v1/condition_lists.py`, `router.py`, `app/scripts/load_condition_lists.py`, `app/scripts/condition_lists/`, EL frontend (`ReadyListsPanel.tsx`, `PrescriptionBuilder.tsx`, `src/lib/api.ts`), tests

---

## [EL-D-022] 32 more exercises, 19 corrected texts, one bank id moved, time rows on the PDF

- **Date**: 2026-12-24
- **Context**: The founders' decision list "New exercises for approval 20Dec2026.xlsx" (sha256 `ac37e168...`) and a check of the texts. Continues EL-D-019.
- **Decision**:
  - Revision `elfix20261224` (after `condlist20261224`) adds 32 exercises: the 15 rows marked ADD in "Your decision", the reflex activities 01744 to 01753, the protective reactions 01710 to 01713, 01769, 01942 and 01949. 20 therapist only, 4 with a carer, 8 patient. Name, instruction and "Who does it" as in sheet "Final list". The 35 LEAVE OUT rows and the 21 pelvic rows that wait for pictures stay out. No pictures yet.
  - Same id rule, conflict check, frozen data file and downgrade as EL-D-019. Data `backend/alembic/data/el_fix_20261224.py`, built by `backend/scripts/el_fix/build_el_fix.py`.
  - The sheet has no category or filter tags. They are in `TAGS` of the generator, existing values only, the way EL-D-019 tagged the same section. The reflex activities had no tagged section: Neuromuscular Control, Developmental motor skills, and no objective, because an aim would be a treatment claim. Movement from the title rules only; 2 matches are left out (`MOVEMENT_DROP`).
  - 19 texts are corrected (`backend/alembic/data/el_fix_texts_20261224.py`, old and new text), global rows only, and only when the text is still the one of a fresh database. Otherwise the row is left alone and its bank id is in the migration log (`texts_left_alone`). Limit 30 words; NMC-SHO-00806 has 31 (Onkar, 25 Dec).
  - Bank id `STR-LUM-00564-v1` means the side plank on the knees. It moves from "Side plank" to "Modified side plank"; "Side plank" has no bank id now. Title, text, pictures and tags of both rows stay. Another bank id on the target stops the migration. Prescriptions and ready lists hold the exercise's own id, so they do not change; a ready list loaded before this with that bank id still shows "Side plank" until a higher version is loaded.
  - PDF: a home row with 1 set, 1 rep, no hold and a filled note ("10 to 15 minutes") prints a dash for sets and reps, as an empty hold does. Every other row prints as before; saved data does not change.
- **Rollback**: first `alembic downgrade condlist20261224` while this code is deployed, then `git revert -m 1 <merge>`. The downgrade removes the 32 exercises (one used in a prescription, a template or a clinic photo stays as HIDDEN), puts back the old text where the new one still stands, and moves the bank id back.
- **Affected Files**: `backend/alembic/versions/20261224_el_fix.py`, `backend/alembic/data/el_fix_20261224.py`, `el_fix_texts_20261224.py`, `backend/scripts/el_fix/build_el_fix.py`, `app/services/prescription_pdf.py`, tests

---

## [EL-D-023] Exercise texts in the patient's language on the prescription PDF

- **Date**: 2026-12-25
- **Context**: A patient with another preferred language gets the prescription PDF in that language, but exercise names, instructions and body parts were still English. A wrong instruction can hurt a patient, so in every doubt the English prints.
- **Decision**:
  - Revision `exttr20261225` (after `elfix20261224`): table `exercise_translations` (row level security on, no policy), one row per exercise and language. It starts empty. The app only reads it and never calls an AI service.
  - `source_hash` is the sha256 of the English title and description, by one function (`app/services/exercise_text_hash.py`, standard library only) that the PDF, the loader and the translation tool share. An empty description and a missing one are the same.
  - PDF, any language but English: one query for the global exercises of the prescription. A translation prints only when its `source_hash` fits today's English text and it has instructions whenever the English has them; when the English has none, only the name is used. Everything else prints in English. So a corrected English text switches its old translations off by itself.
  - The translated name stands first, the English name small below it (also in the in-clinic row), left out when both are the same. The photo line has the translated name only.
  - Body parts are fixed labels (`rx.part.*`, 27 values of the library and "General") in all 18 languages. An unknown value prints as stored.
  - A clinic's own exercise prints as written: name, instructions and the body part the clinic gave it.
  - With at least one translated exercise, one small line closes the PDF: "Exercise texts were translated automatically. If something is unclear, ask your physiotherapist." It never says that a person checked the texts.
  - An error while the translations are read is logged with its kind only. The read runs in a savepoint, so English prints and the PDF is saved.
  - An English PDF keeps its HTML byte for byte and makes no query. With an empty table the only change in other languages is the body part.
  - Three cards still fit on a page for usual text lengths; a card grows with a longer text, and then fewer fit. The text is never made smaller.
  - Loader `app/scripts/load_exercise_translations.py`: target check of `scripts/safety.py`, `--lang` needed, dry run by default, `--apply` writes in one transaction. Format: `app/scripts/exercise_translations/README.md`. A file with any broken line, an empty name or an id twice is refused as a whole. A line for an unknown exercise, a clinic's own one, another English text or without needed instructions is left out and listed.
- **Open**: a PDF that is already stored keeps its texts until it is generated again (as EL-L-19). Therapist notes and guidance print as typed.
- **Rollback**: one language: `--lang <code> --remove --apply`, no release needed. Whole change: first `alembic downgrade elfix20261224` while this code is deployed (the PDF then prints English), then `git revert -m 1 <merge>`.
- **Affected Files**: `backend/alembic/versions/20261225_exercise_translations.py`, `app/models/exercise_translation.py`, `app/services/exercise_text_hash.py`, `exercise_translations.py`, `prescription_service.py`, `prescription_pdf.py`, `app/i18n/locales/*/pdf.json`, `TRANSLATORS.md`, `app/scripts/load_exercise_translations.py`, `app/scripts/exercise_translations/`, tests

---

## [EL-D-024] Exercise instructions as bullet points

- **Date**: 2026-12-26
- **Context**: Instructions are 2 or 3 short sentences in one paragraph. Bullets are easier to read. No 1 2 3, because some sentences are not steps ("Stop if you feel pain").
- **Decision**:
  - The text is cut when it is shown. Stored texts, translations and `source_hash` do not change.
  - One rule, written twice with the same cases in both tests: `backend/app/services/instruction_points.py` and `frontend/exercise-library/src/lib/instruction-points.ts`. Change both together.
  - A sentence ends at . ! ? । ۔ ؟ followed by white space, or at a line break. No cut after e.g. i.e. approx. vs. etc. no. or a number with a dot, and none before a small letter; this also holds at a line break. A sentence of one word joins the one before it.
  - One point, or a text with its own list marks: shown as before.
  - A translation may have another number of points than its English.
  - PDF: a list in the home cards, for library and clinic exercises. Text stays 9.5pt. A list needs more lines, so cards with a list have tighter spacing: indent 3.2mm, list margin 1.4mm, line height 1.35, dose table margin 2mm, note margin 1.2mm. A card without a list, the safety list, notes, guidance and the in-clinic part stay as they were.
  - Exercise Library: folded as before, open as bullets. The text sits in a button, where a list is not valid HTML, so the points are spans. (This point is replaced by EL-D-025.)
- **Open**: with some mixes of long texts and notes a prescription can still take one page more, with others one page less. A PDF that is already stored keeps its paragraphs until it is generated again (as EL-L-19).
- **Rollback**: `git revert -m 1 <merge>`. No data changes.
- **Affected Files**: `app/services/instruction_points.py`, `prescription_pdf.py`, `src/lib/instruction-points.ts`, `src/components/library/ExpandableText.tsx`, tests

---

## [EL-D-025] Instructions always open in the list, translation files in the repo, Odia font

- **Date**: 2026-12-27
- **Decision**:
  1. Exercise Library list: the instructions always show in full, as a real list when there are two or more points (`InstructionText.tsx`), without a tap. One point, or a text with its own list marks, shows as written with its line breaks. Replaces the folded text of EL-D-024.
  2. The translation files for 17 languages are in `backend/app/scripts/exercise_translations/`. They change nothing until the loader is run for a language.
  3. The backend image takes Noto Sans Oriya 2.007 from `backend/fonts/noto/` (with its licence, OFL.txt) in place of Debian's 2.000 files of the same names.
- **Why**:
  1. The text was cut to two lines and bullets showed only after a tap. Nobody knew the tap, and long texts lost their end, even a line that tells the patient when to stop.
  2. So that each language can be loaded later from a reviewed commit.
  3. Version 2.000 prints the vowel sign after a joined letter in the wrong place, in almost every sentence.
- **Rollback**: revert the merge. A language that is already loaded is taken out with `python -m app.scripts.load_exercise_translations ... --lang <code> --remove --apply`. The loader was there before this change and it needs no file to remove, so this works before or after the revert.
- **Affected Files**: `InstructionText.tsx`, `ExerciseCard.tsx`, tests (`ExpandableText.tsx` removed), `app/scripts/exercise_translations/*.jsonl`, `backend/fonts/noto/`, `backend/Dockerfile`

---

## [EL-D-026] The app's starting note in the patient's language, four renamed exercises, one Odia word

- **Date**: 2026-12-27
- **Decision**:
  1. The note the app fills in for a new prescription prints in the patient's language (`rx.defaultGuidance`, 18 languages) while it is left as it is; extra spaces and line breaks do not count. Any other note prints as written.
  2. The stored note and the builder screen stay English. An older prescription with the untouched note prints it translated when its PDF is made again.
  3. The 17 translation files are replaced: 4 lines each, for Glute bridge, Upper trapezius stretch, Cat-camel and Wall push-up. They change nothing until the loader is run for a language.
  4. The Odia safety point "rx.safety.3" has a zero width non-joiner inside one word.
- **Why**:
  1. The starting note printed in English on every PDF.
  2. The four exercises have new English names in production, so their translations were not loaded.
  3. Without the non-joiner the letters of that word print stacked.
- **Rollback**: revert the merge. No database step.
- **Affected Files**: `prescription_pdf.py`, `app/i18n/locales/*/pdf.json`, `app/i18n/TRANSLATORS.md`, `app/scripts/exercise_translations/*.jsonl`, tests

---

## [EL-D-027] Saved lists: the clinic templates are back, under a new name and in a dialog

- **Date**: 2026-12-28
- **Context**: A therapist wants to save the exercises on screen and use them for the next patient. Most of it was built as "templates" (EL-D-009) and hidden in the app on 14 Dec. Onkar decided on 28 Dec: it is part of the current release. A trial showed that the old panel pushed the save buttons off a 1366 x 650 screen, allowed several lists with one name, and showed a failed load as "no templates".
- **Decision**:
  - On screen the name is "Saved lists"; "template" stays in the API, the tables and the code of the API calls only. Ready lists (EL-D-021) do not change. No backend change.
  - One row under the patient: "Ready lists" and "Saved lists", side by side. "Saved lists" is always there. The lists are loaded each time the dialog opens, never with the page. Search by name above 8 lists.
  - "Use" goes the same way as a ready list: a new prescription, asked first when there is unsaved work. Exercises that are gone or HIDDEN are left out and counted.
  - "Save as list" stands next to "Start new": name (needed), "When to use it" (optional), at most 50 exercises. Lists are shared by the whole clinic: anyone who may write prescriptions can use, replace or delete them, and the dialog says so.
  - One list per name, kept by the app (the API accepts two): names are compared without extra spaces and case, with the clinic's own lists only. The same name asks before it replaces; an empty "When to use it" keeps the old text. If the check fails, the list is saved as a new one.
  - Delete asks first. A list already deleted by someone else just leaves the screen.
  - Lists that clinics saved before 14 Dec show again.
- **Not saved in a list**: the patient, the affected side, the guidance text. Notes of the exercises are saved, and the dialog asks to remove anything about one patient.
- **Open**: no separate edit screen (change = use, adjust, save under the same name, replace); no phases in a clinic's own list; no private lists for one therapist. Two people saving the same new name at the same moment can still make two lists.
- **Rollback**: `git revert -m 1 <merge>`. No database step; the lists stay in the database.
- **Affected Files**: `frontend/exercise-library/src/components/prescription/` (`PrescriptionBuilder.tsx`, `ReadyListsPanel.tsx`, `SavedListsPanel.tsx`, `SaveListDialog.tsx`, `ListDialog.tsx`, `saved-lists.ts`, `saved-lists.test.tsx`; `TemplatesPanel.tsx` removed), `src/lib/api.ts`

---

## [EL-D-028] The Patient Picker Searches the Whole Clinic on the Server (closes EL-L-02)

- **Date**: 2026-12-29
- **Context**: The picker loaded 100 patients once and filtered them in the browser, so in a larger clinic some patients could not be chosen.
- **Decision**:
  - The picker asks `GET /patients` (20 rows, newest first) by name, phone or Patient ID, 250 ms after typing; the older request is cancelled. No backend change. Same choosing rules as the CRM (D-050); the first row is no longer marked by itself.
  - The builder keeps the chosen patient as one whole object. Late answers about an earlier patient's prescriptions are thrown away.
  - Rows and the closed field show the Patient ID. `lib/patient-search.ts` holds a copy of the CRM's `lib/patientNumber.ts` rules; the CRM file is the original.
- **Changed behaviour**: a phone search now needs at least 7 digits. Before, any part of the number matched.
- **Rollback**: `git revert -m 1 <merge>`. No database step.
- **Affected Files**: `frontend/exercise-library/src/` (`app/page.tsx`, `components/prescription/PatientPicker.tsx`, `PrescriptionBuilder.tsx`, `patient-picker.test.tsx`, `lib/api.ts`, `lib/patient-search.ts`, `lib/latest-history.ts`, `lib/patient-number.test.ts`, `lib/fake-patient-server.ts`, `types/exercise.ts`)

---

## Known Limitations

| # | Item | Status | Owner |
|---|---|---|---|
| EL-L-01 | Body part names are free text. Synonyms show as separate entries next to each other (e.g. "Thoracic" and "Upper Back"), and some exercises sit in the wrong part (e.g. a neck isometric under "Other") | Partly fixed: fixed category list since EL-D-005; `body_part` still drives the list order (EL-L-13) | Us + founders |
| EL-L-02 | L-35 (CRM file), exercise part fixed here: exercises page through the whole library. The patient picker still loads at most 100 patients | Fixed by EL-D-028 (patient search on the server) | Frontend |
| EL-L-03 | Red flags: no reviewed list exists. Quick picks only reuse what the clinic already wrote | Open; founders to give or approve a list | Founders |
| EL-L-04 | Quick picks read the clinic's last 1000 exercise notes and last 1000 prescriptions; older phrases drop out | Accepted | - |
| EL-L-05 | Exercise pictures and videos share `video_url`. Since EL-D-003 the API reads them apart (`image_url`, `demo_video_url`); the stored column is still shared. No relative names left in production (24 Oct) | Partly fixed; proper media model with the founders' answer on personalised photos | Backend + founders |
| EL-L-06 | The CRM settings page accepts any `image/*` logo and the settings API does not check the value. SVG logos never print on the prescription (name only) | Open; limit the CRM upload to PNG/JPEG/WebP, in the CRM round | CRM |
| EL-L-07 | The PDF names the prescribing therapist. "Head of clinic" needs clinic profile fields that do not exist yet (CRM L-14) | Open; founders to choose, fields come with the CRM clinic profile work | Founders + backend |
| EL-L-08 | The Exercise Library asks `/auth/me` twice on load (header and page) | Accepted; merge into one call when the header is next changed | Frontend |
| EL-L-09 | Library pictures and videos still share `video_url`; clinic photos have their own table (EL-D-004). Moving library pictures into the same model waits for the categories work (founders' reference for Q1) | Open | Backend |
| EL-L-10 | Categories of a clinic's own exercises are set from the card (EL-D-008). Global exercises (1455) carry no categories until reviewed tags come in a data migration | Partly fixed; global tags after review | Us + founders |
| EL-L-11 | Counts in the panel do not change with the filters picked. (The Objective list was completed on 30 Oct, 43 values.) | Open | Frontend + backend |
| EL-L-12 | Global exercises could be changed by any clinic | Fixed by EL-D-008 (403). Global changes need an AV staff role later | - |
| EL-L-13 | The list is still ordered by the free-text `body_part`, not by the Joint/Region categories | Open; switch once every exercise is tagged | Backend |
| EL-L-14 | Imported exercises have no picture, description or categories. 44 "(seated)" variants (found by a name check) describe positions that cannot be done seated (for example "Prone Y raise (seated)", "Glute bridge (seated)"); they were imported as asked and need a physio review. Card titles in title case ("Rom") fixed by EL-D-008 | Open; pictures with the image pipeline, tags and review with the founders | Us + founders |
| EL-L-15 | Saved lists (EL-D-009, EL-D-027): no AV lists of this kind yet (ready lists by condition are EL-D-021); no separate edit screen (change = use, adjust, save under the same name and replace); no tags or phases; the guidance text and the side are not saved; no private lists for one therapist | Open; next release | Us + founders |
| EL-L-16 | `release/el-nov` has no CI workflow (`.github/workflows/ci.yml` came to `release/crm-oct` in PR #47), so pull requests into it run no checks. Fixed when the round merges `dev` after the CRM round, or by merging `release/crm-oct`'s workflow earlier | Fixed by EL-D-011 (CI came with the merge of `dev`) | - |
| EL-L-17 | Titles of the 1,404 new rows are the bank's patient-friendly names, some with two brackets (e.g. "Epley manoeuvre (posterior canal) (edge of bed)") | Open; tidy with the description round if founders want shorter names | Us |
| EL-L-18 | Bank rows are AI drafts with no clinical sign-off ("Draft - awaiting clinical review"). Supervised in-bed basics (ankle pumps in bed, heel slides in bed) are BLOCKED by rule C1 while the prod versions stay PATIENT | Open; founders' review | Founders |
| EL-L-19 | A prescription PDF already stored keeps the pictures it was made with until it is generated again. After the first import 609 visible global exercises still have no picture | Accepted; pictures for the rest follow the image pipeline | Us |

*Last updated: 2026-12-29 (EL-D-028) | Branch: feat/patient-search*
