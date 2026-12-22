"""Pictures of the store: checked, re-encoded as WebP, kept in the public bucket.

Same rules as services/exercise_photos.process_upload, but transparency is kept.
"""

from __future__ import annotations

import asyncio
import io
import logging
import uuid
from datetime import datetime, timezone

import httpx
from PIL import Image, ImageOps
from storage3.utils import StorageException

from app.exceptions import BaseAppException
from app.services.marketplace_store.content import BUCKET, image_url

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_SIDE_PX = 2000
# A small file can unpack to hundreds of megabytes. 50 megapixels is about 200 MB.
MAX_PIXELS = 50_000_000
WEBP_QUALITY = 85
FORMATS = ("JPEG", "PNG", "WEBP")


def _invalid(message: str) -> BaseAppException:
    return BaseAppException(message, "VALIDATION_ERROR", 422)


def process_image(raw: bytes) -> bytes:
    """Decode a JPG, PNG or WebP and return a clean WebP without any metadata."""
    if not raw:
        raise _invalid("The file is empty.")
    try:
        with Image.open(io.BytesIO(raw), formats=FORMATS) as img:
            if img.width * img.height > MAX_PIXELS:
                raise _invalid("This picture has too many pixels. Please choose a smaller one.")
            img.load()
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGBA" if img.has_transparency_data else "RGB")
            img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
            out = io.BytesIO()
            # Empty exif and xmp: without them Pillow may copy the XMP block over.
            img.save(out, format="WEBP", quality=WEBP_QUALITY, exif=b"", xmp=b"")
            return out.getvalue()
    except BaseAppException:
        raise
    except Exception as exc:  # not a picture, another format, truncated, too large to open
        logger.info("Store picture refused: %s", type(exc).__name__)
        raise _invalid("Use a JPG, PNG or WebP picture.") from None


def _upload(path: str, data: bytes) -> None:
    from app.core.storage import storage_client

    storage_client.client.storage.from_(BUCKET).upload(
        path,
        data,
        file_options={"content-type": "image/webp", "cache-control": "31536000", "upsert": "false"},
    )


async def save_image(raw: bytes) -> dict[str, str]:
    data = await asyncio.to_thread(process_image, raw)
    path = f"{datetime.now(timezone.utc):%Y}/{uuid.uuid4()}.webp"
    try:
        await asyncio.to_thread(_upload, path, data)
    except (StorageException, httpx.HTTPError, OSError) as exc:
        logger.warning("Store picture upload failed: %s", type(exc).__name__)
        raise BaseAppException(
            "The picture could not be saved right now. Please try again in a few minutes.",
            "STORAGE_UNAVAILABLE",
            503,
        ) from exc
    return {"path": path, "url": image_url(path)}
