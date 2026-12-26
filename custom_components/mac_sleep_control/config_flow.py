"""Pairing: give the Mac a name, then copy the code to it."""

from __future__ import annotations

import secrets
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME, CONF_WEBHOOK_ID
from homeassistant.core import callback
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import CONF_KEY, CONF_URL, DOMAIN
from .protocol import pairing_code


def _valid(url: str) -> bool:
    try:
        parsed = URL(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.host) and not parsed.user


class MacFlow(ConfigFlow, domain=DOMAIN):
    """Add a Mac."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._name = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a name and the address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            if _valid(url):
                self._name = user_input[CONF_NAME].strip() or "My Mac"
                self._data = {
                    CONF_URL: url,
                    CONF_WEBHOOK_ID: webhook.async_generate_id(),
                    CONF_KEY: secrets.token_urlsafe(32),
                }
                return await self.async_step_pair()
            errors[CONF_URL] = "invalid_url"
        try:
            default = get_url(self.hass, prefer_external=True, allow_cloud=False)
        except NoURLAvailableError:
            default = "http://homeassistant.local:8123"
        given = user_input or {CONF_NAME: "My Mac", CONF_URL: default}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=given[CONF_NAME]): str,
                    vol.Required(CONF_URL, default=given[CONF_URL]): str,
                }
            ),
            errors=errors,
        )

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the code."""
        if user_input is not None:
            return self.async_create_entry(title=self._name, data=self._data)
        return self.async_show_form(
            step_id="pair",
            data_schema=vol.Schema({}),
            description_placeholders={"code": _code(self._data)},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> MacOptions:
        return MacOptions()


class MacOptions(OptionsFlow):
    """Show the pairing code again, for example after reinstalling macOS."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({}),
            description_placeholders={"code": _code(self.config_entry.data)},
        )


def _code(data: Any) -> str:
    return pairing_code(data[CONF_URL], data[CONF_WEBHOOK_ID], data[CONF_KEY])
