"""Telling the user in Repairs while the closures cannot be fetched.

As in the MeteoSwiss integration: one repair for the service, however many
entries fail, since when the API is down all of them do.  It lists the entries
that failed and the last error, and goes once every one of them works again.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.issue_registry import IssueSeverity

from .const import DOMAIN

SERVICE = "geo.admin.ch (api3.geo.admin.ch)"
ISSUE_ID = "unavailable_geo_admin"
# The error and the list of entries are cut to this many characters.
ERROR_LENGTH = 300
SOURCES_LENGTH = 600

DATA_REPAIRS = f"{DOMAIN}_repairs"


class Repairs:
    """The entries whose closures cannot be fetched, and the repair while
    any cannot."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        # The label of each entry that failed, by its ID.
        self._down: dict[str, str] = {}
        self._error = ""

    @callback
    def failed(self, entry_id: str, label: str, error: object) -> None:
        self._down[entry_id] = label
        self._error = str(error)[:ERROR_LENGTH]
        self._update()

    @callback
    def worked(self, entry_id: str) -> None:
        """Also for an entry unloaded or removed: its failure is no more."""
        if self._down.pop(entry_id, None) is not None:
            self._update()

    def _update(self) -> None:
        if not self._down:
            self._error = ""
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_ID)
            return
        sources = ", ".join(sorted(set(self._down.values())))
        if len(sources) > SOURCES_LENGTH:
            sources = sources[: SOURCES_LENGTH - 1] + "…"
        # The same ID: the repair is updated, not added again.
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            ISSUE_ID,
            is_fixable=False,
            is_persistent=False,
            severity=IssueSeverity.WARNING,
            translation_key="service_unavailable",
            translation_placeholders={
                "service": SERVICE,
                "sources": sources,
                "error": self._error,
            },
        )


@callback
def async_get(hass: HomeAssistant) -> Repairs:
    """The repairs shared by all entries."""
    repairs: Repairs | None = hass.data.get(DATA_REPAIRS)
    if repairs is None:
        repairs = hass.data[DATA_REPAIRS] = Repairs(hass)
    return repairs
