"""One geo_location entity per closure near the zone, at its nearest point.

They come and go with the closures: one that ends, or is no longer reported,
is removed, from the entity registry too.  On a map card, show them with
`geo_location_sources: [swiss_trail_closures]`.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_platform
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from . import ClosuresConfigEntry, ClosuresCoordinator
from .closures import CLOSED, REROUTED
from .const import ATTRIBUTION, SOURCE
from .entity import describe

ICONS = {
    CLOSED: "mdi:sign-direction-remove",
    REROUTED: "mdi:sign-direction",
}
DEFAULT_ICON = "mdi:sign-direction-minus"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClosuresConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: dict[str, ClosureEvent] = {}

    # Muting a closure: it stays on the map, marked, but is not counted, and
    # its events say it is muted. For closures that last months and do not
    # matter, a trail you never take.
    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service("mute", None, "async_mute")
    platform.async_register_entity_service("unmute", None, "async_unmute")
    platform.async_register_entity_service("toggle_mute", None, "async_toggle_mute")

    @callback
    def sync() -> None:
        new = [
            ClosureEvent(coordinator, key)
            for key in coordinator.data
            if key not in entities
        ]
        for key in [key for key in entities if key not in coordinator.data]:
            entities.pop(key).async_gone()
        entities.update((entity.key, entity) for entity in new)
        if new:
            async_add_entities(new)

    sync()
    entry.async_on_unload(coordinator.async_add_listener(sync))


class ClosureEvent(CoordinatorEntity[ClosuresCoordinator], GeolocationEvent):
    """A closure, as far away as its nearest closed stretch."""

    _attr_source = SOURCE
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: ClosuresCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._gone = False
        self._read()

    @property
    def suggested_object_id(self) -> str | None:
        return f"trail_closure_{slugify(self._attr_name or self.key)}"

    @property
    def available(self) -> bool:
        return super().available and self.key in self.coordinator.data

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.key in self.coordinator.data:
            self._read()
        super()._handle_coordinator_update()

    def _read(self) -> None:
        nearby = self.coordinator.data[self.key]
        self._details = describe(nearby, self.coordinator.language(nearby))
        self._attr_name = self._details.get("title") or "Closure"
        self._attr_distance = nearby.distance_km
        self._attr_latitude = nearby.point.latitude
        self._attr_longitude = nearby.point.longitude
        self._attr_icon = ICONS.get(nearby.closure.kind, DEFAULT_ICON)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            **{
                name: value
                for name, value in self._details.items()
                if name not in ("title", "distance_km")
            },
            "muted": self.coordinator.is_muted(self.key),
        }

    async def async_mute(self) -> None:
        self.coordinator.async_set_muted(self.key, True)

    async def async_unmute(self) -> None:
        self.coordinator.async_set_muted(self.key, False)

    async def async_toggle_mute(self) -> None:
        self.coordinator.async_set_muted(
            self.key, not self.coordinator.is_muted(self.key)
        )

    @callback
    def async_gone(self) -> None:
        """The closure ended or is no longer near: away with the entity."""
        if self._gone:
            return
        self._gone = True
        registry = er.async_get(self.hass)
        if self.entity_id in registry.entities:
            registry.async_remove(self.entity_id)
        else:
            self.hass.async_create_task(self.async_remove(force_remove=True))
