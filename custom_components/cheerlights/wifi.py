"""A CheerLights Wi-Fi light: its state, read every few seconds, and the changes Home Assistant makes."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DOMAIN, WIFI_POLL_SECONDS
from .wifi_api import LightRefused, LightUnreachable, WifiLightClient

_LOGGER = logging.getLogger(__name__)

# How often the light's info (its firmware and board) is read again, besides after the light comes back.
INFO_EVERY = timedelta(minutes=10)


class WifiLightCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """The light's state, as GET /api/v1/state returns it, and its info, as GET /api/v1/info returns it."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: WifiLightClient, info: dict[str, Any]) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"CheerLights {info.get('name', client.host)}",
            update_interval=timedelta(seconds=WIFI_POLL_SECONDS),
        )
        self.client = client
        self.info = info
        self._info_read_at = dt_util.utcnow()
        self._came_back = False

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            state = await self.client.state()
        except LightUnreachable as err:
            # New firmware reboots the light, so it drops off; its info is read again once it answers.
            self._came_back = True
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"host": self.client.host},
            ) from err
        if self._came_back or dt_util.utcnow() - self._info_read_at >= INFO_EVERY:
            await self._read_info()
        return state

    async def _read_info(self) -> None:
        """Reads the light's info again; when its firmware or board changed, its device shows the new values."""
        try:
            info = await self.client.info()
        except LightUnreachable:
            return  # keeps the last info and tries again on the next poll
        self._came_back = False
        self._info_read_at = dt_util.utcnow()
        if info.get("fw") == self.info.get("fw") and info.get("board") == self.info.get("board"):
            self.info = info
            return
        _LOGGER.debug("%s now runs firmware %s on %s", self.client.host, info.get("fw"), info.get("board"))
        self.info = info
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            registry.async_update_device(device.id, sw_version=info.get("fw"), model=info.get("board"))

    async def async_apply(self, changes: dict[str, Any]) -> None:
        """Sends a change; the light answers with its whole state, which every entity then shows."""
        try:
            state = await self.client.update(changes)
        except LightRefused as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="refused", translation_placeholders={"reason": str(err)}
            ) from err
        except LightUnreachable as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"host": self.client.host},
            ) from err
        self.async_set_updated_data(state)

    async def async_identify(self) -> None:
        try:
            blinked = await self.client.identify()
        except LightUnreachable as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"host": self.client.host},
            ) from err
        if blinked is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_blink")
