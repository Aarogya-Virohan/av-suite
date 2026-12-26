#!/usr/bin/env bash
# Nightly backup of the production database and the storage buckets.
#
#   pg_dump (schema public)  +  buckets "documents", "exercise-library" and "marketplace"
#   -> one tar -> encrypted with age (public key only) -> Cloudflare R2
#
# Keeps the newest 30 daily copies (daily/YYYY-MM-DD/) and the newest 12
# monthly copies (monthly/YYYY-MM/, written on day 1). See docs/backup.md.
#
# Settings come only from the environment (GitHub Actions secrets):
#   PROD_DATABASE_URL SUPABASE_URL SUPABASE_SERVICE_KEY
#   R2_ACCOUNT_ID R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_BUCKET
#   BACKUP_AGE_PUBLIC_KEY
# Only for local tests: R2_ENDPOINT_URL (replaces the R2 address), BACKUP_DATE (YYYY-MM-DD),
# BACKUP_PAGE_SIZE (storage list page size, default 1000).
#
# This script never prints a URL, a key or any data. Error output of the tools it
# calls is hidden because it can contain host names.
set -Eeuo pipefail
umask 077

KEEP_DAILY=30
KEEP_MONTHLY=12
BUCKETS=(documents exercise-library marketplace)
PAGE_SIZE="${BACKUP_PAGE_SIZE:-1000}"

log() { echo "backup: $*"; }
die() { echo "backup: ERROR: $*" >&2; exit 1; }

for name in PROD_DATABASE_URL SUPABASE_URL SUPABASE_SERVICE_KEY R2_ACCESS_KEY_ID \
  R2_SECRET_ACCESS_KEY R2_BUCKET BACKUP_AGE_PUBLIC_KEY; do
  [[ -n "${!name:-}" ]] || die "missing setting $name"
done
if [[ -z "${R2_ENDPOINT_URL:-}" ]]; then
  [[ -n "${R2_ACCOUNT_ID:-}" ]] || die "missing setting R2_ACCOUNT_ID"
  R2_ENDPOINT_URL="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
fi
[[ "$BACKUP_AGE_PUBLIC_KEY" == age1* ]] || die "BACKUP_AGE_PUBLIC_KEY must be an age public key (starts with age1)"

DATE="${BACKUP_DATE:-$(date -u +%Y-%m-%d)}"
[[ "$DATE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || die "BACKUP_DATE must look like YYYY-MM-DD"
MONTH="${DATE:0:7}"
DAY="${DATE:8:2}"

for tool in pg_dump pg_restore psql curl jq tar age aws; do
  command -v "$tool" >/dev/null 2>&1 || die "tool not installed: $tool"
done

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
STAGE="$WORK/stage"
mkdir -p "$STAGE/storage"

# The app uses the +asyncpg driver name; pg_dump needs the plain form.
DB_URL="${PROD_DATABASE_URL/+asyncpg/}"

# --- R2 access (S3 API). R2 needs checksums only when required. ------------------
export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export AWS_DEFAULT_REGION=auto
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required
export AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
export AWS_PAGER=""
r2() { aws --endpoint-url "$R2_ENDPOINT_URL" "$@" 2>/dev/null; }

# --- 1. Database ------------------------------------------------------------------
server_num="$(psql "$DB_URL" --no-psqlrc -Atqc 'show server_version_num' 2>/dev/null)" \
  || die "cannot connect to the production database"
server_major=$((server_num / 10000))
client_major="$(pg_dump --version | sed -E 's/^[^0-9]*([0-9]+).*/\1/')"
if (( client_major < server_major )); then
  die "pg_dump $client_major is older than the database server $server_major; install postgresql-client-$server_major"
fi

log "dumping database (server $server_major, pg_dump $client_major)"
pg_dump --format=custom --no-owner --no-privileges --schema=public \
  --file="$STAGE/db.dump" "$DB_URL" 2>/dev/null \
  || die "pg_dump failed"
[[ -s "$STAGE/db.dump" ]] || die "database dump is empty (0 bytes)"
pg_restore --list "$STAGE/db.dump" >"$WORK/toc.txt" 2>/dev/null || die "database dump cannot be read back"
table_data="$(grep -c ' TABLE DATA ' "$WORK/toc.txt" || true)"
(( table_data > 0 )) || die "database dump has no table data"
grep -q ' alembic_version ' "$WORK/toc.txt" || die "database dump has no alembic_version table"
db_bytes="$(stat -c %s "$STAGE/db.dump")"
log "database dump ok: $table_data tables, $db_bytes bytes"

# --- 2. Storage buckets -----------------------------------------------------------
# The service key is passed to curl through stdin so it never appears in a process list.
storage_curl() { # method, api path, [json body] -> response on stdout
  local method="$1" path="$2" body="${3:-}" args=()
  [[ -z "$body" ]] || args=(--header 'Content-Type: application/json' --data-binary "$body")
  printf 'header = "Authorization: Bearer %s"\nheader = "apikey: %s"\n' \
    "$SUPABASE_SERVICE_KEY" "$SUPABASE_SERVICE_KEY" \
    | curl --silent --fail --config - --retry 3 --retry-delay 2 --retry-all-errors \
        --request "$method" "${args[@]}" "${SUPABASE_URL%/}/storage/v1${path}" 2>/dev/null
}

storage_download() { # api path, destination file
  printf 'header = "Authorization: Bearer %s"\nheader = "apikey: %s"\n' \
    "$SUPABASE_SERVICE_KEY" "$SUPABASE_SERVICE_KEY" \
    | curl --silent --fail --config - --retry 3 --retry-delay 2 --retry-all-errors \
        --output "$2" "${SUPABASE_URL%/}/storage/v1${1}" 2>/dev/null
}

list_bucket() { # bucket, prefix -> file paths (relative to the bucket), one per line
  local bucket="$1" prefix="$2" offset=0 body page count folder
  while :; do
    body="$(jq -cn --arg p "$prefix" --argjson l "$PAGE_SIZE" --argjson o "$offset" \
      '{prefix:$p, limit:$l, offset:$o, sortBy:{column:"name", order:"asc"}}')"
    page="$(storage_curl POST "/object/list/${bucket}" "$body")" || die "cannot list storage bucket $bucket"
    count="$(jq 'length' <<<"$page")" || die "unexpected answer while listing bucket $bucket"
    jq -r --arg p "$prefix" '.[] | select(.id != null) | $p + .name' <<<"$page"
    while IFS= read -r folder; do
      [[ -z "$folder" ]] || list_bucket "$bucket" "${prefix}${folder}/"
    done < <(jq -r '.[] | select(.id == null) | .name' <<<"$page")
    (( count >= PAGE_SIZE )) || break
    offset=$((offset + PAGE_SIZE))
  done
}

total_files=0
total_bytes=0
{
  echo "created_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "backup_date=$DATE"
  echo "server_version_num=$server_num"
  echo "db_dump_bytes=$db_bytes"
} >"$STAGE/manifest.txt"

for bucket in "${BUCKETS[@]}"; do
  list_file="$WORK/list-$bucket.txt"
  mkdir -p "$STAGE/storage/$bucket"  # a bucket without files is fine
  list_bucket "$bucket" "" >"$list_file"
  listed="$(wc -l <"$list_file" | tr -d ' ')"
  downloaded=0
  while IFS= read -r object; do
    [[ -n "$object" ]] || continue
    [[ "/$object/" != */../* && "$object" != /* ]] || die "unsafe file name in bucket $bucket"
    dest="$STAGE/storage/$bucket/$object"
    mkdir -p "$(dirname "$dest")"
    encoded="$(jq -rn --arg p "$object" '$p | split("/") | map(@uri) | join("/")')"
    storage_download "/object/authenticated/${bucket}/${encoded}" "$dest" \
      || die "cannot download a file from bucket $bucket"
    downloaded=$((downloaded + 1))
  done <"$list_file"
  (( downloaded == listed )) || die "bucket $bucket: downloaded $downloaded of $listed files"
  bytes="$(find "$STAGE/storage/$bucket" -type f -printf '%s\n' 2>/dev/null | awk '{s+=$1} END {print s+0}')"
  echo "bucket_${bucket}_files=$downloaded" >>"$STAGE/manifest.txt"
  echo "bucket_${bucket}_bytes=$bytes" >>"$STAGE/manifest.txt"
  log "bucket $bucket: $downloaded files, $bytes bytes"
  total_files=$((total_files + downloaded))
  total_bytes=$((total_bytes + bytes))
done
(( total_files > 0 )) || die "storage listing returned no files; not publishing a backup without storage"

# --- 3. Pack and encrypt ----------------------------------------------------------
OUT="$WORK/avsuite-backup-${DATE}.tar.age"
tar --create --file=- --directory="$STAGE" . | age --recipient "$BACKUP_AGE_PUBLIC_KEY" --output "$OUT"
[[ -s "$OUT" ]] || die "encrypted backup is empty"
out_bytes="$(stat -c %s "$OUT")"
log "packed and encrypted: $out_bytes bytes"

# --- 4. Upload to R2 --------------------------------------------------------------
upload() { # object key
  r2 s3 cp "$OUT" "s3://${R2_BUCKET}/$1" --only-show-errors || die "upload failed"
  remote_bytes="$(r2 s3api head-object --bucket "$R2_BUCKET" --key "$1" --query ContentLength --output text)" \
    || die "cannot verify upload"
  [[ "$remote_bytes" == "$out_bytes" ]] || die "uploaded size differs from local size"
}
upload "daily/${DATE}/avsuite-backup-${DATE}.tar.age"
log "uploaded daily/${DATE}"
if [[ "$DAY" == "01" ]]; then
  upload "monthly/${MONTH}/avsuite-backup-${DATE}.tar.age"
  log "uploaded monthly/${MONTH}"
fi

# --- 5. Retention: keep the newest N copies of each kind ---------------------------
prune() { # prefix (daily|monthly), keep, name pattern
  local kind="$1" keep="$2" pattern="$3" listing prefixes count remove p
  listing="$(r2 s3api list-objects-v2 --bucket "$R2_BUCKET" --prefix "${kind}/" --delimiter / --output json)" \
    || die "cannot list $kind copies"
  prefixes="$(jq -r '.CommonPrefixes[]?.Prefix' <<<"$listing" | grep -E "^${kind}/${pattern}/\$" | sort || true)"
  count="$(grep -c . <<<"$prefixes" || true)"
  if (( count > keep )); then
    remove="$(head -n $((count - keep)) <<<"$prefixes")"
    while IFS= read -r p; do
      [[ "$p" =~ ^(daily|monthly)/[0-9-]+/$ ]] || die "refusing to delete an unexpected path"
      r2 s3 rm "s3://${R2_BUCKET}/${p}" --recursive --only-show-errors || die "cannot delete old $kind copy"
      log "removed old copy $p"
    done <<<"$remove"
  fi
  log "$kind copies kept: $(( count > keep ? keep : count ))"
}
prune daily "$KEEP_DAILY" '[0-9]{4}-[0-9]{2}-[0-9]{2}'
prune monthly "$KEEP_MONTHLY" '[0-9]{4}-[0-9]{2}'

log "done: $DATE, $total_files storage files, $out_bytes bytes encrypted"
