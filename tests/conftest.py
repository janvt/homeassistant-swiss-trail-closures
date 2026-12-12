"""Shared fixtures.

The fixtures are the API's own answers (scripts/make_fixtures.py), cut down to
the closures around Andermatt and one far one in two layers.
"""

import json
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.swiss_trail_closures import closures
from custom_components.swiss_trail_closures.closures import LAYERS, URL
from custom_components.swiss_trail_closures.const import (
    CONF_NETWORKS,
    CONF_RADIUS,
    CONF_ZONE,
    DOMAIN,
)

FIXTURES = Path(__file__).parent / "fixtures"
# Andermatt station.
LATITUDE, LONGITUDE = 46.6344, 8.5939
# The make_fixtures script's page.
PAGE = 5
# The closures' dates fit it: all of the hiking ones near Andermatt in force.
TODAY = "2026-12-12T12:00:00+01:00"


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/swiss_trail_closures."""


@pytest.fixture(autouse=True)
def _page(monkeypatch):
    monkeypatch.setattr(closures, "PAGE", PAGE)


@pytest.fixture
def features():
    """A network's lines, as the API answers them."""

    def read(network: str) -> list[dict]:
        return [
            feature
            for path in sorted(FIXTURES.glob(f"{network}-*.json"))
            for feature in json.loads(path.read_text())["results"]
        ]

    return read


@pytest.fixture
def zone(hass):
    hass.states.async_set(
        "zone.home",
        "0",
        {"latitude": LATITUDE, "longitude": LONGITUDE, "friendly_name": "Home"},
    )
    return "zone.home"


@pytest.fixture
def site(aioclient_mock):
    """The API, answering each layer's pages with the fixtures."""
    for network, layer in LAYERS.items():
        for path in sorted(FIXTURES.glob(f"{network}-*.json")):
            number = int(path.stem.rsplit("-", 1)[1])
            aioclient_mock.get(
                URL,
                params={"layers": f"all:{layer}", "offset": str(number * PAGE)},
                text=path.read_text(),
            )
    return aioclient_mock


@pytest.fixture
def entry(hass, zone):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Home",
        unique_id=zone,
        data={CONF_ZONE: zone},
        options={CONF_RADIUS: 10, CONF_NETWORKS: ["hiking"]},
    )
    entry.add_to_hass(hass)
    return entry
