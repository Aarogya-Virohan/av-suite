"""L-PERM (6 Dec 2026): access areas and additional permissions.

A clinic admin never sees single capabilities. They see access areas, additional
permissions and the Tool access switches (app/core/tool_capabilities.py). Each
item here is a fixed bundle of capabilities, stored as ordinary
user_permissions rows (no migration).

Additional permissions are never implied by an area.

This module has no app imports so rbac.py can use it.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

# Scope values are plain strings ("all" / "own") so this file stays import-free.


@dataclass(frozen=True, slots=True)
class AccessItem:
    key: str
    label: str
    description: str
    bundle: Mapping[str, str]


def _item(key: str, label: str, description: str, bundle: dict[str, str]) -> AccessItem:
    return AccessItem(key, label, description, MappingProxyType(bundle))


def _all(*keys: str) -> dict[str, str]:
    return {k: "all" for k in keys}


AREAS: tuple[AccessItem, ...] = (
    _item(
        "patients",
        "Patients",
        "See, add and update patient details and contact information, and add documents.",
        _all(
            "patients.view",
            "patients.create",
            "patients.edit",
            # List and upload. Opening a clinical document also needs Clinical records.
            "documents.view",
            "documents.upload",
        ),
    ),
    _item(
        "appointments",
        "Appointments and booking requests",
        "Book and reschedule visits, and approve requests from the booking QR form.",
        _all(
            "appointments.view",
            "appointments.create",
            "appointments.edit",
            "booking.view",
            "booking.approve",
            "booking.edit",
        ),
    ),
    _item(
        "leads",
        "Leads",
        "Add and follow up enquiries, and turn them into patients.",
        _all("leads.view", "leads.create", "leads.edit", "leads.convert"),
    ),
    _item(
        "billing",
        "Billing",
        "Create invoices, collect payments, manage packages and see today's collections and dues.",
        _all(
            "invoices.view",
            "invoices.create",
            "invoices.edit",
            "payments.view",
            "payments.record",
            "packages.view",
            "packages.create",
            "packages.edit",
            "packages.assign",
        ),
    ),
    _item(
        "clinical",
        "Clinical records",
        "Notes, assessments, treatments, progress and clinical documents. "
        "Also opens Analytics with the person's own numbers, without money.",
        {
            **_all(
                "treatments.view",
                "treatments.create",
                "treatments.edit",
                "assessments.view",
                "assessments.create",
                "assessments.edit",
                "documents.edit",
            ),
            # The therapist's own visit and note counts. No money.
            "analytics.my_performance": "own",
        },
    ),
    _item(
        "revenue",
        "Clinic revenue and analytics",
        "Financial reports and therapist-wise figures.",
        _all("analytics.clinic_financials"),
    ),
    _item(
        "admin",
        "Clinic settings, staff and audit",
        "See and change clinic settings and branding. See the staff list and the audit log. "
        "See the recycle bin and restore records from it.",
        _all(
            "settings.view",
            "settings.edit",
            "users.view",
            "audit.view",
            "recyclebin.view",
            "recyclebin.restore",
        ),
    ),
)

ADDITIONAL: tuple[AccessItem, ...] = (
    _item(
        "remove_records",
        "Remove records",
        "Remove patients, leads, appointments, notes, documents, invoices and packages.",
        _all(
            "patients.delete",
            "leads.delete",
            "appointments.delete",
            "booking.delete",
            "treatments.delete",
            "assessments.delete",
            "documents.delete",
            "invoices.delete",
            "packages.delete",
        ),
    ),
    _item(
        "cancel_payment",
        "Cancel a payment",
        "Cancel a recorded payment. A reason is required and it is kept in the audit log.",
        _all("payments.delete"),
    ),
    _item(
        "discount_over_limit",
        "Discount above 20%",
        "Give a discount of more than 20% on an invoice. A reason is required.",
        _all("invoices.discount_override"),
    ),
    _item(
        "export_data",
        "Export data",
        "Download lists such as leads as a spreadsheet file.",
        _all("leads.export"),
    ),
    _item(
        "manage_staff",
        "Manage staff and access",
        "Add and remove staff, change what they can access and reset passwords.",
        _all(
            "users.create",
            "users.edit",
            "users.delete",
            "permissions.view",
            "permissions.edit",
        ),
    ),
    # S-D-036: a patient's answers. A therapist gets this (every patient of the
    # clinic, whoever sent the link) with the Psychosocial Screening tool. Among
    # admins only the clinic owner has it by default; only the owner can switch it
    # on for another admin, any admin with permissions.edit can switch it off
    # (S-D-044). It needs the tool switch, and front desk never has it.
    _item(
        "screening_answers",
        "See screening answers",
        "View psychosocial screening answers for patients in this clinic.",
        _all("screening.view", "screening.refer"),
    ),
)

SCREENING_ITEM = "screening_answers"
# No role is limited any more: a therapist sees the answers of every patient of
# the clinic, as the tool switch gives it (10 Dec 2026), so the item's own scope
# ("all") applies to every role. Kept as a hook for a future role limit.
ROLE_SCOPES: Mapping[tuple[str, str], str] = MappingProxyType({})
# Not part of the standard access of any role (the tool gives a therapist the
# answers, the owner holds them, another admin gets them from the owner), so
# "Apply standard access" neither gives nor removes it (S-D-044).
NOT_STANDARD: frozenset[str] = frozenset({SCREENING_ITEM})


def not_standard(item_key: str, role: str) -> bool:
    return item_key in NOT_STANDARD

ITEMS: Mapping[str, AccessItem] = MappingProxyType({i.key: i for i in (*AREAS, *ADDITIONAL)})
AREA_KEYS: tuple[str, ...] = tuple(i.key for i in AREAS)
ADDITIONAL_KEYS: tuple[str, ...] = tuple(i.key for i in ADDITIONAL)

# Manage staff and access is useless without the staff list, so it also writes
# users.view. That key does not decide whether the item shows as on.
SUPPORT_KEYS: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {"manage_staff": MappingProxyType({"users.view": "all"})}
)

# Front desk never holds Clinical records, whatever rows are stored (rule 5).
# analytics.my_performance counts SOAP notes and sessions, so it is part of it.
FRONT_DESK_BLOCKED: frozenset[str] = frozenset(
    {
        *ITEMS["clinical"].bundle,
        "treatments.delete",
        "assessments.delete",
        "screening.view",
        "screening.refer",
    }
)

# Keys added after users already existed. A user with no stored row follows the
# parent capability, so nobody's access changed when the key appeared. Every
# save of access writes an explicit row (see core/access_service.py), so a later
# change of the parent never switches these on by itself.
INHERITED_KEYS: Mapping[str, str] = MappingProxyType(
    {
        "invoices.discount_override": "invoices.create",
        "leads.export": "leads.view",
    }
)

# Defaults for NEW users (decision 4). Admin gets everything from the admin
# template except a patient's screening answers (S-D-044: the owner gives those).
ROLE_DEFAULTS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "admin": frozenset(ITEMS) - {SCREENING_ITEM},
        "therapist": frozenset({"patients", "appointments", "clinical"}),
        "front_desk": frozenset({"patients", "appointments", "leads", "billing", "cancel_payment"}),
    }
)


def available_for(item_key: str, role: str) -> bool:
    return not (role == "front_desk" and item_key in ("clinical", SCREENING_ITEM))


STAFF_ITEM = "manage_staff"


def grantable_to(item_key: str, role: str) -> bool:
    """Whether the item may be switched ON for this role. Managing staff and
    access is for the admin role only. Someone who already holds it keeps it
    until an admin switches it off (no silent change)."""

    if not available_for(item_key, role):
        return False
    return not (item_key == STAFF_ITEM and role != "admin")


def shown_for(item_key: str, role: str) -> bool:
    """Clinical records is shown to front desk as not available; the screening
    switch is not shown at all, and neither is the staff switch for roles
    other than admin (the service still shows it to someone who holds it)."""

    if role == "front_desk" and item_key == SCREENING_ITEM:
        return False
    return not (item_key == STAFF_ITEM and role != "admin")


def default_rows(role: str) -> dict[str, str]:
    """Rows to store for a new non-admin user: the ON bundles of the role, and an
    explicit "none" for the inherited keys that are off."""

    if role not in ("therapist", "front_desk"):
        return {}
    on = ROLE_DEFAULTS[role]
    rows: dict[str, str] = {}
    for key in (*AREA_KEYS, *ADDITIONAL_KEYS):
        if key in on:
            rows.update(ITEMS[key].bundle)
            rows.update(SUPPORT_KEYS.get(key, {}))
    for key in INHERITED_KEYS:
        rows.setdefault(key, "none")
    return rows
