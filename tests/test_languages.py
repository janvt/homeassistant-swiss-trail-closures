"""Which language a closure was reported in, from where it is."""

import pytest

from custom_components.swiss_trail_closures.closures import Point
from custom_components.swiss_trail_closures.languages import LanguageAreas


@pytest.fixture(scope="module")
def areas():
    return LanguageAreas.load()


@pytest.mark.parametrize(
    ("place", "latitude", "longitude", "language"),
    [
        ("Andermatt", 46.6344, 8.5939, "de"),
        ("Lausanne", 46.5197, 6.6323, "fr"),
        ("Lugano", 46.0037, 8.9511, "it"),
        ("Poschiavo", 46.3245, 10.0582, "it"),
        # Both sides of the language border in Valais.
        ("Sierre", 46.2920, 7.5357, "fr"),
        ("Leuk", 46.3174, 7.6346, "de"),
        # Bilingual Fribourg / Freiburg is in the French area, Murten German.
        ("Fribourg", 46.8065, 7.1620, "fr"),
        ("Murten", 46.9283, 7.1171, "de"),
        # Romansh: reported in German.
        ("Disentis", 46.7034, 8.8523, "de"),
        ("Scuol", 46.7966, 10.2980, "de"),
    ],
)
def test_the_language_spoken_where_it_is(areas, place, latitude, longitude, language):
    assert areas.language(Point(latitude, longitude)) == language, place


@pytest.mark.parametrize(
    ("place", "latitude", "longitude", "language"),
    [
        # Lakes are no municipality's.
        ("Lake Geneva off Lausanne", 46.45, 6.62, "fr"),
        ("Lake Lucerne off Brunnen", 46.99, 8.60, "de"),
        # Just across the border, as a cross-border route may be.
        ("Vaduz, Liechtenstein", 47.1410, 9.5209, "de"),
        ("Campione d'Italia", 45.9686, 8.9714, "it"),
    ],
)
def test_outside_every_area_the_nearest(areas, place, latitude, longitude, language):
    assert areas.language(Point(latitude, longitude)) == language, place
