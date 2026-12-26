"""The sleep mode."""

from homeassistant.components.select import SelectEntity

from .const import MODES
from .entity import MacEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Mode(entry.runtime_data, "mode")])


class Mode(MacEntity, SelectEntity):
    """Normal, awake while Claude works, or always awake."""

    _attr_options = MODES

    @property
    def current_option(self) -> str:
        return self.hub.settings["mode"]

    async def async_select_option(self, option: str) -> None:
        self.hub.set("mode", option)
