"""A Wi-Fi light: found by mDNS or added by address, then controlled through its HTTP API."""

from __future__ import annotations

from datetime import timedelta
from ipaddress import ip_address

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.cheerlights.const import DOMAIN

LIGHT = "light.cl_6b70"


def _zeroconf(port: int, host: str = "127.0.0.1") -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(host)],
        hostname="cheerlights-6b70.local.",
        name="CL-6B70._cheerlights._tcp.local.",
        port=port,
        type="_cheerlights._tcp.local.",
        properties={"api": "1", "fw": "0.8.0", "out": "pixels"},
    )


async def _add_by_address(hass: HomeAssistant, port: int):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "wifi"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": f"127.0.0.1:{port}"})
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    return result["result"]


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)
    await hass.async_block_till_done()


async def test_found_by_mdns_and_followed_to_a_new_address(hass: HomeAssistant, wifi_light) -> None:
    light, port = wifi_light
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf(port)
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"]["board"] == "Waveshare ESP32-S3-Matrix, 8x8"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == "CL-6B70" and entry.data["port"] == port
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    (device,) = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.identifiers == {(DOMAIN, "CL-6B70")}
    assert device.model == "Waveshare ESP32-S3-Matrix, 8x8" and device.sw_version == "0.8.0"
    assert device.configuration_url == f"http://127.0.0.1:{port}/"

    # The same light announced at a new address updates its entry instead of adding another, and reloads there.
    new_port = await light.move()
    reads = light.state_reads
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_ZEROCONF}, data=_zeroconf(new_port)
    )
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["port"] == new_port
    assert entry.state is ConfigEntryState.LOADED and light.state_reads > reads
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


async def test_an_address_with_nothing_there(hass: HomeAssistant, socket_enabled: None) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "wifi"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "127.0.0.1:9"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "cannot_connect"}


async def test_the_light_entity(hass: HomeAssistant, wifi_light) -> None:
    light, port = wifi_light
    await _add_by_address(hass, port)
    state = hass.states.get(LIGHT)
    assert state.state == STATE_ON
    assert state.attributes["rgb_color"] == (255, 165, 0)  # the CheerLights color, in CheerLights mode
    assert state.attributes["effect_list"] == ["Solid", "Breathe", "Sparkle", "Ripple", "Rainbow"]
    assert hass.states.get("select.cl_6b70_mode").state == "cheerlights"

    # A color picked in Home Assistant is a fun color, on this light only.
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "rgb_color": [0, 255, 0], "brightness": 100})
    assert light.posts[-1] == {"on": True, "mode": "fun", "fun": {"hex": "#00ff00"}, "brightness": 100}
    state = hass.states.get(LIGHT)
    assert state.attributes["rgb_color"] == (0, 255, 0) and state.attributes["brightness"] == 100
    assert hass.states.get("select.cl_6b70_mode").state == "fun"

    await _call(hass, "light", "turn_off", {"entity_id": LIGHT})
    assert light.posts[-1] == {"on": False}
    assert hass.states.get(LIGHT).state == STATE_OFF

    # Back to CheerLights with Rainbow playing: Rainbow draws its own colors, so the light goes solid.
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "effect": "Rainbow"})
    assert light.state["effect"] == 4
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_mode", "option": "cheerlights"})
    assert light.posts[-1] == {"mode": "cheerlights", "effect": 0}
    assert hass.states.get(LIGHT).attributes["effect"] == "Solid"

    # Rainbow asked for in CheerLights mode moves the light to fun mode to play it.
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "effect": "Rainbow"})
    assert light.posts[-1] == {"on": True, "mode": "fun", "effect": 4}

    with pytest.raises(HomeAssistantError):
        await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "effect": "Disco"})


async def test_the_animation_select(hass: HomeAssistant, wifi_light) -> None:
    """The device page offers the light's animations by name, the same choice as the light's Effect."""
    light, port = wifi_light
    await _add_by_address(hass, port)
    state = hass.states.get("select.cl_6b70_animation")
    assert state.state == "Solid"
    assert state.attributes["options"] == ["Solid", "Breathe", "Sparkle", "Ripple", "Rainbow"]

    await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_animation", "option": "Sparkle"})
    assert light.posts[-1] == {"effect": 2}
    assert hass.states.get("select.cl_6b70_animation").state == "Sparkle"
    assert hass.states.get(LIGHT).attributes["effect"] == "Sparkle"

    # Rainbow draws its own colors, so picking it in CheerLights mode moves the light to fun mode.
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_animation", "option": "Rainbow"})
    assert light.posts[-1] == {"mode": "fun", "effect": 4}
    assert hass.states.get("select.cl_6b70_mode").state == "fun"

    # The light's Effect and the select stay one choice.
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "effect": "Breathe"})
    assert hass.states.get("select.cl_6b70_animation").state == "Breathe"

    with pytest.raises(HomeAssistantError):
        await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_animation", "option": "Disco"})


async def test_scrolling_text_and_the_other_controls(hass: HomeAssistant, wifi_light) -> None:
    light, port = wifi_light
    await _add_by_address(hass, port)
    assert hass.states.get("switch.cl_6b70_scrolling_text").state == STATE_OFF

    with pytest.raises(HomeAssistantError):  # no words yet
        await _call(hass, "switch", "turn_on", {"entity_id": "switch.cl_6b70_scrolling_text"})

    await _call(hass, "text", "set_value", {"entity_id": "text.cl_6b70_words", "value": "Don\u2019t panic "})
    assert light.posts[-1] == {"text": {"message": "Don\u2019t panic", "on": True}}
    assert hass.states.get("text.cl_6b70_words").state == "Don't panic"  # as the light keeps it
    assert hass.states.get("switch.cl_6b70_scrolling_text").state == STATE_ON

    await _call(hass, "switch", "turn_off", {"entity_id": "switch.cl_6b70_scrolling_text"})
    assert light.posts[-1] == {"text": {"on": False}}
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_letters", "option": "dark"})
    assert light.posts[-1] == {"text": {"color": "#000000"}}
    assert hass.states.get("select.cl_6b70_letters").state == "dark"
    await _call(hass, "select", "select_option", {"entity_id": "select.cl_6b70_turn_letters", "option": "270"})
    assert light.posts[-1] == {"text": {"turn": 270}}
    await _call(hass, "number", "set_value", {"entity_id": "number.cl_6b70_text_speed", "value": 200})
    assert light.posts[-1] == {"text": {"speed": 200}}
    await _call(hass, "number", "set_value", {"entity_id": "number.cl_6b70_speed", "value": 30})
    assert light.posts[-1] == {"speed": 30}

    # Home Assistant holds the text to the light's 64 characters before it reaches the light.
    posts = len(light.posts)
    with pytest.raises(ValueError, match="maximum length 64"):
        await _call(hass, "text", "set_value", {"entity_id": "text.cl_6b70_words", "value": "x" * 64 + "y"})
    assert len(light.posts) == posts
    # The light's own refusals come back in its words, and it keeps what it had.
    with pytest.raises(HomeAssistantError, match="cannot show"):
        await _call(hass, "text", "set_value", {"entity_id": "text.cl_6b70_words", "value": "Hi \U0001f384"})
    assert hass.states.get("text.cl_6b70_words").state == "Don't panic"

    await _call(hass, "button", "press", {"entity_id": "button.cl_6b70_blink"})
    assert light.blinks == 1


async def test_unreachable_and_back(hass: HomeAssistant, wifi_light) -> None:
    light, port = wifi_light
    entry = await _add_by_address(hass, port)
    coordinator = entry.runtime_data.coordinator
    assert coordinator.update_interval == timedelta(seconds=10)  # polled like the app polls
    reads = light.state_reads
    light.down = True
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert light.state_reads == reads + 1
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    light.down = False
    light.state["on"] = False  # someone pressed its button meanwhile
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_OFF


async def test_new_firmware_shows_on_the_device_after_a_reflash(hass: HomeAssistant, wifi_light) -> None:
    """A reflash reboots the light, so it drops off and comes back; its device then shows the new firmware.

    Reported by a user: the firmware on the device page stayed old until the integration was reloaded.
    """
    light, port = wifi_light
    entry = await _add_by_address(hass, port)
    coordinator = entry.runtime_data.coordinator
    registry = dr.async_get(hass)
    [device] = dr.async_entries_for_config_entry(registry, entry.entry_id)
    assert device.sw_version == "0.8.0"
    light.down = True  # the board reboots into the new firmware
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    light.info["fw"] = "0.9.0"
    light.down = False
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert registry.async_get(device.id).sw_version == "0.9.0"
    assert hass.states.get(LIGHT).state == STATE_ON


async def test_new_firmware_shows_within_ten_minutes_without_a_missed_poll(
    hass: HomeAssistant, wifi_light, freezer
) -> None:
    """A light that rebooted between two polls never looked unreachable; its info is read again every 10 minutes."""
    light, port = wifi_light
    entry = await _add_by_address(hass, port)
    coordinator = entry.runtime_data.coordinator
    registry = dr.async_get(hass)
    [device] = dr.async_entries_for_config_entry(registry, entry.entry_id)
    light.info["fw"] = "0.9.0"
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert registry.async_get(device.id).sw_version == "0.8.0"  # not read again on every poll
    freezer.tick(timedelta(minutes=10))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert registry.async_get(device.id).sw_version == "0.9.0"


async def test_older_firmware_without_on_and_off(hass: HomeAssistant, wifi_light) -> None:
    light, port = wifi_light
    del light.state["on"]
    light.info["fw"] = "0.7.0"
    await _add_by_address(hass, port)
    assert hass.states.get(LIGHT).state == STATE_ON
    with pytest.raises(HomeAssistantError, match=r"0\.8\.0"):
        await _call(hass, "light", "turn_off", {"entity_id": LIGHT})
    await _call(hass, "light", "turn_on", {"entity_id": LIGHT, "brightness": 50})
    assert light.posts[-1] == {"brightness": 50}  # no "on" for a light that does not know it
