"""Time limits and the screen brightness."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime

from .entity import MacEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    hub = entry.runtime_data
    async_add_entities([Limit(hub, "awake_limit"), Limit(hub, "screen_limit"), Brightness(hub, "brightness")])


class Limit(MacEntity, NumberEntity):
    """Hours; 0 means no limit."""

    _attr_native_min_value = 0
    _attr_native_max_value = 24
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self):
        return self.hub.settings[self.key]

    async def async_set_native_value(self, value: float) -> None:
        self.hub.set(self.key, value)


class Brightness(MacEntity, NumberEntity):
    """The built-in screen; 0 switches its light off."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = PERCENTAGE

    @property
    def available(self) -> bool:
        return self.hub.online and self.hub.data.get("brightness") is not None

    @property
    def native_value(self):
        return self.hub.data.get("brightness")

    async def async_set_native_value(self, value: float) -> None:
        self.hub.command(f"brightness:{int(value)}")
        self.hub.data["brightness"] = int(value)
        self.hub.notify()
