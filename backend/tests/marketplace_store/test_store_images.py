"""POST /platform/store/images. Storage is a fake: nothing leaves the machine."""

from __future__ import annotations

import io
import re
import threading
from datetime import datetime, timezone

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from sqlalchemy import select
from storage3.exceptions import StorageApiError

from app.core.storage import storage_client
from app.models.platform import PlatformAuditLog
from app.services.marketplace_store import images

from .conftest import PLATFORM

pytestmark = pytest.mark.asyncio
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300"><script>alert(1)</script></svg>'


class FakeStorage:
    def __init__(self):
        self.saved, self.error, self.thread = [], None, None
        self.storage = self

    def from_(self, bucket):
        self.bucket = bucket
        return self

    def upload(self, path, data, file_options):
        self.thread = threading.current_thread()
        if self.error:
            raise self.error
        self.saved.append((self.bucket, path, data, file_options))


@pytest.fixture
def storage(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(storage_client, "client", fake)
    return fake


def _picture(fmt="PNG", size=(300, 200), mode="RGB", color=(10, 20, 30), **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, format=fmt, **save)
    return out.getvalue()


async def _upload(client, headers, raw, name="a.png"):
    return await client.post(f"{PLATFORM}/images", headers=headers, files={"file": (name, raw, "image/png")})


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
async def test_pictures_are_stored_as_webp(client, owner, storage, db_session, fmt):
    res = await _upload(client, owner, _picture(fmt, size=(3000, 1500)))
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    year = datetime.now(timezone.utc).year
    assert re.fullmatch(rf"{year}/[0-9a-f-]{{36}}\.webp", data["path"])
    assert data["url"].endswith(f"/storage/v1/object/public/marketplace/{data['path']}")
    ((bucket, path, raw, options),) = storage.saved
    assert (bucket, path, options["content-type"]) == ("marketplace", data["path"], "image/webp")
    assert storage.thread is not threading.main_thread()
    with Image.open(io.BytesIO(raw)) as img:
        assert img.format == "WEBP" and img.size == (2000, 1000)
    await db_session.flush()
    audit = await db_session.scalar(select(PlatformAuditLog).where(PlatformAuditLog.target_id == data["path"]))
    assert audit.action == "store_image.uploaded"


async def test_transparency_stays_and_metadata_goes():
    with Image.open(io.BytesIO(images.process_image(_picture(mode="RGBA", color=(1, 2, 3, 0))))) as img:
        assert img.mode == "RGBA" and img.getpixel((5, 5))[3] == 0

    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    exif[0x0112] = 6  # turned by 90 degrees
    raw = _picture("JPEG", exif=exif, xmp=b"<x:xmpmeta>SecretPlace</x:xmpmeta>")
    assert b"SecretCamera" in raw and b"SecretPlace" in raw
    clean = images.process_image(raw)
    assert b"Secret" not in clean
    with Image.open(io.BytesIO(clean)) as img:
        assert img.size == (200, 300) and not img.getexif()

    info = PngInfo()
    info.add_text("Comment", "SecretNote")
    assert b"Secret" not in images.process_image(_picture(pnginfo=info))


async def test_other_files_are_refused(client, owner, storage):
    for raw in (SVG, _picture("GIF"), b"", b"not a picture", _picture("BMP")):
        res = await _upload(client, owner, raw, "a.png")
        assert res.status_code == 422, raw[:20]
    assert storage.saved == []


async def test_size_limits(client, owner, storage, monkeypatch):
    assert images.MAX_IMAGE_BYTES == 10 * 1024 * 1024
    res = await _upload(client, owner, b"x" * (images.MAX_IMAGE_BYTES + 1))
    assert res.status_code == 413 and res.json()["detail"]["code"] == "FILE_TOO_LARGE"
    monkeypatch.setattr(images, "MAX_PIXELS", 300 * 200 - 1)
    assert (await _upload(client, owner, _picture())).status_code == 422
    assert storage.saved == []


@pytest.mark.parametrize("error", [OSError("down"), StorageApiError("Bucket not found", "404", 404)])
async def test_storage_down_is_503(client, owner, storage, db_session, error):
    storage.error = error
    res = await _upload(client, owner, _picture())
    assert res.status_code == 503 and res.json()["meta"]["error"]["code"] == "STORAGE_UNAVAILABLE"
    await db_session.flush()
    audits = await db_session.scalars(select(PlatformAuditLog).where(PlatformAuditLog.target_type == "store_image"))
    assert audits.all() == []
