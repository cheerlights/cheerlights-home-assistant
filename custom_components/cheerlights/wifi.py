"""A CheerLights Wi-Fi light: its state, read every few seconds, and the changes Home Assistant makes."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, WIFI_POLL_SECONDS
from .wifi_api import LightRefused, LightUnreachable, WifiLightClient

_LOGGER = logging.getLogger(__name__)


class WifiLightCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """The light's state, as GET /api/v1/state returns it."""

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

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.client.state()
        except LightUnreachable as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unreachable",
                translation_placeholders={"host": self.client.host},
            ) from err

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
