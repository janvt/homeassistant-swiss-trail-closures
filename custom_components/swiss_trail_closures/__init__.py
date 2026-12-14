"""Lifecycle of Swiss Trail Closures."""

from __future__ import annotations

import datetime
import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .changes import Snapshot, changes, snapshot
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
    EVENT_CLOSURE,
    HOME_ASSISTANT,
    LOCAL,
    MUTE_KEPT,
    RETRY_INTERVAL,
    UPDATE_INTERVAL,
)
from .languages import LanguageAreas
from .repairs import async_get as async_get_repairs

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
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _remove_gone(hass, entry, coordinator)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # After the entities, so that the events can name a new closure's.
    entry.async_on_unload(coordinator.async_add_listener(coordinator.async_tell))
    coordinator.async_tell()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ClosuresConfigEntry) -> None:
    # Also one whose setup failed, and so was never unloaded.
    async_get_repairs(hass).worked(entry.entry_id)
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()


async def _async_options_updated(
    hass: HomeAssistant, entry: ClosuresConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ClosuresConfigEntry) -> bool:
    # A mute set in the last seconds is not lost to a reload.
    await entry.runtime_data.async_save()
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        # Not with async_on_unload: that also runs when the setup fails, and
        # the repair is for when it does.
        async_get_repairs(hass).worked(entry.entry_id)
    return unloaded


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
        # What was seen and what is muted, across restarts.
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}"
        )
        self._known: dict[str, Snapshot] | None = None
        self._scope: list | None = None
        # Muted closures, and when each was last seen.
        self.muted: dict[str, str] = {}
        self._to_tell: list[tuple[str, str, Snapshot, Snapshot | None]] = []
        # Reads that failed in a row: the next comes sooner (RETRY_INTERVAL).
        self.failures = 0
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

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self._known = stored.get("known")
        self._scope = stored.get("scope")
        self.muted = stored.get("muted", {})

    def _stored(self) -> dict[str, Any]:
        return {"scope": self._scope, "known": self._known, "muted": self.muted}

    def _save(self) -> None:
        self._store.async_delay_save(self._stored, 5)

    async def async_save(self) -> None:
        await self._store.async_save(self._stored())

    def is_muted(self, key: str) -> bool:
        return key in self.muted

    @callback
    def async_set_muted(self, key: str, muted: bool) -> None:
        if muted:
            self.muted[key] = dt_util.now().date().isoformat()
        else:
            self.muted.pop(key, None)
        self._save()
        self.async_update_listeners()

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
            self._failed(err)
            raise UpdateFailed(str(err)) from err
        if self.client.kept:
            # The entities stay, with the last closures read of those layers.
            self._failed(
                "; ".join(map(str, self.client.kept))
                + "; keeping the closures last read"
            )
        else:
            async_get_repairs(self.hass).worked(self.config_entry.entry_id)
            self.failures = 0
            self.update_interval = UPDATE_INTERVAL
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
        data = {n.closure.key: n for n in nearby}
        self._remember(data, today, centre)
        return data

    def _failed(self, error: object) -> None:
        """A read that failed, whole or in part: in Repairs, since Home
        Assistant logs only the first failure, and the next read sooner."""
        async_get_repairs(self.hass).failed(
            self.config_entry.entry_id, self.device_info["name"], error
        )
        self.failures += 1
        # The exponent capped: an outage of days does not overflow it.
        self.update_interval = min(
            RETRY_INTERVAL * 2 ** min(self.failures - 1, 8), UPDATE_INTERVAL
        )

    def _remember(
        self, data: dict[str, Nearby], today: datetime.date, centre: Point
    ) -> None:
        """What changed since the last read, to tell; and what is seen now."""
        from .entity import describe

        current = {
            key: snapshot(describe(nearby, self.language(nearby)))
            for key, nearby in data.items()
        }
        # A zone moved by less than about 100 m is the same zone.
        scope = [
            round(centre.latitude, 3),
            round(centre.longitude, 3),
            self.radius_km,
            sorted(self.networks),
        ]
        if self._known is not None and scope == self._scope:
            self._to_tell += changes(self._known, current)
        self._known, self._scope = current, scope
        seen = today.isoformat()
        for key in self.muted:
            if key in data:
                self.muted[key] = seen
        # A mute outlives a closure missing from a read or two, not for good.
        self.muted = {
            key: last
            for key, last in self.muted.items()
            if (today - datetime.date.fromisoformat(last)).days <= MUTE_KEPT
        }
        self._save()

    @callback
    def async_tell(self) -> None:
        """The changes of the last read, as events."""
        registry = er.async_get(self.hass)
        entry = self.config_entry
        for kind, key, closure, before in self._to_tell:
            data = {
                "type": kind,
                "entry_id": entry.entry_id,
                "zone": self.zone,
                "key": key,
                "entity_id": registry.async_get_entity_id(
                    "geo_location", DOMAIN, f"{entry.entry_id}_{key}"
                ),
                "muted": self.is_muted(key),
                **closure,
            }
            if before is not None:
                data["previous_starts"] = before.get("starts")
                data["previous_ends"] = before.get("ends")
            self.hass.bus.async_fire(EVENT_CLOSURE, data)
        self._to_tell = []
