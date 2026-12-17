"""The public, read-only patient-text route: registry and one area in one language."""

from __future__ import annotations

import json
import shutil

import pytest

from app import i18n

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/i18n/public"


def _clear():
    i18n.registry.cache_clear()
    i18n._read.cache_clear()
    i18n.version.cache_clear()


@pytest.fixture
def staging(monkeypatch):
    monkeypatch.setattr("app.i18n.is_production", lambda: False)


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr("app.i18n.is_production", lambda: True)


@pytest.fixture
def rtl_test_language(tmp_path, monkeypatch):
    """A copy of the files plus a tiny right-to-left test language (not a real translation)."""
    shutil.copytree(i18n.LOCALES, tmp_path / "locales")
    reg = json.loads(i18n.REGISTRY_FILE.read_text(encoding="utf-8"))
    (tmp_path / "registry.json").write_text(json.dumps(reg), encoding="utf-8")
    (tmp_path / "locales" / "ur").mkdir()
    (tmp_path / "locales" / "ur" / "screener.json").write_text(
        json.dumps({"lang.label": "RTL-TEST", "intro.questions.other": "RTL-TEST {count} {minutes}"}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.i18n.LOCALES", tmp_path / "locales")
    monkeypatch.setattr("app.i18n.REGISTRY_FILE", tmp_path / "registry.json")
    _clear()
    yield
    monkeypatch.undo()
    _clear()


async def test_registry_needs_no_login_and_is_cached(client, staging):
    res = await client.get(f"{BASE}/registry")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=300"
    body = res.json()
    assert body["default"] == "en" and body["version"] == i18n.version()
    assert set(body["areas"]) == {"screener", "booking", "whatsapp", "report"}
    assert [lang["code"] for lang in body["languages"]] == list(i18n.language_codes())
    ur = next(lang for lang in body["languages"] if lang["code"] == "ur")
    assert ur["direction"] == "rtl" and ur["live"] is False


async def test_production_offers_only_live_languages(client, production):
    body = (await client.get(f"{BASE}/registry")).json()
    assert [lang["code"] for lang in body["languages"]] == ["en", "hi"]
    # a language that is not live is not served in production, even with a valid address
    assert (await client.get(f"{BASE}/{i18n.version()}/ur/screener")).status_code == 404
    assert (await client.get(f"{BASE}/{i18n.version()}/hi/screener")).status_code == 200


async def test_area_in_one_language_is_flat_and_kept_for_a_year(client, staging):
    res = await client.get(f"{BASE}/{i18n.version()}/hi/booking")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.json() == i18n.texts("hi", "booking")
    assert all(isinstance(v, str) for v in res.json().values())


async def test_old_version_still_answers_with_current_texts_but_is_not_kept(client, staging):
    res = await client.get(f"{BASE}/oldversion1/en/report")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=60"
    assert res.json() == i18n.texts("en", "report")


@pytest.mark.parametrize("path", ["xx/screener", "hi/nonsense", "bn/screener", "../hi/screener", "HI/screener"])
async def test_unknown_language_area_or_missing_file_is_404(client, staging, path):
    assert (await client.get(f"{BASE}/{i18n.version()}/{path}")).status_code == 404


async def test_route_works_without_clinic_header_and_has_no_other_methods(client, staging):
    assert (await client.post(f"{BASE}/registry")).status_code == 405
    assert (await client.get(f"{BASE}/registry")).status_code == 200


async def test_right_to_left_test_language_is_served_and_ordered(client, staging, rtl_test_language):
    version = i18n.version()
    res = await client.get(f"{BASE}/{version}/ur/screener")
    assert res.status_code == 200 and res.json()["lang.label"] == "RTL-TEST"
    assert (await client.get(f"{BASE}/{version}/ur/report")).status_code == 404  # no file yet
    langs = {lang["code"]: lang for lang in (await client.get(f"{BASE}/registry")).json()["languages"]}
    assert langs["ur"]["direction"] == "rtl"
    # a missing key shows English for that key only
    assert i18n.translate("lang.label", "ur", "x") == i18n.translate("lang.label", "en", "x")


async def test_version_changes_with_the_files(rtl_test_language):
    before = i18n.version()
    (i18n.LOCALES / "ur" / "screener.json").write_text('{"lang.label": "CHANGED"}', encoding="utf-8")
    i18n.version.cache_clear()
    assert i18n.version() != before
