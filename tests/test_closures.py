"""Reading the closures: what the lines and their texts mean."""

import datetime

import pytest

from custom_components.swiss_trail_closures.closures import (
    CLOSED,
    CLOSED_WITH_DETOUR,
    REROUTED,
    Point,
    group,
    nearest_on_line,
    parse_duration,
)

from .conftest import LATITUDE, LONGITUDE

ANDERMATT = Point(LATITUDE, LONGITUDE)
D = datetime.date


@pytest.mark.parametrize(
    ("text", "dates"),
    [
        ("02.11.2026 – 14.05.2027", (D(2026, 11, 2), D(2027, 5, 14))),
        ("1.10.2026 - 25.6.2027", (D(2026, 10, 1), D(2027, 6, 25))),
        # A start and no end, written out.
        ("30.11.2026 - bis auf Weiteres", (D(2026, 11, 30), None)),
        ("ab 01.12.2026", (D(2026, 12, 1), None)),
        # An end only.
        ("bis 31.03.2027", (None, D(2027, 3, 31))),
        ("until 31.03.2027", (None, D(2027, 3, 31))),
        # Words only: no dates rather than a guess.
        ("bis auf Weiteres", None),
        ("bis Ende 2027", None),
        ("", None),
        (None, None),
        # Not a date.
        ("31.02.2027", None),
    ],
)
def test_the_duration_is_read_where_it_has_dates(text, dates):
    assert parse_duration(text) == dates


def test_a_closure_is_its_lines_put_back_together(features):
    """A closure is a closed stretch and its detour, two lines sharing a text;
    in both layers when it closes cycling and skating. One of each, once."""
    lines = features("cycling") + features("skating")
    sierre = [c for c in group(lines) if c.properties["title_de"] == "Sierre"]
    assert len(sierre) == 1
    (sierre,) = sierre
    assert sierre.networks == {"cycling", "skating"}
    assert (len(sierre.closed_ways), len(sierre.detours)) == (1, 1)
    assert sierre.kind == CLOSED_WITH_DETOUR


def test_a_closure_keeps_its_key_when_its_lines_get_new_ids(features):
    """The lines' ids are new every day; the entities must not be."""
    lines = features("hiking")
    renumbered = [{**line, "id": line["id"] + 1000} for line in lines]
    assert {c.key for c in group(lines)} == {c.key for c in group(renumbered)}


def test_what_is_closed_is_read_from_its_lines(features):
    by_title = {c.properties["title_de"]: c for c in group(features("hiking"))}
    assert by_title["Andermatt-Göschenen"].kind == CLOSED
    assert by_title["Oberalppass - Tomasee (Lai da Tuma)"].kind == CLOSED_WITH_DETOUR
    only_detours = [
        line for line in features("hiking") if line["properties"]["label"] == "detour"
    ]
    assert {c.kind for c in group(only_detours)} == {REROUTED}


def test_texts_are_in_the_language_asked_for_or_german(features):
    (closure, *_) = group(features("hiking"))
    assert closure.text("title", "de-CH") == closure.properties["title_de"]
    assert closure.text("reason", "fr") == closure.properties["reason_fr"]
    # No Romansh: English.
    assert closure.text("reason", "rm") == closure.properties["reason_en"]
    closure.properties["abstract_en"] = ""
    assert closure.text("abstract", "en") == closure.properties["abstract_de"]


def test_falling_rocks_are_not_stone_chipping():
    """The site's English for Steinschlag is a car's paint damage."""
    (closure,) = group(
        [
            {
                "properties": {
                    "label": "closed_way",
                    "land": "wanderland",
                    "reason_de": "Steinschlag",
                    "reason_en": "Stone chipping",
                },
                "geometry": {"type": "LineString", "coordinates": [[8.6, 46.6]]},
            }
        ]
    )
    assert closure.text("reason", "en") == "Falling rocks"
    assert closure.reason == "falling_rocks"


def test_the_distance_is_to_the_nearest_point_of_the_stretch():
    """Along the line, not to its ends: a long closed trail passing by is
    near."""
    # 1 km west to 1 km east of a point 500 m north of Andermatt.
    north = LATITUDE + 0.0045
    line = (Point(north, LONGITUDE - 0.013), Point(north, LONGITUDE + 0.013))
    distance, point = nearest_on_line(ANDERMATT, line)
    assert distance == pytest.approx(500, abs=5)
    assert point.longitude == pytest.approx(LONGITUDE, abs=1e-4)
    # Its ends are about 1.1 km away.
    assert nearest_on_line(ANDERMATT, line[:1])[0] == pytest.approx(1100, abs=50)


def test_the_distances_around_andermatt(features):
    by_title = {c.properties["title_de"]: c for c in group(features("hiking"))}
    km = {
        title: round(closure.nearest(ANDERMATT)[0] / 1000, 1)
        for title, closure in by_title.items()
    }
    assert km["Andermatt-Göschenen"] == 0.8
    assert km["Oberalppass - Tomasee (Lai da Tuma)"] == 6.5
    assert km["Airolo - Stalvedro"] == 12.2


def test_a_closure_extended_or_reworded_keeps_its_key(features):
    """Extending a closure is an edit of its text: it must stay the same
    closure, keeping its entity and its mute."""
    lines = features("hiking")
    before = {c.properties["title_de"]: c.key for c in group(lines)}
    for line in lines:
        if line["properties"]["title_de"] == "Andermatt-Göschenen":
            line["properties"]["duration_de"] = "02.11.2026 – 31.05.2027"
            line["properties"]["abstract_de"] += " Verlängert."
    after = {c.properties["title_de"]: c.key for c in group(lines)}
    assert after == before


def test_one_closure_under_two_texts_is_one(features):
    """A closure of cycling and skating is in both layers; one layer edited
    before the other is still one closure."""
    cycling, skating = features("cycling"), features("skating")
    for line in skating:
        line["properties"]["duration_de"] = "bis 30.06.2027"
    sierre = [
        c for c in group(cycling + skating) if c.properties["title_de"] == "Sierre"
    ]
    assert len(sierre) == 1
    assert sierre[0].networks == {"cycling", "skating"}
    assert (len(sierre[0].closed_ways), len(sierre[0].detours)) == (1, 1)
