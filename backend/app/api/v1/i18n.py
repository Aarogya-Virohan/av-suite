"""Public, read-only texts for the patient pages.

``GET /i18n/public/registry``                    the languages patients may be offered
``GET /i18n/public/{version}/{lang}/{area}``     one area in one language, flat key -> text

No patient or clinic data, no database. The version in the address changes
with the files, so a browser or CDN can keep an answer for a year. A language
that is not live is not served in production; it can be opened on staging.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from app import i18n

router = APIRouter(prefix="/i18n/public")

_IMMUTABLE = "public, max-age=31536000, immutable"


@router.get("/registry")
async def get_registry(response: Response):
    response.headers["Cache-Control"] = "public, max-age=300"
    return {
        "version": i18n.version(),
        "default": i18n.DEFAULT_LANGUAGE,
        "areas": list(i18n.areas()),
        "languages": i18n.offered_languages(),
    }


@router.get("/{version}/{lang}/{area}")
async def get_texts(version: str, lang: str, area: str, response: Response):
    if lang not in i18n.offered_codes() or area not in i18n.areas():
        raise HTTPException(status_code=404, detail="Not found")
    found = i18n.texts(lang, area)
    if found is None:
        raise HTTPException(status_code=404, detail="Not found")
    # An old address still answers with today's texts, but is not kept for long.
    response.headers["Cache-Control"] = _IMMUTABLE if version == i18n.version() else "public, max-age=60"
    return found
