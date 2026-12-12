"""The notifications blueprint (`blueprints/trail_closure_notifications.yaml`),
run by Home Assistant itself: its templates are strict, so a key an event
lacks fails the run and nothing is sent, and only the log says so."""

import shutil
from pathlib import Path

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.swiss_trail_closures.const import DOMAIN, EVENT_CLOSURE

BLUEPRINT = Path(__file__).parent.parent / "blueprints/trail_closure_notifications.yaml"
PREFIX = "MUTE_TRAIL_CLOSURE:"


def closure(kind: str, **extra) -> dict:
    """An event as the integration fires it: every detail, None when unknown."""
    return {
        "type": kind,
        "entry_id": "entry1",
        "zone": "zone.home",
        "key": "abc123",
        "entity_id": "geo_location.trail_closure_tomasee",
        "muted": False,
        "title": "Tomasee",
        "description": "Der Weg ist wegen Steinschlag gesperrt.",
        "reason": "falling_rocks",
        "reason_text": "Steinschlag",
        "kind": "closed_with_detour",
        "detour": True,
        "networks": ["hiking"],
        "distance_km": 2.4,
        "started": kind != "reported",
        "starts": None,
        "ends": "2026-12-17",
        "duration": "bis 17.12.2026",
        **extra,
    }


@pytest.fixture
async def phones(hass, tmp_path):
    """Two phones, as the mobile app registers them, and the blueprint where
    Home Assistant looks for it."""
    hass.config.config_dir = str(tmp_path)
    folder = tmp_path / "blueprints/automation/janvt"
    folder.mkdir(parents=True)
    shutil.copy(BLUEPRINT, folder / BLUEPRINT.name)
    entry = MockConfigEntry(domain="mobile_app")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    ids = [
        registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("mobile_app", name)},
            name=name,
        ).id
        for name in ("Jan's iPhone", "iPad")
    ]
    return ids


async def automation(hass, phones, **inputs):
    """An automation from the blueprint; the calls to each phone and to mute."""
    sent = {
        name: async_mock_service(hass, "notify", name)
        for name in ("mobile_app_jan_s_iphone", "mobile_app_ipad")
    }
    muted = async_mock_service(hass, DOMAIN, "mute")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "id": "trail_alerts",
                "use_blueprint": {
                    "path": f"janvt/{BLUEPRINT.name}",
                    "input": {"phones": phones, **inputs},
                },
            }
        },
    )
    await hass.async_block_till_done()
    return sent, muted


async def fire(hass, data):
    hass.bus.async_fire(EVENT_CLOSURE, data)
    await hass.async_block_till_done()


async def test_every_phone_is_told(hass, phones):
    sent, _ = await automation(hass, phones)
    await fire(hass, closure("started"))
    for calls in sent.values():
        (call,) = calls
        assert call.data["title"] == "Trail closed: Tomasee"
        assert call.data["message"] == (
            "Steinschlag · until 17 Dec · 2.4 km away · detour signposted"
        )
        assert call.data["data"]["tag"] == "trail-closure-abc123"
        assert call.data["data"]["actions"] == [
            {"action": f"{PREFIX}geo_location.trail_closure_tomasee", "title": "Mute"}
        ]
        assert "url" not in call.data["data"]


@pytest.mark.parametrize(
    ("event", "title", "message"),
    [
        (
            closure(
                "reported", starts="2026-12-20", ends=None, duration="ab 20.12.2026"
            ),
            "Trail closure announced: Tomasee",
            "Steinschlag · from 20 Dec · 2.4 km away · detour signposted",
        ),
        (
            closure("started", ends=None, duration="bis auf Weiteres", detour=False),
            "Trail closed: Tomasee",
            "Steinschlag · bis auf Weiteres · 2.4 km away · no detour",
        ),
        (
            closure(
                "changed",
                ends="2026-12-31",
                previous_ends="2026-12-17",
                previous_starts=None,
            ),
            "Trail closure changed: Tomasee",
            "Steinschlag · now until 31 Dec (was 17 Dec) · 2.4 km away"
            " · detour signposted",
        ),
        (
            closure("ended", entity_id=None),
            "Trail open again: Tomasee",
            "No longer closed (Steinschlag) · 2.4 km away",
        ),
        (
            closure("started", reason_text=None),
            "Trail closed: Tomasee",
            "Closed · until 17 Dec · 2.4 km away · detour signposted",
        ),
    ],
)
async def test_what_is_said(hass, phones, event, title, message):
    sent, _ = await automation(hass, phones)
    await fire(hass, event)
    (call,) = sent["mobile_app_ipad"]
    assert (call.data["title"], call.data["message"]) == (title, message)


async def test_an_open_trail_has_no_mute_button(hass, phones):
    """Its entity is gone: there is nothing left to mute."""
    sent, _ = await automation(hass, phones)
    await fire(hass, closure("ended", entity_id=None))
    (call,) = sent["mobile_app_ipad"]
    assert "actions" not in call.data["data"]


@pytest.mark.parametrize(
    ("language", "title", "message"),
    [
        (
            "de",
            "Weg gesperrt: Tomasee",
            "Steinschlag · bis 17.12. · 2.4 km entfernt · Umleitung signalisiert",
        ),
        (
            "fr",
            "Chemin fermé: Tomasee",
            "Steinschlag · jusqu'au 17.12. · à 2.4 km · déviation signalée",
        ),
        (
            "it",
            "Sentiero chiuso: Tomasee",
            "Steinschlag · fino al 17.12. · a 2.4 km · deviazione segnalata",
        ),
    ],
)
async def test_in_each_language(hass, phones, language, title, message):
    sent, _ = await automation(hass, phones, language=language)
    await fire(hass, closure("started"))
    (call,) = sent["mobile_app_ipad"]
    assert (call.data["title"], call.data["message"]) == (title, message)


async def test_with_the_description_and_a_page_to_open(hass, phones):
    sent, _ = await automation(
        hass,
        phones,
        description=True,
        url="/dashboard-trails/closures",
        mute_button=False,
    )
    await fire(hass, closure("started"))
    (call,) = sent["mobile_app_ipad"]
    assert call.data["message"].endswith("\n\nDer Weg ist wegen Steinschlag gesperrt.")
    assert call.data["data"]["url"] == "/dashboard-trails/closures"
    assert call.data["data"]["clickAction"] == "/dashboard-trails/closures"
    assert "actions" not in call.data["data"]


@pytest.mark.parametrize(
    ("inputs", "left_out", "told"),
    [
        (
            {"types": ["started", "ended"]},
            closure("reported", started=False),
            closure("ended", entity_id=None),
        ),
        (
            {"networks": ["cycling"]},
            closure("started"),
            closure("started", networks=["cycling"]),
        ),
        ({"within": 2}, closure("started"), closure("started", distance_km=1.5)),
        (
            {"entry": "another"},
            closure("started"),
            closure("started", entry_id="another"),
        ),
        ({}, closure("started", muted=True), closure("started")),
    ],
)
async def test_what_is_left_out(hass, phones, inputs, left_out, told):
    """And, so that a blueprint that didn't load can't pass, what isn't."""
    sent, _ = await automation(hass, phones, **inputs)
    await fire(hass, left_out)
    assert sent["mobile_app_ipad"] == []
    await fire(hass, told)
    assert len(sent["mobile_app_ipad"]) == 1


async def test_a_closure_of_two_networks_counts_for_either(hass, phones):
    sent, _ = await automation(hass, phones, networks=["cycling"])
    await fire(hass, closure("started", networks=["hiking", "cycling"]))
    assert len(sent["mobile_app_ipad"]) == 1


async def test_the_mute_button_mutes_its_closure(hass, phones):
    _, muted = await automation(hass, phones)
    hass.bus.async_fire(
        "mobile_app_notification_action",
        {"action": f"{PREFIX}geo_location.trail_closure_tomasee"},
    )
    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    await hass.async_block_till_done()
    (call,) = muted
    assert call.data["entity_id"] == ["geo_location.trail_closure_tomasee"]
