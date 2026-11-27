"""The color everyone shares, as one feed for the whole integration.

The color entry's entities and every Bluetooth light read the same feed. It runs while at least one of them is
loaded and stops when the last one unloads.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, replace

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .colors import parse_hex
from .const import DOMAIN
from .feed import Feed, Reading, Status

_LOGGER = logging.getLogger(__name__)

HUB_KEY: HassKey[ColorHub] = HassKey(f"{DOMAIN}_hub")
STORAGE_KEY = f"{DOMAIN}.color"
STORAGE_VERSION = 1
SAVE_DELAY_S = 10


@dataclass(frozen=True, slots=True)
class ColorState:
    """The current color, when it was set, and whether the feed is live."""

    reading: Reading | None
    status: Status


class ColorCoordinator(DataUpdateCoordinator[ColorState]):
    """Pushed to by the feed; it never polls."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass, _LOGGER, config_entry=None, name="CheerLights color", update_interval=None)
        self.data = ColorState(None, Status(False, None))

    async def _async_update_data(self) -> ColorState:
        # A refresh someone asks for, such as homeassistant.update_entity: the feed pushes, so the data is current.
        return self.data


class ColorHub:
    """Starts the feed for its first user and stops it after its last.

    The last reading is kept in Home Assistant's storage, so after a restart the sensors show it at once, and the
    same color keeps the time it was set instead of showing up in the history as a new set.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.coordinator = ColorCoordinator(hass)
        self._users = 0
        self._task: asyncio.Task[None] | None = None
        self._store: Store[dict[str, str]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)

    @callback
    def _on_reading(self, reading: Reading) -> None:
        self.coordinator.async_set_updated_data(replace(self.coordinator.data, reading=reading))
        self._store.async_delay_save(
            lambda: {"hex": reading.color.hex, "set_at": reading.set_at.isoformat()}, SAVE_DELAY_S
        )

    @callback
    def _on_status(self, status: Status) -> None:
        self.coordinator.async_set_updated_data(replace(self.coordinator.data, status=status))

    async def _async_known(self) -> Reading | None:
        stored = await self._store.async_load()
        if not stored:
            return None
        color = parse_hex(stored.get("hex", ""))
        set_at = dt_util.parse_datetime(stored.get("set_at", ""))
        return Reading(color, set_at) if color is not None and set_at is not None else None

    async def async_acquire(self) -> None:
        self._users += 1
        if self._task is None:
            known = self.coordinator.data.reading or await self._async_known()
            if known is not None and self.coordinator.data.reading is None:
                # Show the last color from the start, so a restart does not record the sensor as unavailable and
                # then the same color again, which showed in the Activity as a new set and could fire automations
                # on it. Connected stays off until the feed is live.
                self.coordinator.async_set_updated_data(replace(self.coordinator.data, reading=known))
            feed = Feed(async_get_clientsession(self.hass), self._on_reading, self._on_status, known=known)
            self._task = self.hass.async_create_background_task(feed.run(), "cheerlights color feed")

    async def async_release(self) -> None:
        self._users = max(0, self._users - 1)
        if self._users == 0 and self._task is not None:
            task, self._task = self._task, None
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
            self.coordinator.async_set_updated_data(replace(self.coordinator.data, status=Status(False, None)))


def get_hub(hass: HomeAssistant) -> ColorHub:
    hub = hass.data.get(HUB_KEY)
    if hub is None:
        hub = hass.data[HUB_KEY] = ColorHub(hass)
    return hub
