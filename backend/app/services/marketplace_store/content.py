"""Small helpers shared by the public and the platform store answers."""

from __future__ import annotations

import math
from typing import Any
from urllib.parse import quote

from app.core.config import settings

BUCKET = "marketplace"
BUNDLED_PREFIX = "/store/"
WORDS_PER_MINUTE = 200


def image_url(path: str) -> str:
    """/store/... is bundled with the website; anything else is in the public bucket."""
    if path.startswith(BUNDLED_PREFIX):
        return path
    return f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/public/{BUCKET}/{quote(path)}"


def public_image(path: str | None, alt: str | None) -> dict[str, str] | None:
    return {"url": image_url(path), "alt": alt or ""} if path else None


def public_blocks(blocks: list[Any]) -> list[dict[str, Any]]:
    return [
        {"type": "image", "url": image_url(b["path"]), "alt": b.get("alt", "")} if b["type"] == "image" else b
        for b in blocks
    ]


def platform_blocks(blocks: list[Any]) -> list[dict[str, Any]]:
    return [{**b, "url": image_url(b["path"])} if b["type"] == "image" else b for b in blocks]


def read_minutes(blocks: list[Any], questions: list[Any]) -> int:
    """Reading time of the article text and its questions: 200 words a minute, at least 1."""
    texts: list[str] = []
    for block in blocks:
        if block["type"] != "image":
            texts += [block.get("title", ""), block.get("text", ""), *block.get("items", [])]
    for item in questions:
        texts += [item["question"], item["answer"]]
    words = sum(len(text.split()) for text in texts)
    return max(1, math.ceil(words / WORDS_PER_MINUTE))
