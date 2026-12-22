"""CI check of every patient-text file (app/i18n).

For each language in the registry and each area: no unknown keys, the same
{placeholders} as English, no blank text. A language with no files yet passes.
Also: the English copies inside the two frontends are the backend's English
files, the shared runtime and menu are identical in both apps, and the
translator guide lists every English key.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import i18n
from app.i18n import HERE, LOCALES

REPO = Path(__file__).resolve().parents[2]
PLURAL = re.compile(r"\.(zero|one|two|few|many|other)$")
CATEGORIES = {"zero", "one", "two", "few", "many", "other"}
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))


def check_files(root: Path, languages: list[str], areas: list[str], english: dict[str, dict[str, str]]) -> list[str]:
    """Problems found in the files of ``languages`` under ``root`` (empty list = all good)."""
    problems: list[str] = []
    for code in languages:
        folder = root / code
        if not folder.is_dir():
            continue  # a language with no files yet is fine
        for path in sorted(folder.glob("*.json")):
            area = path.stem
            where = f"{code}/{path.name}"
            if area not in areas:
                problems.append(f"{where}: unknown area")
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                problems.append(f"{where}: not valid JSON ({exc})")
                continue
            if not isinstance(data, dict):
                problems.append(f"{where}: must be a flat key -> text object")
                continue
            en = english[area]
            for key, value in data.items():
                if not isinstance(value, str):
                    problems.append(f"{where}: {key} is not text")
                    continue
                if not value.strip():
                    problems.append(f"{where}: {key} is blank")
                plural_variant = PLURAL.search(key) and (PLURAL.sub(".other", key) in en)
                if key in en:
                    expected = placeholders(en[key])
                    if placeholders(value) != expected:
                        problems.append(f"{where}: {key} placeholders {sorted(placeholders(value))} != {sorted(expected)}")
                elif plural_variant:
                    allowed = placeholders(en[PLURAL.sub(".other", key)])
                    extra = placeholders(value) - allowed
                    if extra:
                        problems.append(f"{where}: {key} has placeholders {sorted(extra)} that English does not have")
                else:
                    problems.append(f"{where}: unknown key {key}")
    return problems


def english_files() -> dict[str, dict[str, str]]:
    return {area: json.loads((LOCALES / "en" / f"{area}.json").read_text(encoding="utf-8")) for area in i18n.areas()}


def test_registry_shape():
    reg = json.loads((HERE / "registry.json").read_text(encoding="utf-8"))
    assert set(reg["areas"]) == {"screener", "booking", "whatsapp", "report", "pdf"}
    codes = [entry["code"] for entry in reg["languages"]]
    # the 18 planned languages stay, in this order; a later language may be added at the end
    assert codes[:18] == "en hi bn mr te ta gu ur kn or ml pa as ne ar ru es fr".split()
    assert len(codes) == len(set(codes))
    for entry in reg["languages"]:
        assert set(entry) == {"code", "name", "english_name", "direction", "date_locale", "live"}
        assert entry["direction"] in ("ltr", "rtl")
        assert isinstance(entry["live"], bool)
        assert entry["name"].strip() and entry["english_name"].strip() and entry["date_locale"].strip()
    by_code = {e["code"]: e for e in reg["languages"]}
    assert by_code["en"]["live"] and by_code["hi"]["live"]
    assert {c for c, e in by_code.items() if e["direction"] == "rtl"} >= {"ur", "ar"}


def live_files_problems(root: Path, languages: list[dict], areas: list[str]) -> list[str]:
    """One message per live language that lacks the file of an area; it names both."""
    return [
        f"language {entry['code']} is live but has no file {area}.json"
        for entry in languages
        if entry["live"]
        for area in areas
        if not (root / entry["code"] / f"{area}.json").is_file()
    ]


def test_every_live_language_has_all_five_files():
    assert live_files_problems(LOCALES, i18n.all_languages(), list(i18n.areas())) == []


def test_the_live_files_check_names_language_and_file(tmp_path):
    languages = [
        {"code": "ac", "live": True},
        {"code": "aa", "live": False},  # not live: no files needed
    ]
    (tmp_path / "ac").mkdir()
    (tmp_path / "ac" / "screener.json").write_text("{}", encoding="utf-8")
    problems = live_files_problems(tmp_path, languages, ["screener", "booking"])
    assert problems == ["language ac is live but has no file booking.json"]


def test_date_locales_use_latin_digits():
    reg = json.loads((HERE / "registry.json").read_text(encoding="utf-8"))
    for entry in reg["languages"]:
        if entry["code"] in ("bn", "mr", "as", "ne", "ur"):
            assert entry["date_locale"].endswith("-u-nu-latn"), entry["code"]


def test_only_registry_languages_have_files():
    folders = {p.name for p in LOCALES.iterdir() if p.is_dir()}
    assert folders <= set(i18n.language_codes()), folders - set(i18n.language_codes())


def test_every_language_file_passes():
    problems = check_files(LOCALES, list(i18n.language_codes()), list(i18n.areas()), english_files())
    assert problems == []


def test_english_is_complete_and_plural_keys_have_other():
    for area, data in english_files().items():
        assert data, area
        for key, value in data.items():
            assert value.strip(), f"en/{area}: {key} is blank"
            suffix = PLURAL.search(key)
            if suffix and suffix.group(1) != "other":
                assert PLURAL.sub(".other", key) in data, f"{key} needs a .other"


def test_a_language_without_files_passes(tmp_path):
    assert check_files(tmp_path, ["bn", "ar"], list(i18n.areas()), english_files()) == []


def test_the_check_catches_mistakes(tmp_path):
    english = {"screener": {"a": "Hello {name}", "n.other": "{count} items"}, "report": {}, "booking": {}, "whatsapp": {}, "pdf": {}}
    folder = tmp_path / "xx"
    folder.mkdir()
    (folder / "screener.json").write_text(
        json.dumps({"a": "Namaste {nam}", "b": "x", "n.few": "{count} {extra}", "n.one": "  "}), encoding="utf-8"
    )
    (folder / "other.json").write_text("{}", encoding="utf-8")
    problems = check_files(tmp_path, ["xx"], list(i18n.areas()), english)
    text = "\n".join(problems)
    assert "unknown key b" in text
    assert "a placeholders" in text
    assert "n.few has placeholders ['extra']" in text
    assert "n.one is blank" in text
    assert "other.json: unknown area" in text
    # right-to-left test file (not a real translation): the same rules apply
    (folder / "other.json").unlink()
    (folder / "screener.json").write_text(json.dumps({"a": "RTL-TEST {name}", "n.other": "RTL-TEST {count}"}), encoding="utf-8")
    assert check_files(tmp_path, ["xx"], list(i18n.areas()), english) == []


def test_frontend_english_copies_are_the_backend_files():
    pairs = {
        "frontend/psychosocial/src/lib/i18n/en/screener.json": "screener",
        "frontend/psychosocial/src/lib/i18n/en/report.json": "report",
        "frontend/psychosocial/src/lib/i18n/en/whatsapp.json": "whatsapp",
        "frontend/crm/src/lib/i18n/en/booking.json": "booking",
        "frontend/posture-tool/src/lib/i18n/en/whatsapp.json": "whatsapp",
    }
    for rel, area in pairs.items():
        assert json.loads((REPO / rel).read_text(encoding="utf-8")) == english_files()[area], rel


def test_runtime_and_menu_are_identical_in_both_apps():
    for name in ("runtime.ts", "LanguageMenu.tsx", "LanguageMenu.test.tsx"):
        a = (REPO / "frontend/psychosocial/src/lib/i18n" / name).read_bytes()
        b = (REPO / "frontend/crm/src/lib/i18n" / name).read_bytes()
        assert a == b, f"{name} differs between psychosocial and crm"


def test_translator_guide_lists_every_english_key():
    guide = (HERE / "TRANSLATORS.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\* `([^`]+)`:", guide, flags=re.M))
    for area, data in english_files().items():
        missing = set(data) - listed
        assert not missing, f"{area}: not in TRANSLATORS.md: {sorted(missing)}"
    assert listed <= {k for d in english_files().values() for k in d}, "the guide lists a key that does not exist"
    assert "Sensitive" in guide and "Length limits" in guide


def test_no_other_language_list_is_left_in_the_code():
    root = REPO / "backend/app"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "_DICTIONARIES" not in text and "SUPPORTED_LANGUAGES" not in text, path
    assert not (REPO / "frontend/psychosocial/src/lib/i18n/hi.ts").exists()
    assert not (REPO / "frontend/crm/src/lib/i18n/hi.ts").exists()
