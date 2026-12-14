"""The repair while the closures cannot be fetched, and its end."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir

from custom_components.swiss_trail_closures.closures import URL
from custom_components.swiss_trail_closures.const import DOMAIN
from custom_components.swiss_trail_closures.repairs import (
    ERROR_LENGTH,
    ISSUE_ID,
    SERVICE,
    SOURCES_LENGTH,
    async_get,
)

from .conftest import serve

NAME = "Trail closures near Home"


async def setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def issue(hass) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_ID)


def fail(aioclient_mock, **answer) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, **answer)


async def test_a_refresh_that_fails_is_a_repair_until_one_works(
    hass, entry, aioclient_mock, freezer
):
    serve(aioclient_mock)
    await setup(hass, entry)
    coordinator = entry.runtime_data
    assert issue(hass) is None

    # As on the morning it happened: one layer timed out.
    fail(aioclient_mock, exc=TimeoutError())
    await coordinator.async_refresh()

    found = issue(hass)
    assert found is not None
    assert not found.is_persistent
    assert not found.is_fixable
    assert found.severity is ir.IssueSeverity.WARNING
    assert found.translation_key == "service_unavailable"
    assert found.translation_placeholders == {
        "service": SERVICE,
        "sources": NAME,
        "error": "ch.astra.wanderland-sperrungen_umleitungen: TimeoutError(); "
        "keeping the closures last read",
    }

    # Failing again updates the same repair.
    fail(aioclient_mock, status=500)
    await coordinator.async_refresh()
    assert "HTTP 500" in issue(hass).translation_placeholders["error"]
    assert len(ir.async_get(hass).issues) == 1

    serve(aioclient_mock)
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert issue(hass) is None


async def test_a_setup_that_fails_is_a_repair_until_it_works(
    hass, entry, aioclient_mock
):
    fail(aioclient_mock, status=500)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert issue(hass) is not None

    serve(aioclient_mock)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert issue(hass) is None


async def test_without_the_zone_there_is_no_repair(hass, entry, site):
    hass.states.async_remove("zone.home")
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert issue(hass) is None


async def test_unloading_the_entry_ends_its_repair(hass, entry, aioclient_mock):
    serve(aioclient_mock)
    await setup(hass, entry)
    fail(aioclient_mock, status=500)
    await entry.runtime_data.async_refresh()
    assert issue(hass) is not None

    await hass.config_entries.async_unload(entry.entry_id)
    assert issue(hass) is None


async def test_removing_an_entry_that_failed_ends_its_repair(
    hass, entry, aioclient_mock
):
    fail(aioclient_mock, status=500)
    await setup(hass, entry)
    assert issue(hass) is not None

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert issue(hass) is None


async def test_the_repair_stays_until_every_entry_works(hass):
    repairs = async_get(hass)
    repairs.failed("a", "Trail closures near Home", "down")
    repairs.failed("b", "Trail closures near Work", "down too")
    assert issue(hass).translation_placeholders == {
        "service": SERVICE,
        "sources": "Trail closures near Home, Trail closures near Work",
        "error": "down too",
    }

    repairs.worked("a")
    assert issue(hass).translation_placeholders["sources"] == (
        "Trail closures near Work"
    )

    repairs.worked("b")
    assert issue(hass) is None


async def test_working_without_a_failure_changes_nothing(hass):
    async_get(hass).worked("a")
    assert issue(hass) is None


async def test_a_long_error_and_list_are_cut_short(hass):
    repairs = async_get(hass)
    for n in range(100):
        repairs.failed(str(n), f"Trail closures near zone {n:03}", "x" * 1000)

    placeholders = issue(hass).translation_placeholders
    assert len(placeholders["error"]) == ERROR_LENGTH
    assert len(placeholders["sources"]) == SOURCES_LENGTH
    assert placeholders["sources"].endswith("…")
