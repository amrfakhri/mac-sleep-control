"""Mac Sleep Control: keep a Mac awake or put it to sleep from Home Assistant."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID, CONF_WEBHOOK_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, VERSION
from .hub import Hub

type MacConfigEntry = ConfigEntry[Hub]

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]
CARD_URL = f"/{DOMAIN}/mac-sleep-card.js"
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the card and register the timer action."""
    card = Path(__file__).parent / "frontend" / "mac-sleep-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), False)])
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")

    async def sleep_in(call: ServiceCall) -> None:
        device = dr.async_get(hass).async_get(call.data[ATTR_DEVICE_ID])
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            if device and entry.entry_id in device.config_entries:
                entry.runtime_data.command(f"sleep_in:{call.data['minutes']}")
                return
        raise ServiceValidationError("That device is not a Mac set up with Mac Sleep Control")

    hass.services.async_register(
        DOMAIN,
        "sleep_in",
        sleep_in,
        vol.Schema(
            {
                vol.Required(ATTR_DEVICE_ID): cv.string,
                vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(1, 1440)),
            }
        ),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MacConfigEntry) -> bool:
    """Set up one Mac."""
    hub = Hub(hass, entry)
    await hub.load()
    entry.runtime_data = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    webhook.async_register(
        hass, DOMAIN, entry.title, entry.data[CONF_WEBHOOK_ID], hub.handle, allowed_methods=["POST"]
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MacConfigEntry) -> bool:
    """Stop listening to one Mac."""
    webhook.async_unregister(hass, entry.data[CONF_WEBHOOK_ID])
    entry.runtime_data.close()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: MacConfigEntry) -> None:
    """Forget the saved switches."""
    await Hub(hass, entry).remove_storage()
