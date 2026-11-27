"""A CheerLights Bluetooth light, with Home Assistant playing the phone.

A Bluetooth light has no network of its own: something nearby has to write the color to it. Here that is Home
Assistant, through its own Bluetooth adapter or an ESPHome Bluetooth proxy. It keeps a connection open, writes the
CheerLights color on each change and as the color ages (the frame carries its age in minutes), and in fun mode
writes the owner's own color instead. The mode and the fun color are Home Assistant's to keep, as they are the
app's when a phone plays this part.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import ble_protocol as bp
from .colors import Color, parse_hex
from .const import CONF_FLAGS, CONF_FUN_COLOR, CONF_MODE, DEFAULT_FUN_COLOR, DOMAIN, MODE_CHEERLIGHTS, MODE_FUN
from .hub import ColorHub

_LOGGER = logging.getLogger(__name__)

RETRY_FIRST_S = 5.0
RETRY_MAX_S = 300.0
AGE_TICK = timedelta(seconds=60)  # the frame's age is in minutes


@dataclass(frozen=True, slots=True)
class BluetoothLightState:
    """What Home Assistant knows of the light, and what it chose for it."""

    connected: bool = False
    info: bp.Info | None = None
    light: bp.Light = field(default_factory=bp.Light)
    effects: tuple[bp.Effect, ...] = ()
    text: bp.Text | None = None
    mode: str = MODE_CHEERLIGHTS
    fun_color: str = DEFAULT_FUN_COLOR


class BluetoothLightCoordinator(DataUpdateCoordinator[BluetoothLightState]):
    """Holds the connection and pushes state to the entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, address: str, name: str, hub: ColorHub) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"CheerLights {name}", update_interval=None)
        self.address = address
        self.light_name = name
        self.hub = hub
        self.data = BluetoothLightState(
            mode=entry.options.get(CONF_MODE, MODE_CHEERLIGHTS),
            fun_color=entry.options.get(CONF_FUN_COLOR, DEFAULT_FUN_COLOR),
        )
        self._client: BleakClientWithServiceCache | None = None
        self._lock = asyncio.Lock()
        self._seen = asyncio.Event()
        self._disconnected = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._sequence = 0
        self._sent_reading: Any = None
        self._last_frame: bytes | None = None

    async def _async_update_data(self) -> BluetoothLightState:
        return self.data

    # --- lifecycle ---

    @callback
    def async_start(self) -> None:
        self._unsubs.append(
            bluetooth.async_register_callback(
                self.hass,
                self._on_advertisement,
                bluetooth.BluetoothCallbackMatcher(address=self.address, connectable=True),
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )
        self._unsubs.append(self.hub.coordinator.async_add_listener(self._on_color))
        self._unsubs.append(async_track_time_interval(self.hass, self._on_tick, AGE_TICK))
        self._task = self.config_entry.async_create_background_task(
            self.hass, self._connection_loop(), f"cheerlights bluetooth {self.address}"
        )

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._task is not None:
            self._task.cancel()
            self._task = None
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:
                pass

    @callback
    def _on_advertisement(self, info: bluetooth.BluetoothServiceInfoBleak, change: bluetooth.BluetoothChange) -> None:
        self._seen.set()

    @callback
    def _on_color(self) -> None:
        if self.data.mode == MODE_CHEERLIGHTS:
            self.hass.async_create_task(self._send_frame(), eager_start=True)

    @callback
    def _on_tick(self, _now: datetime) -> None:
        # The age moves on a minute, and the light shows how old the color is.
        if self.data.mode == MODE_CHEERLIGHTS:
            self.hass.async_create_task(self._send_frame(), eager_start=True)

    async def _connection_loop(self) -> None:
        delay = RETRY_FIRST_S
        while True:
            device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
            if device is None:
                self._seen.clear()
                try:
                    await asyncio.wait_for(self._seen.wait(), timeout=60)
                except TimeoutError:
                    pass
                continue
            try:
                await self._connect(device)
                delay = RETRY_FIRST_S
                await self._disconnected.wait()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: %s", self.address, err)
            self._client = None
            if self.data.connected:
                self.async_set_updated_data(replace(self.data, connected=False))
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_S)

    @callback
    def _on_disconnect(self, _client: Any) -> None:
        self._disconnected.set()

    async def _connect(self, device: BLEDevice) -> None:
        self._disconnected.clear()
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.light_name,
            disconnected_callback=self._on_disconnect,
            max_attempts=3,
        )
        self._client = client
        info = bp.parse_info(bytes(await client.read_gatt_char(bp.INFO_UUID)))
        light = bp.Light()
        effects: tuple[bp.Effect, ...] = ()
        text = None
        if info is not None and info.has_light:
            light = bp.parse_light(bytes(await client.read_gatt_char(bp.LIGHT_UUID))) or light
            effects = tuple(bp.parse_effects(bytes(await client.read_gatt_char(bp.EFFECTS_UUID))) or ())
        if info is not None and info.has_text:
            text = bp.parse_text(bytes(await client.read_gatt_char(bp.TEXT_UUID)))
        self._last_frame = None
        self.async_set_updated_data(
            replace(self.data, connected=True, info=info, light=light, effects=effects, text=text)
        )
        _LOGGER.debug("%s connected: %s", self.address, info)
        await self._send_frame()
        if info is not None:
            self._remember(info)

    @callback
    def _remember(self, info: bp.Info) -> None:
        """Keeps what the light is and has: its device shows the board and firmware, and its entities match."""
        dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.config_entry.entry_id,
            identifiers={(DOMAIN, self.config_entry.unique_id or self.config_entry.entry_id)},
            model=info.board,
            sw_version=info.firmware,
        )
        if self.config_entry.data.get(CONF_FLAGS) != info.flags:
            # Text and speed controls exist only on lights that have them, so a new set of bits reloads the entry.
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_FLAGS: info.flags}
            )
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    # --- writes ---

    async def _write(self, uuid: str, value: bytes) -> None:
        client = self._client
        if client is None or not client.is_connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_connected",
                translation_placeholders={"name": self.light_name},
            )
        async with self._lock:
            try:
                await client.write_gatt_char(uuid, value, response=True)
            except BleakError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="not_connected",
                    translation_placeholders={"name": self.light_name},
                ) from err

    def _frame(self) -> bytes | None:
        """The frame the light should show now, or None before the first CheerLights color."""
        if self.data.mode == MODE_FUN:
            color = parse_hex(self.data.fun_color) or Color((0xFF, 0x00, 0xFF))
            return bp.encode_frame(color.rgb, color.index, self._sequence, 0, False)
        state = self.hub.coordinator.data
        reading = state.reading
        if reading is None:
            return None
        if reading is not self._sent_reading:
            self._sent_reading = reading
            self._sequence = (self._sequence + 1) & 0xFFFF
        age = int((datetime.now(UTC) - reading.set_at).total_seconds() // 60)
        return bp.encode_frame(reading.color.rgb, reading.color.index, self._sequence, age, not state.status.live)

    async def _send_frame(self) -> None:
        if self._client is None or not self._client.is_connected:
            return
        frame = self._frame()
        if frame is None or frame == self._last_frame:
            return
        try:
            await self._write(bp.COLOR_UUID, frame)
        except HomeAssistantError as err:
            _LOGGER.debug("%s: frame not sent: %s", self.address, err)
            return
        self._last_frame = frame

    async def async_set_light(self, **changes: Any) -> None:
        info = self.data.info
        if info is None or not info.has_light:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_light_controls")
        if "on" in changes and not info.has_on_off:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_on_off")
        light = replace(self.data.light, **changes)
        # Only firmware that knows on and off gets the fifth byte, and only then does it read it.
        sent = light if info.has_on_off else replace(light, on=None)
        await self._write(bp.LIGHT_UUID, bp.encode_light(sent))
        self.async_set_updated_data(replace(self.data, light=light))

    async def async_set_mode(self, mode: str, fun_color: str | None = None) -> None:
        options = {**self.config_entry.options, CONF_MODE: mode}
        if fun_color is not None:
            options[CONF_FUN_COLOR] = fun_color
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)
        self._sequence = (self._sequence + 1) & 0xFFFF
        self.async_set_updated_data(
            replace(self.data, mode=mode, fun_color=options.get(CONF_FUN_COLOR, self.data.fun_color))
        )
        await self._send_frame()

    async def async_set_text(self, **changes: Any) -> None:
        if self.data.text is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_text")
        text = replace(self.data.text, refusal=0, **changes)
        await self._write(bp.TEXT_UUID, bp.encode_text(text))
        client = self._client
        kept = bp.parse_text(bytes(await client.read_gatt_char(bp.TEXT_UUID))) if client else None
        if kept is not None:
            self.async_set_updated_data(replace(self.data, text=kept))
            if kept.refusal:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="refused",
                    translation_placeholders={
                        "reason": bp.TEXT_REFUSALS.get(kept.refusal, "The light kept its words.")
                    },
                )

    async def async_identify(self) -> None:
        info = self.data.info
        if info is None or not info.has_identify:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_blink")
        await self._write(bp.IDENTIFY_UUID, bp.IDENTIFY)
