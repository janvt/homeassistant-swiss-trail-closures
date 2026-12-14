"""After a read that failed, the next comes sooner."""

import datetime

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.swiss_trail_closures.closures import URL
from custom_components.swiss_trail_closures.const import (
    RETRY_INTERVAL,
    UPDATE_INTERVAL,
)

from .conftest import serve


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def fail(aioclient_mock) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, exc=TimeoutError())


async def test_each_failure_waits_twice_as_long_up_to_the_interval(
    hass, entry, aioclient_mock
):
    serve(aioclient_mock)
    await setup(hass, entry)
    coordinator = entry.runtime_data
    assert coordinator.update_interval == UPDATE_INTERVAL

    fail(aioclient_mock)
    waits = []
    for _ in range(7):
        await coordinator.async_refresh()
        waits.append(coordinator.update_interval)
    assert waits == [
        datetime.timedelta(minutes=15),
        datetime.timedelta(minutes=30),
        datetime.timedelta(hours=1),
        datetime.timedelta(hours=2),
        UPDATE_INTERVAL,
        UPDATE_INTERVAL,
        UPDATE_INTERVAL,
    ]

    serve(aioclient_mock)
    await coordinator.async_refresh()
    assert coordinator.update_interval == UPDATE_INTERVAL
    assert coordinator.failures == 0


async def test_a_long_outage_does_not_overflow(hass, entry, aioclient_mock):
    serve(aioclient_mock)
    await setup(hass, entry)
    coordinator = entry.runtime_data
    coordinator.failures = 1000

    fail(aioclient_mock)
    await coordinator.async_refresh()
    assert coordinator.update_interval == UPDATE_INTERVAL


async def test_the_api_is_read_again_15_minutes_after_a_timeout(
    hass, entry, aioclient_mock, freezer
):
    serve(aioclient_mock)
    await setup(hass, entry)
    fail(aioclient_mock)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    serve(aioclient_mock)
    freezer.tick(RETRY_INTERVAL + datetime.timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.call_count > 0
    assert entry.runtime_data.failures == 0
    assert entry.runtime_data.update_interval == UPDATE_INTERVAL
