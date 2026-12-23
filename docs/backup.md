# Backups

Production runs on the Supabase free plan. That plan has no automatic backups,
and Supabase backups never include Storage files. This nightly job is the only
backup, so it is worth checking now and then (see "Check it is working").

## What is copied

Every night at 02:15 IST (20:45 UTC) the job `Nightly backup`
(`.github/workflows/backup.yml`, script `scripts/backup/backup.sh`) copies:

- the production database, schema `public` (all clinic data and `alembic_version`), as a `pg_dump` custom-format file;
- the Storage bucket `documents`;
- the Storage bucket `exercise-library`;
- the Storage bucket `marketplace` (pictures of the store);
- a small `manifest.txt` (date, database version, file counts). No patient data.

Everything is packed into one tar file and encrypted with
[age](https://age-encryption.org) using the **public** key. The job never holds
the private key. The encrypted file is uploaded to Cloudflare R2.

Not covered: the Supabase `auth`, `storage` and other system schemas (the app
keeps its own users in `public`), Supabase project settings, and the staging
database.

## Where and how long

Bucket: the R2 bucket named in the secret `R2_BUCKET`.

| Path | Written | Kept |
|---|---|---|
| `daily/YYYY-MM-DD/avsuite-backup-YYYY-MM-DD.tar.age` | every night | newest 30 |
| `monthly/YYYY-MM/avsuite-backup-YYYY-MM-01.tar.age` | on day 1 of each month (UTC date) | newest 12 |

After every upload the job checks the uploaded size, then removes copies beyond
those counts. A 0-byte dump, an unreadable dump, a missing bucket listing or a
failed upload makes the job fail (red run, GitHub emails the repository owner).

Size today: database about 0.05 GB, storage about 0.18 GB, so 42 copies stay
well inside the R2 free tier of 10 GB-month. No paid service is used.

## Secrets

Set in GitHub: Settings > Secrets and variables > Actions. Never put a real value in the repo.

| Secret | Used by | What |
|---|---|---|
| `PROD_DATABASE_URL` | backup | Production database URL (the `+asyncpg` part is removed by the script) |
| `SUPABASE_URL` | backup | Supabase project URL |
| `SUPABASE_SERVICE_KEY` | backup | Service key, to read the Storage buckets |
| `R2_ACCOUNT_ID` | both | Cloudflare account id |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | both | R2 API token with read and write on the backup bucket |
| `R2_BUCKET` | both | Bucket name |
| `BACKUP_AGE_PUBLIC_KEY` | backup | age public key (starts with `age1`) |
| `BACKUP_AGE_PRIVATE_KEY` | restore drill | age private key (starts with `AGE-SECRET-KEY-`) |

Create the key pair once, on a trusted computer: `age-keygen -o backup.key`.
The line starting `# public key:` is the public key. Put the private key in
the secret `BACKUP_AGE_PRIVATE_KEY` **and** in the founders' password manager.
Without the private key the backups cannot be opened. Delete `backup.key`
from the computer afterwards.

## Run it by hand

GitHub > Actions > `Nightly backup` > Run workflow.

The job installs `postgresql-client-17`. `pg_dump` must be at least as new as the
production database; the script stops with a clear message if it is older. If
production moves to a newer major version, change `PG_CLIENT_MAJOR` in both
workflow files.

## Restore drill (monthly)

The job `Monthly restore drill` runs on the 3rd of each month at 03:00 IST
(`.github/workflows/restore-drill.yml`, script `scripts/backup/restore_drill.sh`).
It downloads the newest daily copy, decrypts it, restores the database into a
throwaway `postgres:16` service container and checks:

- the restore finishes without errors;
- row counts of `clinics`, `patients`, `appointments`, `invoices` (the counts are printed, no rows);
- `alembic_version` has exactly one row (the revision id is printed);
- the number of Storage files in the copy equals the number in the manifest, for each bucket. A copy made before `marketplace` was added has no count for it: the drill says so and skips that bucket.

Run it by hand: Actions > `Monthly restore drill` > Run workflow. If production
runs a newer Postgres than 16, the drill stops and says which version to use;
type that image (for example `postgres:17`) in the `postgres_image` box.

The script refuses to run against any database that is not on localhost or that
already has tables, so it cannot touch production.

## Check it is working

- Once a week, open Actions and see a green `Nightly backup` for last night.
- GitHub turns off scheduled workflows after 60 days without any repository activity. Merges to `dev` count as activity, but if the repository goes quiet, run the backup by hand once.
- The monthly drill is the real proof: a backup that was never restored is not yet a backup.

## Manual restore (full steps)

You need: the age private key, an R2 API token (read), `age`, `aws` CLI, Postgres client tools 16 or newer.

1. List and pick a copy:

   ```bash
   export AWS_ACCESS_KEY_ID=...  AWS_SECRET_ACCESS_KEY=...  AWS_DEFAULT_REGION=auto
   export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
   R2="https://<account id>.r2.cloudflarestorage.com"
   aws --endpoint-url "$R2" s3 ls s3://<bucket>/daily/
   aws --endpoint-url "$R2" s3 cp s3://<bucket>/daily/2026-12-14/avsuite-backup-2026-12-14.tar.age .
   ```

2. Decrypt and unpack (the private key file holds the `AGE-SECRET-KEY-...` line):

   ```bash
   mkdir restored
   age --decrypt --identity backup.key avsuite-backup-2026-12-14.tar.age | tar --extract --directory restored
   cat restored/manifest.txt
   ```

3. Restore the database into a new, empty database (never over a live one without a founder's decision). The dump creates the `public` schema itself, so drop the empty one first:

   ```bash
   psql "<new database url>" -c 'drop schema public'
   pg_restore --no-owner --no-privileges --exit-on-error --dbname "<new database url>" restored/db.dump
   psql "<new database url>" -c 'select version_num from alembic_version'
   ```

   The revision must match the code you deploy against it.

4. Restore the files. They are in `restored/storage/documents/`, `restored/storage/exercise-library/` and `restored/storage/marketplace/`, with the same paths they had in the bucket. Upload each folder back to its bucket with the Supabase dashboard, or one file at a time through the Storage API with the service key. Keep the bucket names exactly `documents`, `exercise-library` and `marketplace`.

5. Point the backend at the restored database (`DATABASE_URL` in Railway), redeploy, and run the health check in `docs/runbook-incident.md`.
