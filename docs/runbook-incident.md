# Incident runbook

One page. Stay calm: clinics are using this live, and the data is backed up every night (`docs/backup.md`).
Write down the time you start and what you do, so the founders can follow.

## 1. Is it really down? (2 minutes)

1. Open the hub: https://av-suite-crm.vercel.app and try to log in as a test user (Clinic 2 / Admin2).
2. Check the backend: open `<production API address from Railway>/health`. A healthy backend answers `{"status":"healthy"}`.
3. Look at the last deploys: Railway (backend) and Vercel (frontends). Note the newest one and when it went live.
4. Look at Sentry for new errors (they carry no patient data): the error type and the file and line show where it started.
5. Check the last `Nightly backup` run in GitHub Actions. This tells you the newest safe copy.

| What you see | Most likely | Go to |
|---|---|---|
| `/health` does not answer, deploy just went out | bad release | 2 Roll back |
| `/health` answers, one screen breaks | bad release in that app | 2 Roll back |
| Errors mention the database or a missing column | migration problem | 2 Roll back (with migration step) |
| Database or files are missing or wrong | data problem | 3 Restore |
| Everything is fine on our side | provider issue | check Supabase, Railway and Vercel status pages, wait, tell clinics |

## 2. Roll back a release

`dev` deploys by itself, so a rollback is a new merge that undoes the bad one.

```bash
git checkout dev && git pull
git log --merges --oneline -5            # find the merge commit of the bad release
git revert -m 1 <merge sha>              # makes one new commit that undoes it
git push origin dev                      # Railway and Vercel deploy it
```

If the bad release had a database migration, undo it **before** the revert reaches production, to a **named** revision (the one the revert goes back to). Never use `-1`:

```bash
cd backend
alembic history | head                   # find the previous revision name
alembic downgrade <previous revision name>
alembic heads                            # must show exactly one head
```

Check `/health` and a login again. If you only need a fast stop while you think, use Railway's "Rollback" on the previous deploy for the backend and Vercel's "Promote to production" on the previous deployment for a frontend, then do the revert properly afterwards.

## 3. Restore from R2

Use this only when data is lost or wrong and a rollback does not help. A restore takes the data back to last night (02:15 IST); anything entered since is not in it, so decide with a founder first and write down what has to be entered again.

Follow "Manual restore" in `docs/backup.md`. In short: pick the newest good copy under `daily/`, decrypt it, restore into a new empty database, restore the two bucket folders, point `DATABASE_URL` at the new database, redeploy, run the health check. Keep the old database until the founders confirm everything is right.

## 4. After it is fixed

1. Run the health check and a full login, open a patient, open a PDF.
2. Tell the clinics it is fixed (text below).
3. Write three lines for the founders: what happened, what fixed it, what we change so it does not happen again.

## 5. Message for clinics

Short, calm, no technical words. Send on WhatsApp or email.

While we are working on it:

> Hello, AV Suite is taking longer than usual to open right now. Your patient records are safe. Our team is working on it and we will message you as soon as everything is back to normal. If you need to see a patient in the meantime, please note the visit on paper and add it once we are back. Thank you for your patience.

When it is fixed:

> Hello, AV Suite is working normally again. Thank you for your patience. If anything looks different from what you entered earlier, please reply to this message and we will check it with you right away.

If some entries have to be entered again (after a restore):

> Hello, AV Suite is working again. While fixing the issue we brought your records back to last night, so entries made today after 2:15 AM may need to be added again. Please check today's entries. Our team is happy to help you with this on a call.
