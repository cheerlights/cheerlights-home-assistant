"""A Bluetooth light: found by its service UUID, then fed the color by Home Assistant as the app would feed it."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Generator
from datetime import timedelta
from unittest.mock import patch

import pytest
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from homeassistant import config_entries
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr

from custom_components.cheerlights import ble_protocol as bp
from custom_components.cheerlights.const import DOMAIN

from .conftest import SET_AT
from .fake_lights import LED_EFFECTS, FakeGattLight

ADDRESS = "AA:BB:CC:DD:EE:01"
LIGHT = "light.cl_ee01"


def _service_info() -> BluetoothServiceInfoBleak:
    device = BLEDevice(ADDRESS, "CL-EE01", None)
    adv = AdvertisementData("CL-EE01", {}, {}, [bp.SERVICE_UUID], None, -60, ())
    return BluetoothServiceInfoBleak(
        "CL-EE01", ADDRESS, -60, {}, {}, [bp.SERVICE_UUID], "local", device, adv, True, time.monotonic(), None
    )


class Radio:
    """The lights in range: each connect gets the light at that address, if it is there."""

    def __init__(self) -> None:
        self.lights: dict[str, FakeGattLight] = {}
        self.connects = 0
        self.on_disconnect = None

    async def establish_connection(self, _cls, device: BLEDevice, _name: str, disconnected_callback=None, **_kw):
        light = self.lights.get(device.address)
        if light is None:
            from bleak.exc import BleakError

            raise BleakError("not in range")
        self.connects += 1
        light.is_connected = True
        self.on_disconnect = disconnected_callback
        return light

    def drop(self) -> None:
        for light in self.lights.values():
            light.is_connected = False
        if self.on_disconnect:
            self.on_disconnect(None)


@pytest.fixture
def radio(mock_bluetooth: None) -> Generator[Radio]:
    r = Radio()
    with (
        patch("custom_components.cheerlights.bluetooth_light.establish_connection", r.establish_connection),
        patch(
            "custom_components.cheerlights.bluetooth_light.bluetooth.async_ble_device_from_address",
            lambda _hass, address, connectable=True: BLEDevice(address, "CL-EE01", None)
            if address in r.lights
            else None,
        ),
        patch("custom_components.cheerlights.bluetooth_light.RETRY_FIRST_S", 0),
    ):
        yield r


async def _add(hass: HomeAssistant, radio: Radio, feed, light: FakeGattLight):
    radio.lights[ADDRESS] = light
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=_service_info()
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bluetooth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    feed().live()
    feed().push("#ffa500", SET_AT)
    await hass.async_block_till_done()
    await hass.async_block_till_done()  # the first connect learns what the light has, and reloads once
    feed().live()
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def _frame(raw: bytes) -> tuple[int, str, int, bool]:
    """Palette index, RGB, sequence, and stale, from a written frame."""
    return raw[1], raw[2:5].hex(), int.from_bytes(raw[5:7], "little"), bool(raw[0] & 1)


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)
    await hass.async_block_till_done()


async def test_found_and_fed_the_color(hass: HomeAssistant, radio: Radio, feed) -> None:
    light = FakeGattLight()
    entry = await _add(hass, radio, feed, light)
    assert entry.data["flags"] == light.info[4]
    assert hass.states.get(LIGHT).state == STATE_ON
    # Text, speed, and Blink exist because the light said it has them.
    for entity_id in ("text.cl_ee01_words", "number.cl_ee01_speed", "button.cl_ee01_blink"):
        assert hass.states.get(entity_id) is not None, entity_id

    index, rgb, seq, stale = _frame(light.frames[-1])
    assert (index, rgb, stale) == (9, "ffa500", False)
    assert hass.states.get(LIGHT).attributes["rgb_color"] == (255, 165, 0)

    feed().push("#0000ff", SET_AT + timedelta(minutes=1))
    await hass.async_block_till_done()
    index, rgb, seq2, _ = _frame(light.frames[-1])
    assert (index, rgb) == (2, "0000ff") and seq2 == (seq + 1) & 0xFFFF

    feed().live(None)  # the feed is lost: the light shows the color as stale
    await hass.async_block_till_done()
    assert _frame(light.frames[-1])[3] is True


async def test_fun_mode_on_off_and_the_rest(hass: HomeAssistant, radio: Radio, feed) -> None:
    light = FakeGattLight()
    entry = await _add(hass, radio, feed, light)

    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "rgb_color": [0, 255, 0]})
    assert _frame(light.frames[-1])[:2] == (0xFF, "00ff00")
    assert entry.options == {"mode": "fun", "fun_color": "#00ff00"}
    assert hass.states.get("select.cl_ee01_mode").state == "fun"
    feed().push("#ff0000", SET_AT + timedelta(minutes=2))
    await hass.async_block_till_done()
    assert _frame(light.frames[-1])[1] == "00ff00"  # fun mode ignores the CheerLights color

    await _call(hass, "light", "turn_off", {"entity_id": LIGHT})
    assert light.light_writes[-1] == bytes([1, 255, 0, 128, 0])
    assert hass.states.get(LIGHT).state == STATE_OFF
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "brightness": 40})
    assert light.light_writes[-1] == bytes([1, 40, 0, 128, 1])

    await _call(hass, "select", "select_option", {"entity_id": "select.cl_ee01_mode", "option": "cheerlights"})
    assert _frame(light.frames[-1])[1] == "ff0000"

    await _call(hass, "text", "set_value", {"entity_id": "text.cl_ee01_words", "value": "Hello"})
    assert light.text.message == "Hello" and light.text.on
    assert hass.states.get("switch.cl_ee01_scrolling_text").state == STATE_ON
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_ee01_turn_letters", "option": "90"})
    assert light.text.turn == 1

    await _call(hass, "button", "press", {"entity_id": "button.cl_ee01_blink"})
    assert light.identifies == 1

    assert hass.states.get("select.cl_ee01_animation").attributes["options"] == [e["name"] for e in LED_EFFECTS]
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_ee01_animation", "option": "Ripple"})
    assert bp.parse_light(light.light_writes[-1]).effect == 3
    assert hass.states.get(LIGHT).attributes["effect"] == "Ripple"


async def test_older_firmware_keeps_its_four_byte_light(hass: HomeAssistant, radio: Radio, feed) -> None:
    light = FakeGattLight(on_off=False)
    await _add(hass, radio, feed, light)
    with pytest.raises(HomeAssistantError, match=r"0\.8\.0"):
        await _call(hass, "light", "turn_off", {"entity_id": LIGHT})
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "brightness": 90})
    assert light.light_writes[-1] == bytes([1, 90, 0, 128])


async def test_out_of_range_and_back(hass: HomeAssistant, radio: Radio, feed) -> None:
    light = FakeGattLight()
    await _add(hass, radio, feed, light)
    connects = radio.connects
    frames = len(light.frames)
    radio.drop()
    # The connection lives in a background task, which async_block_till_done does not wait for.
    await _until(hass, lambda: radio.connects == connects + 1 and len(light.frames) == frames + 1)
    # It reconnected, and sent the color again so the light shows it at once.
    assert hass.states.get(LIGHT).state == STATE_ON
    # Gone for good: unavailable, never an error.
    del radio.lights[ADDRESS]
    radio.drop()
    await _until(hass, lambda: hass.states.get(LIGHT).state == STATE_UNAVAILABLE)


async def test_new_firmware_shows_on_the_device_after_a_reconnect(hass: HomeAssistant, radio: Radio, feed) -> None:
    """A reflash drops the connection; its info is read on every connect, so its device shows the new firmware."""
    light = FakeGattLight()
    entry = await _add(hass, radio, feed, light)
    registry = dr.async_get(hass)
    [device] = dr.async_entries_for_config_entry(registry, entry.entry_id)
    assert device.sw_version == "0.8.0"
    info = bytearray(light.info)
    info[2] = 9  # major, minor, patch: 0.9.0
    light.info = bytes(info)
    connects = radio.connects
    radio.drop()
    await _until(hass, lambda: radio.connects == connects + 1)
    await _until(hass, lambda: registry.async_get(device.id).sw_version == "0.9.0")
    assert registry.async_get(device.id).sw_version == "0.9.0"


async def _until(hass: HomeAssistant, done, steps: int = 200) -> None:
    for _ in range(steps):
        if done():
            return
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    raise AssertionError("the condition never came true")
