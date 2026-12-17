"""A private registry and private text files for language tests.

Tests that need "a language that is not live", "a right-to-left language" or
"a language with a missing file" use this, not the real registry, so adding a
real language (files, or ``live`` set to true) never breaks them. The test
languages use codes that are not in the real registry: ``aa`` (left to right,
not live), ``ab`` (right to left, not live), ``ac`` (left to right, live, no
files). The texts are copies of English and Hindi plus one tiny test file.
"""

from __future__ import annotations

import json
import shutil

import pytest

from app import i18n

TEST_LANGUAGES = [
    {"code": "en", "name": "English", "english_name": "English", "direction": "ltr", "date_locale": "en-IN", "live": True},
    {"code": "hi", "name": "Hindi-test", "english_name": "Hindi", "direction": "ltr", "date_locale": "hi-IN", "live": True},
    {"code": "aa", "name": "AA-TEST", "english_name": "Test A", "direction": "ltr", "date_locale": "en-IN", "live": False},
    {"code": "ab", "name": "AB-TEST", "english_name": "Test B", "direction": "rtl", "date_locale": "en-IN", "live": False},
    {"code": "ac", "name": "AC-TEST", "english_name": "Test C", "direction": "ltr", "date_locale": "en-IN", "live": True},
]


def _clear() -> None:
    i18n.registry.cache_clear()
    i18n._read.cache_clear()
    i18n.version.cache_clear()


@pytest.fixture
def test_registry(tmp_path, monkeypatch):
    """Swap in a private registry and private copies of the English and Hindi files."""
    real = json.loads(i18n.REGISTRY_FILE.read_text(encoding="utf-8"))
    (tmp_path / "locales").mkdir()
    for code in ("en", "hi"):
        shutil.copytree(i18n.LOCALES / code, tmp_path / "locales" / code)
    # a right-to-left test file: not a real translation, only a few keys
    (tmp_path / "locales" / "ab").mkdir()
    (tmp_path / "locales" / "ab" / "screener.json").write_text(
        json.dumps({"lang.label": "RTL-TEST", "intro.questions.other": "RTL-TEST {count} {minutes}"}), encoding="utf-8"
    )
    (tmp_path / "registry.json").write_text(
        json.dumps({"areas": real["areas"], "languages": TEST_LANGUAGES}), encoding="utf-8"
    )
    monkeypatch.setattr("app.i18n.LOCALES", tmp_path / "locales")
    monkeypatch.setattr("app.i18n.REGISTRY_FILE", tmp_path / "registry.json")
    _clear()
    yield tmp_path
    monkeypatch.undo()
    _clear()


@pytest.fixture
def staging(monkeypatch):
    monkeypatch.setattr("app.i18n.is_production", lambda: False)


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr("app.i18n.is_production", lambda: True)
