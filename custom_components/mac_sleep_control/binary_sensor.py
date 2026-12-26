"""Is the Mac awake and connected?"""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import MacEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Online(entry.runtime_data, "online")])


class Online(MacEntity, BinarySensorEntity):
    """Off while the Mac sleeps or is away."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool:
        return self.hub.online
