"""The words of the access areas match what the area really gives."""

from app.core.access_areas import ITEMS


def test_access_area_words_say_what_the_area_gives():
    settings = ITEMS["admin"]
    assert "settings.edit" in settings.bundle and settings.description.startswith("See and change clinic settings")
    clinical = ITEMS["clinical"]
    assert clinical.bundle["analytics.my_performance"] == "own" and "Analytics" in clinical.description
