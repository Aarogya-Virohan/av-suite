#!/usr/bin/env bash
# Restore drill: take the newest daily backup from R2, decrypt it, restore the
# database into a throwaway Postgres and check it. Prints counts only, no data.
#
# Settings (environment):
#   R2_ACCOUNT_ID R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_BUCKET BACKUP_AGE_PRIVATE_KEY
#   DRILL_DATABASE_URL  an EMPTY Postgres on this machine. Default: the postgres
#                       service container of restore-drill.yml
#                       (postgresql://postgres@localhost:5432/postgres).
# Only for local tests: R2_ENDPOINT_URL (replaces the R2 address).
#
# Never run this against a real database: it refuses any host except localhost
# and any database that already has tables.
set -Eeuo pipefail
umask 077

TABLES=(clinics patients appointments invoices)
log() { echo "drill: $*"; }
die() { echo "drill: ERROR: $*" >&2; exit 1; }

for name in R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_BUCKET BACKUP_AGE_PRIVATE_KEY; do
  [[ -n "${!name:-}" ]] || die "missing setting $name"
done
if [[ -z "${R2_ENDPOINT_URL:-}" ]]; then
  [[ -n "${R2_ACCOUNT_ID:-}" ]] || die "missing setting R2_ACCOUNT_ID"
  R2_ENDPOINT_URL="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
fi
[[ "$BACKUP_AGE_PRIVATE_KEY" == AGE-SECRET-KEY-* ]] || die "BACKUP_AGE_PRIVATE_KEY must be an age private key"

DRILL_URL="${DRILL_DATABASE_URL:-postgresql://postgres@localhost:5432/postgres}"
DRILL_URL="${DRILL_URL/+asyncpg/}"
[[ "$DRILL_URL" =~ ^postgres(ql)?://[^@/]*@(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?/[^/?]+$ ]] \
  || die "DRILL_DATABASE_URL must point to a database on localhost, without options"

for tool in psql pg_restore jq tar age aws; do
  command -v "$tool" >/dev/null 2>&1 || die "tool not installed: $tool"
done

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export AWS_DEFAULT_REGION=auto
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required
export AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
export AWS_PAGER=""
r2() { aws --endpoint-url "$R2_ENDPOINT_URL" "$@" 2>/dev/null; }
sql() { psql "$DRILL_URL" --no-psqlrc -Atq -v ON_ERROR_STOP=1 "$@" 2>/dev/null; }

# --- 1. The throwaway database must be empty ---------------------------------------
existing="$(sql -c "select count(*) from pg_tables where schemaname = 'public'")" \
  || die "cannot connect to the drill database"
[[ "$existing" == "0" ]] || die "the drill database is not empty; use a fresh one"
drill_num="$(sql -c 'show server_version_num')" || die "cannot read the drill server version"
drill_major=$((drill_num / 10000))

# --- 2. Newest daily copy ----------------------------------------------------------
listing="$(r2 s3api list-objects-v2 --bucket "$R2_BUCKET" --prefix daily/ --delimiter / --output json)" \
  || die "cannot list backups in R2"
latest="$(jq -r '.CommonPrefixes[]?.Prefix' <<<"$listing" \
  | grep -E '^daily/[0-9]{4}-[0-9]{2}-[0-9]{2}/$' | sort | tail -n 1 || true)"
[[ -n "$latest" ]] || die "no daily backup found in R2"
backup_date="${latest#daily/}"; backup_date="${backup_date%/}"
log "newest backup: $backup_date"

ENC="$WORK/backup.tar.age"
r2 s3 cp "s3://${R2_BUCKET}/${latest}avsuite-backup-${backup_date}.tar.age" "$ENC" --only-show-errors \
  || die "cannot download the backup"
[[ -s "$ENC" ]] || die "downloaded backup is empty"

# --- 3. Decrypt and unpack ---------------------------------------------------------
KEYFILE="$WORK/identity.txt"
printf '%s\n' "$BACKUP_AGE_PRIVATE_KEY" >"$KEYFILE"
RESTORED="$WORK/restored"
mkdir -p "$RESTORED"
age --decrypt --identity "$KEYFILE" "$ENC" 2>/dev/null | tar --extract --no-same-owner --directory="$RESTORED" \
  || die "cannot decrypt or unpack the backup"
rm -f "$KEYFILE" "$ENC"
[[ -s "$RESTORED/db.dump" && -s "$RESTORED/manifest.txt" ]] || die "backup is missing its database dump or manifest"

manifest_value() { grep -E "^$1=" "$RESTORED/manifest.txt" | head -n 1 | cut -d= -f2-; }
source_num="$(manifest_value server_version_num)"
source_major=$((source_num / 10000))
if (( drill_major < source_major )); then
  die "backup comes from Postgres $source_major but the drill database is $drill_major; run the drill with postgres:$source_major"
fi

# --- 4. Restore --------------------------------------------------------------------
# The dump creates the public schema itself, so remove the empty default one first.
sql -c 'drop schema public' || die "cannot prepare the drill database"
pg_restore --no-owner --no-privileges --exit-on-error --dbname "$DRILL_URL" "$RESTORED/db.dump" >/dev/null 2>&1 \
  || die "database restore failed"
log "database restored"

# --- 5. Checks (counts only) -------------------------------------------------------
summary="restore drill $backup_date"
for table in "${TABLES[@]}"; do
  count="$(sql -c "select count(*) from public.${table}")" || die "table $table is missing or unreadable"
  echo "drill: $table = $count"
  summary+=$'\n'"$table = $count"
  if [[ "$table" == "clinics" ]]; then
    (( count > 0 )) || die "restored database has no clinics"
  fi
done
revisions="$(sql -c 'select count(*) from public.alembic_version')" || die "alembic_version is missing"
[[ "$revisions" == "1" ]] || die "alembic_version should have exactly one row, found $revisions"
revision="$(sql -c 'select version_num from public.alembic_version')"
echo "drill: alembic_version = $revision"
summary+=$'\n'"alembic_version = $revision"

for bucket in documents exercise-library marketplace; do
  expected="$(manifest_value "bucket_${bucket}_files" || true)"
  if [[ -z "$expected" ]]; then
    # Backups made before the marketplace bucket was added have no line for it.
    [[ "$bucket" == "marketplace" ]] || die "bucket $bucket: no file count in the manifest"
    log "storage $bucket: skipped, this backup was made before the bucket was added"
    summary+=$'\n'"storage $bucket = skipped (not in this backup)"
    continue
  fi
  actual="$(find "$RESTORED/storage/$bucket" -type f 2>/dev/null | wc -l | tr -d ' ')"
  [[ "$actual" == "$expected" ]] || die "bucket $bucket: backup holds $actual files, manifest says $expected"
  echo "drill: storage $bucket = $actual files"
  summary+=$'\n'"storage $bucket = $actual files"
done

if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
  { echo '```'; echo "$summary"; echo '```'; } >>"$GITHUB_STEP_SUMMARY"
fi
log "OK: backup $backup_date restores and checks out"
