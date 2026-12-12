"""How many closures there are near the zone, and which."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import ClosuresConfigEntry, ClosuresCoordinator
from .const import ATTRIBUTION
from .entity import describe

# The attributes of each closure in the list: enough to tell them apart and to
# know whether to go; the rest is on its geo_location entity.
LISTED = ("title", "distance_km", "kind", "reason", "reason_text", "networks")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClosuresConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([NearbySensor(entry.runtime_data)])


class NearbySensor(CoordinatorEntity[ClosuresCoordinator], SensorEntity):
    """The closures in force near the zone; those announced to come apart."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_attribution = ATTRIBUTION

    def __init__(self, coordinator: ClosuresCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_nearby"
        self._attr_device_info = coordinator.device_info

    @property
    def native_value(self) -> int:
        """The closures in force, those muted left out."""
        return sum(
            1
            for key, n in self.coordinator.data.items()
            if n.started and not self.coordinator.is_muted(key)
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        current, upcoming, muted = [], [], []
        for key, nearby in self.coordinator.data.items():
            details = describe(nearby, self.coordinator.language(nearby))
            # When those in force end, when those to come start: left out, as
            # on the closures' own entities, when the duration gives no date.
            date = "ends" if nearby.started else "starts"
            listed = {
                name: details[name] for name in (*LISTED, date) if name in details
            }
            if self.coordinator.is_muted(key):
                muted.append(listed)
            else:
                (current if nearby.started else upcoming).append(listed)
        return {
            "radius_km": self.coordinator.radius_km,
            "networks": self.coordinator.networks,
            "closures": current,
            "upcoming": upcoming,
            "muted": muted,
        }
