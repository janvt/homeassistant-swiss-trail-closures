"""A layer that cannot be read keeps the closures last read from it."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.swiss_trail_closures.closures import LAYERS
from custom_components.swiss_trail_closures.const import (
    CONF_NETWORKS,
    CONF_RADIUS,
    CYCLING,
    DOMAIN,
    EVENT_CLOSURE,
    HIKING,
    RETRY_INTERVAL,
)
from custom_components.swiss_trail_closures.repairs import ISSUE_ID

from .conftest import TODAY, serve

SENSOR = "sensor.trail_closures_near_home"


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def error(hass) -> str | None:
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID)
    return issue.translation_placeholders["error"] if issue else None


def without_tomasee(properties):
    return properties["title_de"] != "Oberalppass - Tomasee (Lai da Tuma)"


async def test_a_layer_that_times_out_keeps_its_closures(
    hass, entry, aioclient_mock, freezer
):
    freezer.move_to(TODAY)
    serve(aioclient_mock)
    await setup(hass, entry)
    before = hass.states.get(SENSOR)
    closures = set(hass.states.async_entity_ids("geo_location"))
    events = async_capture_events(hass, EVENT_CLOSURE)

    serve(aioclient_mock, failing={HIKING})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    after = hass.states.get(SENSOR)
    assert after.state == before.state == "5"
    assert after.attributes["upcoming"] == before.attributes["upcoming"]
    assert after.attributes["muted"] == before.attributes["muted"]
    assert set(hass.states.async_entity_ids("geo_location")) == closures
    # Nothing ended: the closures are the same as before.
    assert events == []
    assert error(hass) == (
        f"{LAYERS[HIKING]}: TimeoutError(); keeping the closures last read"
    )
    assert entry.runtime_data.update_interval == RETRY_INTERVAL

    serve(aioclient_mock)
    await entry.runtime_data.async_refresh()
    assert error(hass) is None


async def test_the_layers_that_work_are_still_read(
    hass, entry, aioclient_mock, freezer
):
    hass.config_entries.async_update_entry(
        entry, options={CONF_RADIUS: 10, CONF_NETWORKS: [HIKING, CYCLING]}
    )
    freezer.move_to(TODAY)
    serve(aioclient_mock)
    await setup(hass, entry)
    assert hass.states.get(SENSOR).state == "8"

    serve(aioclient_mock, without_tomasee, failing={CYCLING})
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    # Hiking read again without Tomasee; cycling's three kept.
    assert hass.states.get(SENSOR).state == "7"
    assert error(hass).startswith(f"{LAYERS[CYCLING]}: TimeoutError()")


async def test_a_layer_never_read_fails_the_read(hass, entry, aioclient_mock):
    serve(aioclient_mock, failing={HIKING})
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert error(hass) == f"{LAYERS[HIKING]}: TimeoutError()"
