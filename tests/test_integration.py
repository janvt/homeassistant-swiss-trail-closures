"""The entities, set up against the fixtures."""

from urllib.parse import parse_qs

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.swiss_trail_closures.closures import SWITZERLAND
from custom_components.swiss_trail_closures.const import (
    CONF_LANGUAGE,
    CONF_NETWORKS,
    CONF_RADIUS,
    UPDATE_INTERVAL,
)

from .conftest import LATITUDE, LONGITUDE, TODAY

SENSOR = "sensor.trail_closures_near_home"
NEAR_ANDERMATT = {
    "geo_location.trail_closure_andermatt_goschenen",
    "geo_location.trail_closure_goschenen_wassen",
    "geo_location.trail_closure_oberalppass_tomasee_lai_da_tuma",
    "geo_location.trail_closure_meien_dorfli_wassen",
    "geo_location.trail_closure_reussberucke_wassen_pfaffensprung_wiler_b_gurtnellen",
}


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def closures(hass) -> set[str]:
    return set(hass.states.async_entity_ids("geo_location"))


async def test_the_closures_near_the_zone(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    # Airolo - Stalvedro is 12.2 km away, outside the 10.
    assert closures(hass) == NEAR_ANDERMATT
    nearby = hass.states.get(SENSOR)
    assert nearby.state == "5"
    assert [c["title"] for c in nearby.attributes["closures"]][:2] == [
        "Andermatt-Göschenen",
        "Göschenen-Wassen",
    ]
    assert nearby.attributes["upcoming"] == []


async def test_a_closure_says_where_why_and_until_when(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    closure = hass.states.get("geo_location.trail_closure_andermatt_goschenen")
    assert closure.state == "0.8"
    assert closure.attributes["unit_of_measurement"] == "km"
    assert closure.attributes["source"] == "swiss_trail_closures"
    # On the closed stretch, not at Andermatt.
    assert (closure.attributes["latitude"], closure.attributes["longitude"]) != (
        LATITUDE,
        LONGITUDE,
    )
    assert closure.attributes["friendly_name"] == "Andermatt-Göschenen"
    assert closure.attributes["kind"] == "closed"
    assert closure.attributes["reason"] == "structure_closed"
    assert closure.attributes["starts"] == "2026-11-02"
    assert closure.attributes["ends"] == "2027-05-14"
    assert closure.attributes["networks"] == ["hiking"]
    assert closure.attributes["validated"] is True
    assert closure.attributes["detour"] is False
    detour = hass.states.get(
        "geo_location.trail_closure_oberalppass_tomasee_lai_da_tuma"
    )
    assert detour.attributes["kind"] == "closed_with_detour"
    assert detour.attributes["detour"] is True
    # "Until further notice": no dates.
    assert "ends" not in detour.attributes


async def test_where_you_are_never_goes_to_the_api(hass, entry, site, freezer):
    """All of Switzerland, every page of it, and the sorting done here."""
    freezer.move_to(TODAY)
    await setup(hass, entry)
    queries = [parse_qs(url.query_string) for _, url, _, _ in site.mock_calls]
    # Hiking's 9 lines take two pages of 5.
    assert [q["offset"] for q in queries] == [["0"], ["5"]]
    for query in queries:
        assert query["geometry"] == [SWITZERLAND]
        assert query["mapExtent"] == [SWITZERLAND]
        assert str(LATITUDE) not in str(query)


async def test_a_closure_announced_to_come_is_not_counted_yet(
    hass, entry, site, freezer
):
    # Andermatt-Göschenen and Göschenen-Wassen close on 2 November, the
    # Reussbrücke on the 16th.
    freezer.move_to("2026-10-25T12:00:00+02:00")
    await setup(hass, entry)
    nearby = hass.states.get(SENSOR)
    assert nearby.state == "2"
    assert [c["title"] for c in nearby.attributes["upcoming"]] == [
        "Andermatt-Göschenen",
        "Göschenen-Wassen",
        "Reussberücke Wassen-Pfaffensprung-Wiler b. Gurtnellen",
    ]
    assert nearby.attributes["upcoming"][0]["starts"] == "2026-11-02"
    # Still on the map.
    assert "geo_location.trail_closure_andermatt_goschenen" in closures(hass)


async def test_a_closure_that_ends_is_removed(hass, entry, site, freezer):
    """From the map and the registry: the site keeps some for weeks after."""
    freezer.move_to("2027-05-13T12:00:00+02:00")
    await setup(hass, entry)
    gone = "geo_location.trail_closure_andermatt_goschenen"
    registry = er.async_get(hass)
    assert gone in closures(hass)
    assert registry.async_get(gone)

    # Andermatt-Göschenen and Göschenen-Wassen end on 14 May.
    freezer.move_to("2027-05-15T12:00:00+02:00")
    async_fire_time_changed(hass)
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert gone not in closures(hass)
    assert registry.async_get(gone) is None
    # The Reussbrücke ended in March: the Oberalp's and Meien's are left.
    assert hass.states.get(SENSOR).state == "2"


async def test_the_networks_and_radius_are_the_options(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    hass.config_entries.async_update_entry(
        entry,
        options={CONF_RADIUS: 5, CONF_NETWORKS: ["cycling", "mountain_biking"]},
    )
    await setup(hass, entry)
    # Only the Oberalp and the Gotthard passes are within 5 km; named in
    # Home Assistant's language, English.
    assert closures(hass) == {
        "geo_location.trail_closure_oberalp_pass",
        "geo_location.trail_closure_gotthard_pass",
    }
    passes = hass.states.get("geo_location.trail_closure_oberalp_pass")
    assert passes.attributes["reason"] == "winter_pass_closure"
    # Cycling's closures are not validated, as hiking's are.
    assert "validated" not in passes.attributes


async def test_closures_left_out_by_a_smaller_radius_leave_the_registry(
    hass, entry, site, freezer
):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    hass.config_entries.async_update_entry(
        entry, options={CONF_RADIUS: 1, CONF_NETWORKS: ["hiking"]}
    )
    await hass.async_block_till_done()
    assert closures(hass) == {"geo_location.trail_closure_andermatt_goschenen"}
    registry = er.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {e.entity_id for e in entities if e.domain == "geo_location"} == {
        "geo_location.trail_closure_andermatt_goschenen"
    }


async def test_without_the_zone_it_retries(hass, entry, site):
    hass.states.async_remove("zone.home")
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize(
    "answer", [{"status": 500}, {"text": "<html>"}, {"text": '{"error": 1}'}]
)
async def test_when_the_api_fails_it_retries(hass, entry, aioclient_mock, answer):
    from custom_components.swiss_trail_closures.closures import URL

    aioclient_mock.get(URL, **answer)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_every_language_is_in_the_details(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    await setup(hass, entry)
    closure = hass.states.get("geo_location.trail_closure_andermatt_goschenen")
    texts = closure.attributes["texts"]
    assert set(texts) == {"de", "fr", "it", "en"}
    assert texts["de"]["reason"] == "Baute demontiert oder gesperrt"
    assert texts["fr"]["title"] and texts["it"]["description"]
    # Reported in German: Andermatt is German-speaking.
    assert closure.attributes["local_language"] == "de"
    # The sensor's list stays short.
    listed = hass.states.get(SENSOR).attributes["closures"][0]
    assert "texts" not in listed


async def test_in_the_regions_own_language(hass, entry, site, freezer):
    """Sierre is French-speaking: told in French, though Home Assistant is in
    English; the passes near Andermatt in German."""
    freezer.move_to(TODAY)
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_RADIUS: 100,
            CONF_NETWORKS: ["cycling", "skating"],
            CONF_LANGUAGE: "local",
        },
    )
    await setup(hass, entry)
    by_title = {
        state.attributes["texts"]["de"]["title"]: state
        for state in hass.states.async_all("geo_location")
    }
    sierre = by_title["Sierre"]
    assert sierre.attributes["local_language"] == "fr"
    assert (
        sierre.attributes["reason_text"] == sierre.attributes["texts"]["fr"]["reason"]
    )
    oberalp = by_title["Oberalppass"]
    assert oberalp.attributes["local_language"] == "de"
    assert oberalp.name == "Oberalppass"
    assert oberalp.attributes["reason_text"] == "Wintersperre Passtrasse"


async def test_in_a_language_chosen(hass, entry, site, freezer):
    freezer.move_to(TODAY)
    hass.config_entries.async_update_entry(
        entry, options={CONF_RADIUS: 10, CONF_NETWORKS: ["hiking"], CONF_LANGUAGE: "it"}
    )
    await setup(hass, entry)
    closure = hass.states.get("sensor.trail_closures_near_home")
    reasons = {c["reason_text"] for c in closure.attributes["closures"]}
    assert "Costruzione e manutenzione" in reasons


async def test_a_closure_without_dates_is_listed_without_them(
    hass, entry, site, freezer
):
    """ "Until further notice": no `ends`, rather than `ends: null`."""
    freezer.move_to(TODAY)
    await setup(hass, entry)
    listed = {c["title"]: c for c in hass.states.get(SENSOR).attributes["closures"]}
    assert "ends" not in listed["Oberalppass - Tomasee (Lai da Tuma)"]
    assert listed["Andermatt-Göschenen"]["ends"] == "2027-05-14"
    for closure in listed.values():
        assert None not in closure.values(), closure
