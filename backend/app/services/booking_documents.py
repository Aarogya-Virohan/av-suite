"""Files on the public patient form, from upload to patient record.

Nothing a client says about a file is believed: the type is read from the first
bytes, the storage key is made here, and the original name is cleaned and used
for display only.
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass
from uuid import UUID

from app.core.storage import StorageUnavailableError, storage_client
from app.enums.document import DocumentCategory

logger = logging.getLogger(__name__)

UNSUPPORTED_FILE = "Please choose a photo or a PDF file."
EMPTY_FILE = "One of the files is empty. Please choose another file."

CATEGORY_LABELS: dict[DocumentCategory, str] = {
    DocumentCategory.MEDICAL_REPORT: "Medical report",
    DocumentCategory.X_RAY_SCAN: "X-ray or scan",
    DocumentCategory.LAB_RESULT: "Lab test",
    DocumentCategory.PRESCRIPTION: "Previous prescription",
    DocumentCategory.ID_PROOF: "ID proof",
}

# HEIC / HEIF / AVIF: "....ftyp<brand>". iPhone photos arrive like this.
_ISO_IMAGE_BRANDS = {
    b"heic": ("image/heic", "heic"),
    b"heix": ("image/heic", "heic"),
    b"hevc": ("image/heic", "heic"),
    b"hevx": ("image/heic", "heic"),
    b"mif1": ("image/heif", "heif"),
    b"msf1": ("image/heif", "heif"),
    b"avif": ("image/avif", "avif"),
}


@dataclass(frozen=True)
class FormFile:
    data: bytes
    category: DocumentCategory
    filename: str
    file_type: str
    extension: str


def sniff(data: bytes) -> tuple[str, str] | None:
    """(content type, extension) for a photo or PDF, else None. SVG is not
    accepted: it can carry script."""

    if data.startswith(b"%PDF-"):
        return "application/pdf", "pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff", "tif"
    if data.startswith(b"BM"):
        return "image/bmp", "bmp"
    if data[4:8] == b"ftyp":
        return _ISO_IMAGE_BRANDS.get(data[8:12])
    return None


def display_name(raw: str | None) -> str:
    """The client's file name, safe to show: no folders, no control characters."""

    name = re.split(r"[\\/]", raw or "")[-1]
    name = "".join(c for c in name if not unicodedata.category(c).startswith("C"))
    return name.strip(" .")[:200] or "file"


def label_for(original_filename: str, category: DocumentCategory) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", original_filename).strip()
    return (stem if stem and stem != "file" else CATEGORY_LABELS.get(category, "Document"))[:200]


def request_key(clinic_id: UUID, request_id: UUID, extension: str) -> str:
    return f"{clinic_id}/requests/{request_id}/{uuid.uuid4()}.{extension}"


def patient_key(clinic_id: UUID, patient_id: UUID, source_key: str) -> str:
    extension = source_key.rsplit(".", 1)[-1]
    return f"{clinic_id}/{patient_id}/{uuid.uuid4()}.{extension}"


async def store(key: str, data: bytes, content_type: str) -> None:
    # The Supabase client blocks, so it runs in a thread.
    await asyncio.to_thread(storage_client.upload_file, key, data, content_type)


async def copy(source: str, target: str) -> None:
    await asyncio.to_thread(storage_client.copy_file, source, target)


async def download(key: str) -> bytes:
    return await asyncio.to_thread(storage_client.download_file, key)


async def delete_strict(keys: list[str]) -> None:
    """Delete or raise: used where the files must be gone before we say so."""

    for key in keys:
        await asyncio.to_thread(storage_client.delete_file, key)


async def delete_quietly(keys: list[str]) -> None:
    """Best effort clean-up after the database already says the right thing."""

    for key in keys:
        try:
            await asyncio.to_thread(storage_client.delete_file, key)
        except StorageUnavailableError:
            logger.warning("A form file could not be removed from storage and was left behind")
