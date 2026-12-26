"""Indian states and union territories with their GST state codes."""

from __future__ import annotations

import re

STATE_CODES: dict[str, str] = {
    "Jammu and Kashmir": "01",
    "Himachal Pradesh": "02",
    "Punjab": "03",
    "Chandigarh": "04",
    "Uttarakhand": "05",
    "Haryana": "06",
    "Delhi": "07",
    "Rajasthan": "08",
    "Uttar Pradesh": "09",
    "Bihar": "10",
    "Sikkim": "11",
    "Arunachal Pradesh": "12",
    "Nagaland": "13",
    "Manipur": "14",
    "Mizoram": "15",
    "Tripura": "16",
    "Meghalaya": "17",
    "Assam": "18",
    "West Bengal": "19",
    "Jharkhand": "20",
    "Odisha": "21",
    "Chhattisgarh": "22",
    "Madhya Pradesh": "23",
    "Gujarat": "24",
    "Dadra and Nagar Haveli and Daman and Diu": "26",
    "Maharashtra": "27",
    "Karnataka": "29",
    "Goa": "30",
    "Lakshadweep": "31",
    "Kerala": "32",
    "Tamil Nadu": "33",
    "Puducherry": "34",
    "Andaman and Nicobar Islands": "35",
    "Telangana": "36",
    "Andhra Pradesh": "37",
    "Ladakh": "38",
}


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("&", " and ")).strip().casefold()


_BY_KEY = {_key(name): name for name in STATE_CODES}

_GSTIN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def normalize_state(value: str | None) -> str | None:
    """The listed spelling of a state, or None when it is not in the list."""
    return _BY_KEY.get(_key(value)) if value else None


def gstin_matches(gstin: str, state: str) -> bool:
    """Format is right and the first two digits belong to `state`."""
    return bool(_GSTIN.fullmatch(gstin)) and gstin[:2] == STATE_CODES.get(state)
