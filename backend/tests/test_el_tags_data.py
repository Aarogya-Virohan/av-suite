"""Checks on the Exercise Library tag data (alembic/data/el_tags_20261210.py)."""

from __future__ import annotations

import collections
import importlib.util
import pathlib

import pytest

_BACKEND = pathlib.Path(__file__).resolve().parents[1]
_DATA = _BACKEND / "alembic" / "data"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, _DATA / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TAGS = _load("el_tags_20261210")
STRUCTURE = _load("el_structure_20nov")

_rev_spec = importlib.util.spec_from_file_location("el_tags_rev_data", _BACKEND / "alembic" / "versions" / "20261210_el_tags.py")
REVISION = importlib.util.module_from_spec(_rev_spec)
_rev_spec.loader.exec_module(REVISION)
# The values every group had before revision eltags20261210 (frozen there).
BEFORE = REVISION.BEFORE

GROUPS = {
    "joint_region", "position", "movement", "equipment", "difficulty", "specialty",
    "objective", "condition", "water_property", "assistance", "age_group",
}
PROD_IDS = {row[0] for row in STRUCTURE.PROD}
NEW_IDS = {row[0] for row in STRUCTURE.NEW}
BANK_KEYS = {row[1] for row in STRUCTURE.NEW} | {row[2] for row in STRUCTURE.PROD if row[2]}
NON_BANK_IDS = {row[0] for row in STRUCTURE.PROD if not row[2]}
ALL_IDS = PROD_IDS | NEW_IDS

EXPECTED = {
    "joint_region": (24, 0, 433),
    "position": (15, 1632, 1061),
    "movement": (25, 627, 611),
    "equipment": (47, 1478, 1282),
    "difficulty": (3, 1656, 488),
    "specialty": (16, 4967, 1122),
    "objective": (26, 1946, 952),
    "condition": (20, 391, 18),
    "water_property": (0, 0, 0),
    "assistance": (3, 1656, 1003),
    "age_group": (0, 0, 0),
}


def _names(group: str) -> set[str]:
    return {name for name, _ in TAGS.VALUES[group]}


def test_known_exercise_sets():
    assert len(PROD_IDS) == 1467 and len(NEW_IDS) == 1404
    assert len(ALL_IDS) == 2871
    assert len(BANK_KEYS) == 1656
    assert len(NON_BANK_IDS) == 1215


def test_groups_are_exactly_the_eleven_filters():
    assert set(TAGS.VALUES) == GROUPS
    assert set(TAGS.COUNTS) == GROUPS
    assert set(TAGS.DEACTIVATE) == GROUPS


def test_values_unique_with_ordered_sort():
    for group, values in TAGS.VALUES.items():
        names = [name for name, _ in values]
        assert len(names) == len(set(names)), group
        assert [order for _, order in values] == list(range(len(values))), group


def test_joint_region_is_the_old_25_minus_shoulder_girdle_in_order():
    assert len(BEFORE["joint_region"]) == 25
    expected = [name for name in BEFORE["joint_region"] if name != "Shoulder girdle"]
    assert len(expected) == 24
    assert TAGS.VALUES["joint_region"] == [(name, i) for i, name in enumerate(expected)]


def test_shoulder_girdle_is_switched_off_with_no_link():
    assert TAGS.DEACTIVATE["joint_region"] == ["Shoulder girdle"]
    assert "Shoulder girdle" not in _names("joint_region")
    for links in (TAGS.BANK_LINKS, TAGS.ID_LINKS):
        assert not [row for row in links if row[2] == "Shoulder girdle"]


def test_age_group_has_no_values_and_no_links():
    assert TAGS.VALUES["age_group"] == []
    assert TAGS.COUNTS["age_group"] == {"values": 0, "bank_links": 0, "id_links": 0}
    for links in (TAGS.BANK_LINKS, TAGS.ID_LINKS):
        assert not [row for row in links if row[1] == "age_group"]
    # Every age group value in the database today is switched off.
    assert TAGS.DEACTIVATE["age_group"] == sorted(BEFORE["age_group"])
    assert TAGS.DEACTIVATE["age_group"] == ["Adult", "Child", "Infant", "Senior", "Teen"]


def test_difficulty_has_three_values():
    assert [name for name, _ in TAGS.VALUES["difficulty"]] == ["Beginner", "Intermediate", "Advanced"]


@pytest.mark.parametrize("links", ["BANK_LINKS", "ID_LINKS"])
def test_every_link_value_exists(links):
    for _, group, value in getattr(TAGS, links):
        assert group in GROUPS, group
        assert value in _names(group), (group, value)


@pytest.mark.parametrize("links", ["BANK_LINKS", "ID_LINKS"])
def test_no_duplicate_links(links):
    rows = getattr(TAGS, links)
    assert len(rows) == len(set(rows))


def test_no_domain_or_category_links():
    for _, group, _ in TAGS.BANK_LINKS + TAGS.ID_LINKS:
        assert group not in {"domain", "category"}


def test_bank_links_use_known_bank_keys():
    assert {key for key, _, _ in TAGS.BANK_LINKS} <= BANK_KEYS


def test_id_links_use_known_exercises():
    ids = {ex_id for ex_id, _, _ in TAGS.ID_LINKS}
    assert ids <= ALL_IDS
    for ex_id, group, _ in TAGS.ID_LINKS:
        if group != "joint_region":
            assert ex_id in NON_BANK_IDS, ex_id


def test_one_difficulty_per_exercise():
    seen = collections.Counter(key for key, group, _ in TAGS.BANK_LINKS + TAGS.ID_LINKS if group == "difficulty")
    assert max(seen.values()) == 1
    assert sum(1 for _, group, _ in TAGS.BANK_LINKS if group == "difficulty") == 1656


def test_deactivate_names_are_not_reused():
    for group, names in TAGS.DEACTIVATE.items():
        assert not set(names) & _names(group), group


def test_counts():
    for group, (values, bank, by_id) in EXPECTED.items():
        assert len(TAGS.VALUES[group]) == values, group
        assert sum(1 for _, g, _ in TAGS.BANK_LINKS if g == group) == bank, group
        assert sum(1 for _, g, _ in TAGS.ID_LINKS if g == group) == by_id, group
        assert TAGS.COUNTS[group] == {"values": values, "bank_links": bank, "id_links": by_id}, group
