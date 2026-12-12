"""Lifecycle of Swiss Trail Closures."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .closures import Closure, ClosuresError, Point, TrailClosures
from .const import (
    CONF_LANGUAGE,
    CONF_NETWORKS,
    CONF_RADIUS,
    CONF_ZONE,
    DEFAULT_LANGUAGE,
    DEFAULT_NETWORKS,
    DEFAULT_RADIUS,
    DOMAIN,
    HOME_ASSISTANT,
    LOCAL,
    UPDATE_INTERVAL,
)
from .languages import LanguageAreas

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.GEO_LOCATION, Platform.SENSOR]

type ClosuresConfigEntry = ConfigEntry[ClosuresCoordinator]


@dataclass(frozen=True)
class Nearby:
    """A closure within the radius: how far, and its nearest point."""

    closure: Closure
    distance_km: float
    point: Point
    started: bool
    # The language it was reported in: the one spoken where it is.
    local_language: str


async def async_setup_entry(hass: HomeAssistant, entry: ClosuresConfigEntry) -> bool:
    coordinator = ClosuresCoordinator(
        hass, entry, await hass.async_add_executor_job(LanguageAreas.load)
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _remove_gone(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: ClosuresConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ClosuresConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def _remove_gone(
    hass: HomeAssistant, entry: ClosuresConfigEntry, coordinator: ClosuresCoordinator
) -> None:
    """Closures that ended while Home Assistant was off, or that a smaller
    radius leaves out, from the entity registry."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain != Platform.GEO_LOCATION:
            continue
        key = entity.unique_id.removeprefix(f"{entry.entry_id}_")
        if key not in coordinator.data:
            registry.async_remove(entity.entity_id)


def zone_name(hass: HomeAssistant, zone: str) -> str:
    state = hass.states.get(zone)
    return state.name if state else zone.removeprefix("zone.")


class ClosuresCoordinator(DataUpdateCoordinator[dict[str, Nearby]]):
    """Reads Switzerland's closures, and keeps those near the zone, nearest
    first, by their key."""

    config_entry: ClosuresConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ClosuresConfigEntry,
        language_areas: LanguageAreas,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = TrailClosures(async_get_clientsession(hass))
        self.language_areas = language_areas
        self.language_setting: str = entry.options.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
        self.zone: str = entry.data[CONF_ZONE]
        self.radius_km: float = entry.options.get(
            CONF_RADIUS, entry.data.get(CONF_RADIUS, DEFAULT_RADIUS)
        )
        self.networks: list[str] = entry.options.get(
            CONF_NETWORKS, entry.data.get(CONF_NETWORKS, DEFAULT_NETWORKS)
        )
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"Trail closures near {zone_name(hass, self.zone)}",
            manufacturer="FEDRO (ASTRA)",
            model="Closures and detours",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://schweizmobil.ch/en/closures-detours",
        )

    def language(self, nearby: Nearby) -> str:
        """The language to tell a closure in."""
        if self.language_setting == LOCAL:
            return nearby.local_language
        if self.language_setting == HOME_ASSISTANT:
            return self.hass.config.language
        return self.language_setting

    def centre(self) -> Point:
        """The zone's centre, read each time: a zone can be moved."""
        state = self.hass.states.get(self.zone)
        if state is None or ATTR_LATITUDE not in state.attributes:
            raise UpdateFailed(f"{self.zone} does not exist")
        return Point(
            float(state.attributes[ATTR_LATITUDE]),
            float(state.attributes[ATTR_LONGITUDE]),
        )

    async def _async_update_data(self) -> dict[str, Nearby]:
        centre = self.centre()
        try:
            closures = await self.client.async_get(self.networks)
        except ClosuresError as err:
            raise UpdateFailed(str(err)) from err
        today = dt_util.now().date()
        nearby = []
        for closure in closures:
            # The site keeps some for weeks after they end.
            if closure.ended(today):
                continue
            distance, point = closure.nearest(centre)
            if distance <= self.radius_km * 1000:
                nearby.append(
                    Nearby(
                        closure=closure,
                        distance_km=round(distance / 1000, 1),
                        point=point,
                        started=closure.started(today),
                        local_language=self.language_areas.language(closure.location),
                    )
                )
        nearby.sort(key=lambda n: n.distance_km)
        return {n.closure.key: n for n in nearby}
