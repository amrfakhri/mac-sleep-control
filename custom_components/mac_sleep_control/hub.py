"""One paired Mac: what it last said, and what it should do."""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
import math
import time
from typing import Any

from aiohttp.web import Request, Response

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

from .const import (
    COMMAND_LIFE,
    CONF_KEY,
    DEFAULT_SETTINGS,
    DOMAIN,
    MAX_BODY,
    MODES,
    OFFLINE_AFTER,
    POWER_COMMANDS,
)
from .protocol import MAX_SKEW, sign, verify

_LOGGER = logging.getLogger(__name__)


class Hub:
    """Holds the state of one Mac."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.data: dict[str, Any] = {}
        self.settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.revision = 0  # goes up with every change made in Home Assistant
        self.commands: list[tuple[float, int, str]] = []
        self.next_id = int(time.time() * 1000)
        self.online = False
        self.last_time = 0.0
        self._cancel_offline: Callable[[], None] | None = None
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=self.entry.title,
            manufacturer="Apple",
            model=self.data.get("model"),
            sw_version=self.data.get("macos"),
        )

    async def load(self) -> None:
        if saved := await self._store.async_load():
            self.settings.update({k: saved[k] for k in DEFAULT_SETTINGS if k in saved})
            self.revision = saved.get("revision", 0)

    async def remove_storage(self) -> None:
        await self._store.async_remove()

    @callback
    def notify(self) -> None:
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def set(self, key: str, value: Any) -> None:
        """A switch was moved in Home Assistant."""
        self.settings[key] = value
        self.revision += 1
        self._save()
        self.notify()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: {**self.settings, "revision": self.revision}, 1)

    @callback
    def command(self, text: str) -> None:
        self.next_id += 1
        self.commands.append((time.time(), self.next_id, text))

    @property
    def allow_power(self) -> bool:
        """Restart and shut down work only when switched on, on the Mac itself."""
        return bool(self.data.get("allow_power"))

    @callback
    def close(self) -> None:
        if self._cancel_offline:
            self._cancel_offline()
            self._cancel_offline = None

    @callback
    def _went_offline(self, _now: Any) -> None:
        self._cancel_offline = None
        self.online = False
        self.notify()

    @callback
    def _seen(self, online: bool) -> None:
        self.close()
        self.online = online
        if online:
            self._cancel_offline = async_call_later(self.hass, OFFLINE_AFTER, self._went_offline)

    async def handle(self, hass: HomeAssistant, webhook_id: str, request: Request) -> Response:
        """A message from the Mac. The answer carries the settings and commands."""
        if (request.content_length or 0) > MAX_BODY:
            return Response(status=413)
        body = await request.text()
        key = self.entry.data[CONF_KEY]
        stamp = request.headers.get("X-Msc-Time", "")
        if not verify(key, request.headers.get("X-Msc-Signature", ""), "mac", stamp, body):
            _LOGGER.warning("Ignored a message for %s with a wrong signature", self.entry.title)
            return Response(status=403)
        try:
            sent = float(stamp)
            message = json.loads(body)
            if not isinstance(message, dict) or not math.isfinite(sent):
                raise ValueError
        except ValueError:
            return Response(status=400)
        if abs(time.time() - sent) > MAX_SKEW:
            return self._answer(key, stamp, {"error": "clock", "time": time.time()})
        if sent <= self.last_time:
            return Response(status=409)
        self.last_time = sent
        self._take(message)

        now = time.time()
        fresh = [c for c in self.commands if now - c[0] < COMMAND_LIFE]
        self.commands = []
        return self._answer(
            key,
            stamp,
            {
                "revision": self.revision,
                "settings": self.settings,
                "commands": [
                    {"id": number, "do": text}
                    for _, number, text in fresh
                    if self.allow_power or text not in POWER_COMMANDS
                ],
            },
        )

    @staticmethod
    def _answer(key: str, stamp: str, content: dict[str, Any]) -> Response:
        text = json.dumps(content)
        return Response(
            text=text,
            content_type="application/json",
            headers={"X-Msc-Signature": sign(key, "ha", stamp, text)},
        )

    @callback
    def _update_device(self) -> None:
        registry = dr.async_get(self.hass)
        model, version = self.data.get("model"), self.data.get("macos")
        for device in dr.async_entries_for_config_entry(registry, self.entry.entry_id):
            if (device.model, device.sw_version) != (model, version):
                registry.async_update_device(device.id, model=model, sw_version=version)

    @callback
    def _take(self, message: dict[str, Any]) -> None:
        state = message.get("state")
        if isinstance(state, dict):
            if any(text.startswith("brightness:") for _, _, text in self.commands):
                state.pop("brightness", None)  # older than the slider moved here
            self.data.update(state)
            self._update_device()
        # Switches that ended on the Mac (time limit, low battery, done sleeping). Only
        # accepted when the Mac had already seen the latest change made here.
        ended = message.get("ended")
        if isinstance(ended, dict) and ended and message.get("revision") == self.revision:
            for name in ("screen_on", "sleep_after_claude"):
                if ended.get(name):
                    self.settings[name] = False
            if ended.get("mode"):
                self.settings["mode"] = MODES[0]
            self.revision += 1
            self._save()
        self._seen(not message.get("sleeping"))
        self.notify()
