"""The color entry: its entities, the shared feed, and lights that follow."""

from __future__ import annotations

from datetime import timedelta

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import Context, CoreState, HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service, mock_restore_cache

from custom_components.cheerlights.colors import parse_hex
from custom_components.cheerlights.const import DOMAIN
from custom_components.cheerlights.feed import Reading

from .conftest import SET_AT


async def _add_color(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "color"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


async def test_the_color_and_when_it_was_set(hass: HomeAssistant, feed) -> None:
    entry = await _add_color(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.cheerlights_color").state == STATE_UNAVAILABLE  # nothing heard yet

    feed().live()
    feed().push("#ffa500")
    await hass.async_block_till_done()
    color = hass.states.get("sensor.cheerlights_color")
    assert color.state == "orange"
    assert color.attributes["hex"] == "#ffa500"
    assert color.attributes["rgb_color"] == [255, 165, 0]
    assert color.attributes["led_rgb_color"] == [255, 64, 0]
    assert "pink" in color.attributes["options"]
    assert hass.states.get("sensor.cheerlights_color_set").state == SET_AT.isoformat()
    connected = hass.states.get("binary_sensor.cheerlights_connected")
    assert connected.state == STATE_ON and connected.attributes["source"] == "mqtt"

    feed().live(None)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.cheerlights_connected").state == STATE_OFF
    assert hass.states.get("sensor.cheerlights_color").state == "orange"  # the last color stays


async def test_the_last_color_is_kept_across_a_restart(hass: HomeAssistant, feed, hass_storage) -> None:
    hass_storage["cheerlights.color"] = {
        "version": 1,
        "minor_version": 1,
        "key": "cheerlights.color",
        "data": {"hex": "#ffa500", "set_at": SET_AT.isoformat()},
    }
    entry = await _add_color(hass)
    assert feed().known == Reading(parse_hex("#ffa500"), SET_AT)
    # A new color is saved for the next start, and a reload hands it to the new feed straight from memory.
    feed().push("#0000ff", SET_AT + timedelta(minutes=5))
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert feed().known == Reading(parse_hex("#0000ff"), SET_AT + timedelta(minutes=5))


async def test_a_restart_shows_the_last_color_at_once(hass: HomeAssistant, feed, hass_storage) -> None:
    """The kept color shows from the start, so the confirming feed is not a change and Follow does not resend it."""
    hass_storage["cheerlights.color"] = {
        "version": 1,
        "minor_version": 1,
        "key": "cheerlights.color",
        "data": {"hex": "#ffa500", "set_at": SET_AT.isoformat()},
    }
    mock_restore_cache(hass, [State("switch.cheerlights_follow", STATE_ON)])  # Follow was on before the restart
    hass.states.async_set("light.porch", STATE_ON)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"kind": "color"},
        options={"lights": ["light.porch"], "only_on": True, "colors": "published"},
        unique_id="color",
    )
    entry.add_to_hass(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.cheerlights_follow").state == STATE_ON
    color = hass.states.get("sensor.cheerlights_color")
    assert color.state == "orange"
    assert hass.states.get("sensor.cheerlights_color_set").state == SET_AT.isoformat()
    assert hass.states.get("binary_sensor.cheerlights_connected").state == STATE_OFF  # not live yet

    feed().live()
    feed().push("#ffa500", SET_AT)  # the broker confirms the kept color
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cheerlights_color").last_changed == color.last_changed
    assert calls == []

    feed().push("#0000ff", SET_AT + timedelta(minutes=5))  # a color set while Home Assistant was down
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cheerlights_color").state == "blue"
    assert len(calls) == 1 and calls[0].data["rgb_color"] == [0, 0, 255]


async def test_only_one_color_entry(hass: HomeAssistant, feed) -> None:
    await _add_color(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "color"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_unloading_stops_the_feed(hass: HomeAssistant, feed) -> None:
    entry = await _add_color(hass)
    started = feed()
    assert started.running
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert started.cancelled
    # Loaded again, it starts a feed of its own.
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert feed() is not started and feed().running


async def test_follow_sets_the_chosen_lights_that_are_on(hass: HomeAssistant, feed) -> None:
    entry = await _add_color(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.porch", STATE_ON)
    hass.states.async_set("light.desk", STATE_OFF)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lights": ["light.porch", "light.desk"], "only_on": True, "colors": "published"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY

    feed().push("#ff0000")
    await hass.async_block_till_done()
    assert calls == []  # Follow is off

    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    assert len(calls) == 1
    assert calls[0].data["entity_id"] == ["light.porch"]  # the desk lamp is off and stays off
    assert calls[0].data["rgb_color"] == [255, 0, 0]

    feed().push("#ffc0cb", SET_AT + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert len(calls) == 2 and calls[1].data["rgb_color"] == [255, 192, 203]

    # Tuned for LED strips: pink goes out as the LED pink.
    hass.config_entries.async_update_entry(entry, options={**entry.options, "colors": "led", "only_on": False})
    feed().push("#ffc0cb", SET_AT + timedelta(minutes=2))
    await hass.async_block_till_done()
    assert calls[2].data["rgb_color"] == [255, 36, 84]
    assert calls[2].data["entity_id"] == ["light.porch", "light.desk"]

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    feed().push("#0000ff", SET_AT + timedelta(minutes=3))
    await hass.async_block_till_done()
    assert len(calls) == 3


async def _pick(hass: HomeAssistant, entry, lights: list[str], only_on: bool = True) -> None:
    """Saves Follow's options through the form, as a person does."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lights": lights, "only_on": only_on, "colors": "published"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_a_light_added_while_follow_is_on_takes_the_color(hass: HomeAssistant, feed) -> None:
    """A bulb picked while Follow is on changes to the current color when the options are saved."""
    entry = await _add_color(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.porch", STATE_ON)
    hass.states.async_set("light.bulb", STATE_ON, {"rgb_color": [128, 0, 128]})  # on, in its own purple
    hass.states.async_set("light.lamp", STATE_OFF)
    hass.states.async_set("light.hall", STATE_OFF)
    await _pick(hass, entry, ["light.porch"])
    feed().push("#ff0000")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    assert len(calls) == 1 and calls[0].data["entity_id"] == ["light.porch"]

    await _pick(hass, entry, ["light.porch", "light.bulb", "light.lamp"])
    # Only the new lights, and of those only the one that is on: the lamp is off and stays off.
    assert len(calls) == 2
    assert calls[1].data["entity_id"] == ["light.bulb"] and calls[1].data["rgb_color"] == [255, 0, 0]

    await _pick(hass, entry, ["light.porch", "light.bulb", "light.lamp"])  # saved again, nothing new
    assert len(calls) == 2

    # With "only lights that are on" turned off, a new light that is off comes on in the color.
    await _pick(hass, entry, ["light.porch", "light.bulb", "light.lamp", "light.hall"], only_on=False)
    assert len(calls) == 3 and calls[2].data["entity_id"] == ["light.hall"]

    # With Follow off, a new light keeps its own color.
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    hass.states.async_set("light.desk", STATE_ON)
    await _pick(hass, entry, ["light.porch", "light.desk"])
    assert len(calls) == 3


async def test_a_light_that_comes_on_takes_the_color(hass: HomeAssistant, feed) -> None:
    """A porch bulb powered at sunset comes on in its own white; with Follow on it takes the CheerLights color."""
    entry = await _add_color(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.porch", STATE_OFF)
    hass.states.async_set("light.desk", STATE_OFF)
    hass.states.async_set("light.hall", STATE_OFF)  # not picked
    hass.config_entries.async_update_entry(
        entry, options={"lights": ["light.porch", "light.desk"], "only_on": True, "colors": "published"}
    )
    feed().push("#ff0000")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    assert calls == []  # both picked lights are off, and stay off

    hass.states.async_set("light.porch", STATE_ON, {"rgb_color": [255, 247, 232]})
    await hass.async_block_till_done()
    assert len(calls) == 1
    assert calls[0].data["entity_id"] == ["light.porch"] and calls[0].data["rgb_color"] == [255, 0, 0]

    hass.states.async_set("light.porch", STATE_ON, {"rgb_color": [255, 0, 0]})  # already on: nothing to do
    hass.states.async_set("light.hall", STATE_ON)  # not picked
    await hass.async_block_till_done()
    assert len(calls) == 1

    hass.states.async_set("light.desk", STATE_UNAVAILABLE)  # powered off at the switch, then back
    hass.states.async_set("light.desk", STATE_ON)
    await hass.async_block_till_done()
    assert len(calls) == 2 and calls[1].data["entity_id"] == ["light.desk"]

    # A light that Follow itself turned on is not set a second time.
    hass.states.async_set("light.desk", STATE_OFF)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "only_on": False})
    feed().push("#0000ff", SET_AT + timedelta(minutes=1))
    await hass.async_block_till_done()
    assert len(calls) == 3 and calls[2].data["entity_id"] == ["light.porch", "light.desk"]
    hass.states.async_set("light.desk", STATE_ON, context=calls[2].context)
    await hass.async_block_till_done()
    assert len(calls) == 3

    # While Home Assistant starts, lights coming on are not a new color.
    hass.states.async_set("light.porch", STATE_OFF)
    hass.set_state(CoreState.starting)
    hass.states.async_set("light.porch", STATE_ON)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    assert len(calls) == 3

    # With Follow off, a light that comes on keeps its own color.
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    hass.states.async_set("light.porch", STATE_OFF)
    hass.states.async_set("light.porch", STATE_ON)
    await hass.async_block_till_done()
    assert len(calls) == 3


# What a WiZ bulb reported on the house Home Assistant: red as Follow set it, and the power-on scene after a replug.
WIZ_RED = {"color_mode": "rgbw", "rgbw_color": [255, 0, 0, 0], "rgb_color": [255, 0, 0], "hs_color": [0.0, 100.0]}
WIZ_POWER_ON = {"color_mode": "brightness", "effect": "Warm white", "brightness": 255}


async def test_a_light_that_changes_by_itself_takes_the_color_again(hass: HomeAssistant, feed, freezer) -> None:
    """A bulb unplugged for a few seconds stays "on" in Home Assistant but comes back in its power-on white.

    Nobody in Home Assistant asked for that change, so Follow sets the color again. Changes someone did ask for (a
    person, an automation, a scene, any light action) are left alone, and so is brightness.
    """
    entry = await _add_color(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.bulb", STATE_ON, {"color_mode": "rgbw", "rgbw_color": [0, 255, 0, 0]})
    await _pick(hass, entry, ["light.bulb"])
    feed().push("#ff0000")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    assert len(calls) == 1
    # The bulb answers twice: once in Follow's own call, then with its own report a moment later.
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED, context=calls[0].context)
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_RED, "hs_color": [0.4, 99.6]})
    await hass.async_block_till_done()
    assert len(calls) == 1

    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_ON, WIZ_POWER_ON)  # unplugged and back, too quick to go unavailable
    await hass.async_block_till_done()
    assert len(calls) == 2
    assert calls[1].data["entity_id"] == ["light.bulb"] and calls[1].data["rgb_color"] == [255, 0, 0]
    # A second report of the power-on white that was already on its way is not a second change.
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_POWER_ON, "brightness": 254})
    await hass.async_block_till_done()
    assert len(calls) == 2
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED, context=calls[1].context)
    await hass.async_block_till_done()

    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_RED, "hs_color": [359.6, 99.8]})  # the same red, rounded
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_RED, "brightness": 90})  # dimmed: brightness is not color
    await hass.async_block_till_done()
    assert len(calls) == 2

    # A person picks blue on the dashboard: left alone, and blue is now what the bulb should show.
    blue = {"color_mode": "rgbw", "rgbw_color": [0, 0, 255, 0], "rgb_color": [0, 0, 255], "hs_color": [240.0, 100.0]}
    hass.states.async_set("light.bulb", STATE_ON, blue, context=Context(user_id="someone"))
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_ON, blue)  # the bulb's own report of it, later
    await hass.async_block_till_done()
    assert len(calls) == 2

    # A scene, a script, or another integration acts through a light action: left alone too.
    scene = Context()
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.bulb", "effect": "Ocean"}, context=scene)
    hass.states.async_set("light.bulb", STATE_ON, {"color_mode": "rgbw", "effect": "Ocean"}, context=scene)
    await hass.async_block_till_done()
    assert len(calls) == 3  # only the scene's own call

    # Turned off by hand: Follow never turns a light on by itself here.
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_OFF)
    await hass.async_block_till_done()
    assert len(calls) == 3

    # Turned on again, it takes the color as it comes on (as before).
    hass.states.async_set("light.bulb", STATE_ON, WIZ_POWER_ON, context=Context(user_id="someone"))
    await hass.async_block_till_done()
    assert len(calls) == 4
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED, context=calls[3].context)

    # While Home Assistant starts, what a light reports is how it was left, not a change to undo.
    freezer.tick(timedelta(minutes=5))
    hass.set_state(CoreState.starting)
    hass.states.async_set("light.bulb", STATE_ON, WIZ_POWER_ON)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    assert len(calls) == 4
    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_POWER_ON, "brightness": 200})
    await hass.async_block_till_done()
    assert len(calls) == 4

    # With Follow off, a light changes as it likes.
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    hass.states.async_set("light.bulb", STATE_ON, blue)
    await hass.async_block_till_done()
    assert len(calls) == 4


async def test_a_light_that_changes_by_itself_after_a_restart_takes_the_color(
    hass: HomeAssistant, feed, hass_storage, freezer
) -> None:
    """After a restart, Follow takes each light as it finds it, so a replug before the next color is still caught."""
    hass_storage["cheerlights.color"] = {
        "version": 1,
        "minor_version": 1,
        "key": "cheerlights.color",
        "data": {"hex": "#ff0000", "set_at": SET_AT.isoformat()},
    }
    mock_restore_cache(hass, [State("switch.cheerlights_follow", STATE_ON)])
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"kind": "color"},
        options={"lights": ["light.bulb"], "only_on": True, "colors": "published"},
        unique_id="color",
    )
    entry.add_to_hass(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert calls == []

    freezer.tick(timedelta(minutes=5))
    hass.states.async_set("light.bulb", STATE_ON, WIZ_POWER_ON)
    await hass.async_block_till_done()
    assert len(calls) == 1 and calls[0].data["rgb_color"] == [255, 0, 0]


async def test_a_light_that_keeps_changing_by_itself_is_not_set_over_and_over(
    hass: HomeAssistant, feed, freezer
) -> None:
    """A light that ignores the color, or flickers between reports, gets it again at most every ten seconds."""
    entry = await _add_color(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED)
    await _pick(hass, entry, ["light.bulb"])
    feed().push("#ff0000")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.cheerlights_follow"}, blocking=True)
    hass.states.async_set("light.bulb", STATE_ON, WIZ_RED, context=calls[0].context)
    freezer.tick(timedelta(minutes=1))
    for i in range(6):  # a report every second, never red
        hass.states.async_set("light.bulb", STATE_ON, {**WIZ_POWER_ON, "brightness": 200 + i})
        hass.states.async_set("light.bulb", STATE_ON, WIZ_POWER_ON | {"effect": "Ocean" if i % 2 else "Warm white"})
        await hass.async_block_till_done()
        freezer.tick(timedelta(seconds=1))
    assert len(calls) == 2
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("light.bulb", STATE_ON, {**WIZ_POWER_ON, "effect": "Party"})
    await hass.async_block_till_done()
    assert len(calls) == 3
