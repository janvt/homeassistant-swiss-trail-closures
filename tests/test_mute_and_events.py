"""Muting a closure, and the events told when closures come, change and go."""

import pytest
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.swiss_trail_closures.changes import changes
from custom_components.swiss_trail_closures.const import (
    CONF_NETWORKS,
    CONF_RADIUS,
    DOMAIN,
    EVENT_CLOSURE,
    UPDATE_INTERVAL,
)

from .conftest import TODAY, serve

SENSOR = "sensor.trail_closures_near_home"
GOSCHENEN = "geo_location.trail_closure_andermatt_goschenen"


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def read_again(hass, freezer):
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def told(events) -> list[tuple[str, str]]:
    return [(e.data["type"], e.data["title"]) for e in events]


# --- What counts as a change -------------------------------------------------


def snap(started=True, starts=None, ends=None, title="Tomasee"):
    return {"title": title, "started": started, "starts": starts, "ends": ends}


@pytest.mark.parametrize(
    ("known", "current", "expected"),
    [
        ({}, {"a": snap()}, [("started", "a")]),
        ({}, {"a": snap(started=False)}, [("reported", "a")]),
        ({"a": snap(started=False)}, {"a": snap()}, [("started", "a")]),
        (
            {"a": snap(ends="2026-12-17")},
            {"a": snap(ends="2026-12-31")},
            [("changed", "a")],
        ),
        ({"a": snap()}, {}, [("ended", "a")]),
        ({"a": snap(ends="2026-12-17")}, {"a": snap(ends="2026-12-17")}, []),
    ],
)
def test_what_is_told(known, current, expected):
    assert [(kind, key) for kind, key, _, _ in changes(known, current)] == expected


# --- Muting ------------------------------------------------------------------


async def test_a_muted_closure_is_not_counted_but_stays(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    assert hass.states.get(SENSOR).state == "5"

    await hass.services.async_call(
        DOMAIN, "mute", {"entity_id": GOSCHENEN}, blocking=True
    )
    assert hass.states.get(SENSOR).state == "4"
    assert hass.states.get(GOSCHENEN).attributes["muted"] is True
    nearby = hass.states.get(SENSOR).attributes
    assert [c["title"] for c in nearby["muted"]] == ["Andermatt-Göschenen"]
    assert "Andermatt-Göschenen" not in [c["title"] for c in nearby["closures"]]

    await hass.services.async_call(
        DOMAIN, "toggle_mute", {"entity_id": GOSCHENEN}, blocking=True
    )
    assert hass.states.get(SENSOR).state == "5"
    assert hass.states.get(GOSCHENEN).attributes["muted"] is False


async def test_a_mute_survives_a_restart_and_an_extension(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "mute", {"entity_id": GOSCHENEN}, blocking=True
    )
    await hass.config_entries.async_unload(entry.entry_id)

    def extend(properties):
        if properties["title_de"] == "Andermatt-Göschenen":
            properties["duration_de"] = "02.11.2026 – 31.05.2027"

    serve(site, extend)
    await setup(hass, entry)
    assert hass.states.get(GOSCHENEN).attributes["muted"] is True
    assert hass.states.get(SENSOR).state == "4"


# --- Events --------------------------------------------------------------------


async def test_nothing_is_told_at_first(hass, entry, site, freezer):
    """A new install, or the first read after an update to this version: all
    is new, and none of it news."""
    events = async_capture_events(hass, EVENT_CLOSURE)
    freezer.move_to(TODAY)
    await setup(hass, entry)
    await read_again(hass, freezer)
    assert events == []


async def test_a_restart_tells_nothing_new(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    events = async_capture_events(hass, EVENT_CLOSURE)
    await setup(hass, entry)
    assert events == []


async def test_a_new_closure_is_told(hass, entry, site, freezer):
    def without_tomasee(properties):
        return properties["title_de"] != "Oberalppass - Tomasee (Lai da Tuma)"

    freezer.move_to(TODAY)
    serve(site, without_tomasee)
    await setup(hass, entry)
    events = async_capture_events(hass, EVENT_CLOSURE)

    serve(site)
    await read_again(hass, freezer)
    assert told(events) == [("started", "Oberalppass - Tomasee (Lai da Tuma)")]
    (event,) = events
    assert event.data["entity_id"] == (
        "geo_location.trail_closure_oberalppass_tomasee_lai_da_tuma"
    )
    assert event.data["detour"] is True
    assert event.data["distance_km"] == 6.5
    assert event.data["muted"] is False
    assert event.data["zone"] == "zone.home"
    assert event.data["description"]


async def test_an_announced_closure_is_told_when_it_starts(hass, entry, site, freezer):
    # Andermatt-Göschenen and Göschenen-Wassen close on 2 November.
    freezer.move_to("2026-11-01T12:00:00+01:00")
    await setup(hass, entry)
    events = async_capture_events(hass, EVENT_CLOSURE)
    freezer.move_to("2026-11-02T12:00:00+01:00")
    await read_again(hass, freezer)
    assert told(events) == [
        ("started", "Andermatt-Göschenen"),
        ("started", "Göschenen-Wassen"),
    ]


async def test_an_extension_is_told_as_a_change(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    events = async_capture_events(hass, EVENT_CLOSURE)

    def extend(properties):
        if properties["title_de"] == "Andermatt-Göschenen":
            properties["duration_de"] = "02.11.2026 – 31.05.2027"

    serve(site, extend)
    await read_again(hass, freezer)
    assert told(events) == [("changed", "Andermatt-Göschenen")]
    (event,) = events
    assert (event.data["previous_ends"], event.data["ends"]) == (
        "2027-05-14",
        "2027-05-31",
    )


async def test_an_end_is_told_and_says_when_muted(hass, entry, site, freezer):
    freezer.move_to("2027-05-13T12:00:00+02:00")
    await setup(hass, entry)
    await hass.services.async_call(
        DOMAIN, "mute", {"entity_id": GOSCHENEN}, blocking=True
    )
    events = async_capture_events(hass, EVENT_CLOSURE)
    # Andermatt-Göschenen and Göschenen-Wassen end on 14 May.
    freezer.move_to("2027-05-15T12:00:00+02:00")
    await read_again(hass, freezer)
    assert sorted(told(events)) == [
        ("ended", "Andermatt-Göschenen"),
        ("ended", "Göschenen-Wassen"),
    ]
    muted = {e.data["title"]: e.data["muted"] for e in events}
    assert muted == {"Andermatt-Göschenen": True, "Göschenen-Wassen": False}


async def test_a_new_radius_is_not_news(hass, entry, site, freezer):
    """Closures leaving or entering because the radius changed have not ended
    or started."""
    freezer.move_to(TODAY)
    await setup(hass, entry)
    events = async_capture_events(hass, EVENT_CLOSURE)
    hass.config_entries.async_update_entry(
        entry, options={CONF_RADIUS: 1, CONF_NETWORKS: ["hiking"]}
    )
    await hass.async_block_till_done()
    await read_again(hass, freezer)
    assert events == []
