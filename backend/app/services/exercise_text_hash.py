"""The fingerprint of an exercise's English texts (EL-D-023).

A translation is only good for the exact English text it was made from. The
prescription PDF, the loader and the translation tool all compare this value.
Standard library only: the tool runs without the app's packages.
"""

from __future__ import annotations

import hashlib
from typing import Optional


def source_hash(title: str, description: Optional[str]) -> str:
    """sha256 of title and description. No description, an empty one and one of spaces only are the same."""
    text = description if description and description.strip() else ""
    # NUL cannot be in a database text, so the two parts never run into each other.
    return hashlib.sha256(f"{title}\0{text}".encode("utf-8")).hexdigest()
