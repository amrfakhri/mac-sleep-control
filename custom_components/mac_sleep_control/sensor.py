"""Readings from the Mac."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass as Device,
    SensorEntity,
    SensorEntityDescription as Description,
    SensorStateClass as State,
)
from homeassistant.const import PERCENTAGE, UnitOfInformation, UnitOfPower

from .entity import MacEntity

NOW = State.MEASUREMENT
READINGS = (
    Description(key="battery_level", device_class=Device.BATTERY, native_unit_of_measurement=PERCENTAGE, state_class=NOW),
    Description(key="battery_state", device_class=Device.ENUM, options=["charging", "on_battery", "full", "not_charging"]),
    Description(key="battery_health", native_unit_of_measurement=PERCENTAGE, state_class=NOW),
    Description(key="power_draw", device_class=Device.POWER, native_unit_of_measurement=UnitOfPower.WATT, state_class=NOW),
    Description(key="cpu_usage", native_unit_of_measurement=PERCENTAGE, state_class=NOW),
    Description(key="memory_used", native_unit_of_measurement=PERCENTAGE, state_class=NOW),
    Description(key="storage_free", device_class=Device.DATA_SIZE, native_unit_of_measurement=UnitOfInformation.GIGABYTES, state_class=NOW),
    Description(key="started", device_class=Device.TIMESTAMP),
)
STATUS = ["normal", "always", "claude", "screen", "low_battery"]


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    hub = entry.runtime_data
    async_add_entities([Status(hub, "status"), *(Reading(hub, d) for d in READINGS)])


class Reading(MacEntity, SensorEntity):
    """One number or word."""

    def __init__(self, hub, description: Description) -> None:
        super().__init__(hub, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return self.hub.data.get(self.key) is not None

    @property
    def native_value(self):
        value = self.hub.data.get(self.key)
        if self.device_class == Device.TIMESTAMP and value is not None:
            from homeassistant.util.dt import utc_from_timestamp

            return utc_from_timestamp(value)
        if self.device_class == Device.ENUM and value not in self.options:
            return None
        return value


class Status(MacEntity, SensorEntity):
    """What the Mac does about sleep right now."""

    _attr_device_class = Device.ENUM
    _attr_options = STATUS

    @property
    def native_value(self):
        value = self.hub.data.get("status")
        return value if value in STATUS else None

    @property
    def extra_state_attributes(self):
        keys = ("claude", "claude_working", "sleep_at", "awake_until", "screen_until", "other_apps", "allow_power")
        return {k: self.hub.data.get(k) for k in keys}
