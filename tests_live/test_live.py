"""Tests against the real API: that it still answers the way it is read.

Run with the Home Assistant test plugins off, as they block the network:

    pytest -p no:homeassistant -p no:socket tests_live
"""

import aiohttp
import pytest

from custom_components.swiss_trail_closures.closures import (
    DATE,
    LANDS,
    LAYERS,
    REASONS,
    TrailClosures,
)


@pytest.fixture
async def client():
    # The system's resolver: Home Assistant's pins of aiodns and pycares need not
    # match outside it.
    connector = aiohttp.TCPConnector(resolver=aiohttp.ThreadedResolver())
    async with aiohttp.ClientSession(connector=connector) as session:
        yield TrailClosures(session)


@pytest.mark.parametrize("network", LAYERS)
async def test_every_network_has_closures_read_whole(client, network):
    closures = await client.async_get([network])
    assert closures, "no closures at all: the layer or its answer changed"
    for closure in closures:
        assert closure.closed_ways or closure.detours
        assert closure.properties.get("title_de")
        assert network in closure.networks, closure.properties.get("land")


async def test_the_reasons_and_networks_are_the_known_ones(client):
    """A new reason would be "other"; a new network, left out."""
    closures = await client.async_get(LAYERS)
    reasons = {c.properties.get("reason_de") for c in closures}
    assert reasons <= set(REASONS), reasons - set(REASONS)
    lands = {
        land.strip()
        for c in closures
        for land in str(c.properties.get("land") or "").split(",")
    }
    assert lands <= set(LANDS), lands - set(LANDS)


async def test_every_full_date_in_a_duration_is_read(client):
    """The durations are free text. The dates written out ("02.11.2026") are
    read; the vague ones ("bis Ende 2027", "bis Frühsommer 2027") on purpose
    not, as an end guessed too early would hide a closure in force."""
    closures = await client.async_get(LAYERS)
    unread = [
        c.properties.get("duration_de")
        for c in closures
        if DATE.search(c.properties.get("duration_de") or "")
        and c.dates == (None, None)
    ]
    assert not unread, unread


@pytest.mark.parametrize("network", LAYERS)
async def test_the_pages_neither_overlap_nor_skip(client, network):
    """The closures are read page by page. Some of geo.admin.ch's layers page
    unstably, repeating some features and skipping others (the municipalities'
    do): a closure skipped would be one missing."""
    features = await client._async_layer(LAYERS[network])
    ids = [feature["id"] for feature in features]
    assert len(ids) == len(set(ids))
