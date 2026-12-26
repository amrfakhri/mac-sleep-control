"""One-time actions."""

from homeassistant.components.button import ButtonEntity

from .const import COMMANDS, POWER_COMMANDS
from .entity import MacEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(Command(entry.runtime_data, k) for k in COMMANDS)


class Command(MacEntity, ButtonEntity):
    """Sent with the Mac's next message, within about 10 seconds."""

    @property
    def available(self) -> bool:
        return self.hub.online and (self.hub.allow_power or self.key not in POWER_COMMANDS)

    async def async_press(self) -> None:
        self.hub.command(self.key)
