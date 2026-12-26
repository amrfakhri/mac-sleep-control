"""Keep the screen on; sleep once when Claude has finished."""

from homeassistant.components.switch import SwitchEntity

from .entity import MacEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities(MacSwitch(entry.runtime_data, k) for k in ("screen_on", "sleep_after_claude"))


class MacSwitch(MacEntity, SwitchEntity):
    """Kept in Home Assistant, so it also works while the Mac is away."""

    @property
    def available(self) -> bool:
        return self.key != "sleep_after_claude" or bool(self.hub.data.get("claude"))

    @property
    def is_on(self) -> bool:
        return self.hub.settings[self.key]

    async def async_turn_on(self, **kwargs) -> None:
        self.hub.set(self.key, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.hub.set(self.key, False)
