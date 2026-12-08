"""Name prefix of a staff account (users.name_prefix) and the on-screen name.

Report letterheads do not use this: their doctor name rule stays in
services/clinic_brand.py.
"""

from __future__ import annotations

from typing import Literal, get_args

NamePrefix = Literal["Dr.", "Mr.", "Ms.", "Mrs."]
NAME_PREFIXES: tuple[str, ...] = get_args(NamePrefix)


def _clean(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def format_person_name(prefix: object, first_name: object, last_name: object) -> str:
    """"Dr. Asha Rao". A prefix already typed inside the first name is not repeated."""
    first = _clean(first_name)
    name = " ".join(p for p in (first, _clean(last_name)) if p)
    title = _clean(prefix)
    if not title or not name:
        return name
    typed = first.split(maxsplit=1)[0].rstrip(".").lower() if first else ""
    if typed == title.rstrip(".").lower():
        return name
    return f"{title} {name}"
