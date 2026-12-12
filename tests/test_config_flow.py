"""Setting it up, and changing its options."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.swiss_trail_closures.const import (
    CONF_LANGUAGE,
    CONF_NETWORKS,
    CONF_RADIUS,
    CONF_ZONE,
    DOMAIN,
)


async def test_a_zone_radius_and_networks(hass, zone, site):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ZONE: zone, CONF_RADIUS: 15, CONF_NETWORKS: ["hiking", "cycling"]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home"
    assert result["data"] == {CONF_ZONE: zone}
    # Home Assistant's language unless chosen.
    assert result["options"] == {
        CONF_RADIUS: 15,
        CONF_NETWORKS: ["hiking", "cycling"],
        CONF_LANGUAGE: "home_assistant",
    }


async def test_one_entry_per_zone(hass, entry, zone):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ZONE: zone, CONF_RADIUS: 5, CONF_NETWORKS: ["hiking"]}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_no_networks_is_no_closures(hass, zone):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ZONE: zone, CONF_RADIUS: 5, CONF_NETWORKS: []}
    )
    assert result["errors"] == {CONF_NETWORKS: "no_networks"}


async def test_a_zone_that_does_not_exist(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_ZONE: "zone.nowhere", CONF_RADIUS: 5, CONF_NETWORKS: ["hiking"]},
    )
    assert result["errors"] == {CONF_ZONE: "no_zone"}


async def test_the_options(hass, entry, site):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_RADIUS: 25, CONF_NETWORKS: ["mountain_biking"], CONF_LANGUAGE: "local"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_RADIUS: 25,
        CONF_NETWORKS: ["mountain_biking"],
        CONF_LANGUAGE: "local",
    }


def test_every_language_has_every_text():
    """A text missing in one language shows its raw key in that language's
    UI, and nothing else notices: the four of Switzerland's closures."""
    import json
    from pathlib import Path

    folder = Path(__file__).parent.parent / "custom_components/swiss_trail_closures"

    def keys(node, path=()):
        if isinstance(node, dict):
            return {
                k for name, value in node.items() for k in keys(value, (*path, name))
            }
        return {path}

    english = keys(json.loads((folder / "translations/en.json").read_text()))
    for language in ("de", "fr", "it"):
        found = keys(json.loads((folder / f"translations/{language}.json").read_text()))
        assert found == english, (language, sorted(english ^ found))
