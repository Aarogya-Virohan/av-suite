"""The public, read-only patient-text route: registry and one area in one language."""

from __future__ import annotations

import pytest

from app import i18n
from tests.i18n_fixtures import production, staging, test_registry  # noqa: F401

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/i18n/public"


async def test_registry_needs_no_login_and_is_cached(client, staging, test_registry):
    res = await client.get(f"{BASE}/registry")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=300"
    body = res.json()
    assert body["default"] == "en" and body["version"] == i18n.version()
    assert set(body["areas"]) == {"screener", "booking", "whatsapp", "report", "pdf"}
    assert [lang["code"] for lang in body["languages"]] == list(i18n.language_codes())
    ab = next(lang for lang in body["languages"] if lang["code"] == "ab")
    assert ab["direction"] == "rtl" and ab["live"] is False


async def test_production_offers_only_live_languages(client, production, test_registry):
    body = (await client.get(f"{BASE}/registry")).json()
    live = [lang["code"] for lang in i18n.all_languages() if lang["live"]]
    assert [lang["code"] for lang in body["languages"]] == live == ["en", "hi", "ac"]
    version = i18n.version()
    # a language that is not live is not served in production, even with a file and a valid address
    assert (await client.get(f"{BASE}/{version}/ab/screener")).status_code == 404
    assert (await client.get(f"{BASE}/{version}/hi/screener")).status_code == 200
    # a live language with no file yet: nothing to serve
    assert (await client.get(f"{BASE}/{version}/ac/screener")).status_code == 404


async def test_production_offers_what_the_real_registry_says_is_live(client, production):
    live = [lang["code"] for lang in i18n.all_languages() if lang["live"]]
    body = (await client.get(f"{BASE}/registry")).json()
    assert [lang["code"] for lang in body["languages"]] == live


async def test_area_in_one_language_is_flat_and_kept_for_a_year(client, staging, test_registry):
    res = await client.get(f"{BASE}/{i18n.version()}/hi/booking")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.json() == i18n.texts("hi", "booking")
    assert all(isinstance(v, str) for v in res.json().values())


async def test_old_version_still_answers_with_current_texts_but_is_not_kept(client, staging, test_registry):
    res = await client.get(f"{BASE}/oldversion1/en/report")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=60"
    assert res.json() == i18n.texts("en", "report")


@pytest.mark.parametrize("path", ["xx/screener", "hi/nonsense", "aa/screener", "../hi/screener", "HI/screener"])
async def test_unknown_language_area_or_missing_file_is_404(client, staging, test_registry, path):
    assert (await client.get(f"{BASE}/{i18n.version()}/{path}")).status_code == 404


async def test_route_has_no_other_methods(client, staging, test_registry):
    assert (await client.post(f"{BASE}/registry")).status_code == 405
    assert (await client.get(f"{BASE}/registry")).status_code == 200


async def test_right_to_left_test_language_is_served_and_ordered(client, staging, test_registry):
    version = i18n.version()
    res = await client.get(f"{BASE}/{version}/ab/screener")
    assert res.status_code == 200 and res.json()["lang.label"] == "RTL-TEST"
    assert (await client.get(f"{BASE}/{version}/ab/report")).status_code == 404  # no file yet
    langs = {lang["code"]: lang for lang in (await client.get(f"{BASE}/registry")).json()["languages"]}
    assert langs["ab"]["direction"] == "rtl"
    # a missing key shows English for that key only
    assert i18n.translate("lang.label", "ab", "x") == i18n.translate("lang.label", "en", "x")


async def test_version_changes_with_the_files(test_registry):
    before = i18n.version()
    (i18n.LOCALES / "ab" / "screener.json").write_text('{"lang.label": "CHANGED"}', encoding="utf-8")
    i18n.version.cache_clear()
    assert i18n.version() != before
