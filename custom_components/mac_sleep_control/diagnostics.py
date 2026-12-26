"""Download for bug reports, without the address, webhook or key."""

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_WEBHOOK_ID

from .const import CONF_KEY, CONF_URL


async def async_get_config_entry_diagnostics(hass, entry):
    hub = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_KEY, CONF_URL, CONF_WEBHOOK_ID}),
        "online": hub.online,
        "settings": hub.settings,
        "data": hub.data,
    }
