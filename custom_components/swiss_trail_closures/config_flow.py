"""Config flow: around which zone, how far, and which networks."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
)

from . import zone_name
from .closures import LAYERS
from .const import (
    CONF_NETWORKS,
    CONF_RADIUS,
    CONF_ZONE,
    DEFAULT_NETWORKS,
    DEFAULT_RADIUS,
    DEFAULT_ZONE,
    DOMAIN,
)

RADIUS = NumberSelector(
    NumberSelectorConfig(
        min=1, max=100, step=1, unit_of_measurement="km", mode=NumberSelectorMode.BOX
    )
)
NETWORKS = SelectSelector(
    SelectSelectorConfig(
        options=list(LAYERS), multiple=True, translation_key="networks"
    )
)


def _settings(radius: float, networks: list[str]) -> dict:
    return {
        vol.Required(CONF_RADIUS, default=radius): RADIUS,
        vol.Required(CONF_NETWORKS, default=networks): NETWORKS,
    }


class ClosuresFlowHandler(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ClosuresOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            zone = user_input[CONF_ZONE]
            # One entry per zone: a second one would only repeat it.
            await self.async_set_unique_id(zone)
            self._abort_if_unique_id_configured()
            if self.hass.states.get(zone) is None:
                errors[CONF_ZONE] = "no_zone"
            elif not user_input[CONF_NETWORKS]:
                errors[CONF_NETWORKS] = "no_networks"
            else:
                return self.async_create_entry(
                    title=zone_name(self.hass, zone),
                    data={CONF_ZONE: zone},
                    options={
                        CONF_RADIUS: user_input[CONF_RADIUS],
                        CONF_NETWORKS: user_input[CONF_NETWORKS],
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_ZONE, default=DEFAULT_ZONE): EntitySelector(
                    EntitySelectorConfig(domain="zone")
                ),
                **_settings(DEFAULT_RADIUS, DEFAULT_NETWORKS),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )


class ClosuresOptionsFlow(OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            if user_input[CONF_NETWORKS]:
                return self.async_create_entry(data=user_input)
            errors[CONF_NETWORKS] = "no_networks"
        options = self.config_entry.options
        schema = vol.Schema(
            _settings(
                options.get(CONF_RADIUS, DEFAULT_RADIUS),
                options.get(CONF_NETWORKS, DEFAULT_NETWORKS),
            )
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )
