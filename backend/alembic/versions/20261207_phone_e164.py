"""One phone format (L-PHONE, 7 Dec 2026): stored numbers become E.164.

Every phone number in the CRM is kept as E.164, for example +919876543210, so
search, the lead and patient match and the WhatsApp link all work on one
string. This revision rewrites the numbers that are already stored.

Columns read (nothing else is touched):
  patients.phone, leads.phone, appointment_requests.phone, users.phone,
  clinics.phone, organizations.contact_phone,
  psychosocial_referral_contacts.phone

Rules:
- A number that reads as valid (10 digits, 0 or 91 in front, +91, any
  international number, with spaces or hyphens) is written as E.164. Numbers
  without a country code are read as Indian.
- A value that cannot be read (too short, letters, a helpline such as 14416)
  stays exactly as it is. Nothing is deleted and no row is skipped. The count
  per table is written to the migration log.
- Only the phone column changes. updated_at is not touched, so no row looks
  edited. The update is guarded by the old value, so a number someone edits
  while the migration runs is not overwritten.

The reading rules are copied into this file on purpose, so a later change in
app/utils/phone.py can never change what this revision does.

DOWNGRADE: the original text of a changed number (spaces, 0 in front, 10 digits
only) is not kept anywhere, so it cannot be put back. Downgrade leaves the
numbers as they are (E.164 is still a valid number everywhere) and logs a
notice. Take a production dump (pg_dump) BEFORE upgrading: that dump is the
only way back to the original values.

Revision ID: phone20261207
Revises: opw20261207
"""
import logging
import re

import phonenumbers
import sqlalchemy as sa
from alembic import op

revision = "phone20261207"
down_revision = "opw20261207"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

# (table, column)
COLUMNS: list[tuple[str, str]] = [
    ("patients", "phone"),
    ("leads", "phone"),
    ("appointment_requests", "phone"),
    ("users", "phone"),
    ("clinics", "phone"),
    ("organizations", "contact_phone"),
    ("psychosocial_referral_contacts", "phone"),
]

_NOISE = re.compile(r"[\s\-().]")


def to_e164(raw: str) -> str | None:
    """E.164 form of a stored value, or None when it cannot be read as a valid number."""

    text = _NOISE.sub("", raw.strip())
    if text.startswith("00"):
        text = "+" + text[2:]
    if not text:
        return None
    try:
        if text.startswith("+"):
            parsed = phonenumbers.parse(text, None)
        else:
            if not text.isdigit():
                return None
            if len(text) == 12 and text.startswith("91"):
                parsed = phonenumbers.parse("+" + text, None)
            else:
                parsed = phonenumbers.parse(text, "IN")
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def upgrade() -> None:
    bind = op.get_bind()
    total_unparsed = 0
    for table, column in COLUMNS:
        rows = bind.execute(
            sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL AND btrim({column}) <> ''")
        ).all()
        changed = already = unparsed = 0
        for row_id, value in rows:
            normalized = to_e164(value)
            if normalized is None:
                unparsed += 1
            elif normalized == value:
                already += 1
            else:
                bind.execute(
                    sa.text(f"UPDATE {table} SET {column} = :new WHERE id = :id AND {column} = :old"),
                    {"new": normalized, "id": row_id, "old": value},
                )
                changed += 1
        total_unparsed += unparsed
        log.info(
            "phone E.164 %s.%s: %d read, %d rewritten, %d already E.164, %d left as typed (not a valid number)",
            table, column, len(rows), changed, already, unparsed,
        )
    log.info("phone E.164: %d numbers in total could not be read and were left as they are", total_unparsed)


def downgrade() -> None:
    log.warning(
        "phone E.164 downgrade: numbers stay in E.164. The original text of a rewritten number is not "
        "stored, so it cannot be restored. Use the production dump taken before the upgrade."
    )
