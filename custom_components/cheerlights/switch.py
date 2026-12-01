"""Follow CheerLights with your own lights, and turn a light's scrolling text on and off."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.light import (
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_RGB_COLOR,
)
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import (
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    EVENT_CALL_SERVICE,
    EVENT_STATE_CHANGED,
    SERVICE_TURN_ON,
    STATE_ON,
)
from homeassistant.core import Context, CoreState, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import color as color_util
from homeassistant.util import dt as dt_util

from . import CheerLightsConfigEntry, ColorRuntime
from .const import COLORS_LED, COLORS_PUBLISHED, CONF_COLORS, CONF_LIGHTS, CONF_ONLY_ON, DOMAIN
from .entity import ColorEntity, LightDeviceEntity
from .feed import Reading

_LOGGER = logging.getLogger(__name__)

# After a change someone asked for, what a light reports for this long is its answer, not a change of its own.
SETTLE = timedelta(seconds=5)
# A light that keeps changing by itself is set again at most this often.
SET_AGAIN_EVERY = timedelta(seconds=10)
# Lights round colors: a WiZ bulb sent red reports its own rgbw for it. Closer than this is the same color.
HUE_SLACK = 3.0  # degrees
SATURATION_SLACK = 3.0  # percent
KELVIN_SLACK = 100


@dataclass(frozen=True, slots=True)
class Look:
    """What a light that is on shows, as far as color goes: its mode, its effect, and its color. Not brightness."""

    mode: str | None
    effect: str | None
    hs: tuple[float, float] | None
    kelvin: int | None

    @classmethod
    def of(cls, state: State) -> Look:
        a = state.attributes
        hs = a.get(ATTR_HS_COLOR)
        if hs is None and (rgb := a.get(ATTR_RGB_COLOR)) is not None:
            hs = color_util.color_RGB_to_hs(*rgb)
        return cls(a.get(ATTR_COLOR_MODE), a.get(ATTR_EFFECT), tuple(hs) if hs else None, a.get(ATTR_COLOR_TEMP_KELVIN))

    def same_as(self, other: Look) -> bool:
        if (self.mode, self.effect) != (other.mode, other.effect):
            return False
        if (self.hs is None) != (other.hs is None) or (self.kelvin is None) != (other.kelvin is None):
            return False
        if self.hs is not None and other.hs is not None:
            hue = abs(self.hs[0] - other.hs[0]) % 360
            if min(hue, 360 - hue) > HUE_SLACK or abs(self.hs[1] - other.hs[1]) > SATURATION_SLACK:
                return False
        return self.kelvin is None or other.kelvin is None or abs(self.kelvin - other.kelvin) <= KELVIN_SLACK


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    if isinstance(runtime, ColorRuntime):
        async_add_entities([FollowSwitch(entry, runtime)])
    elif runtime.control.has_text:
        async_add_entities([TextSwitch(entry, "text_on")])


class FollowSwitch(ColorEntity, SwitchEntity, RestoreEntity):
    """While on, the lights picked in the options change to each new CheerLights color.

    By default only lights that are already on change, so a bulb never comes on by itself in the night. A picked
    light that comes on later, such as a porch bulb powered at sunset, takes the current color as it comes on. A
    picked light whose color changes while nobody in Home Assistant asked for it, such as a bulb unplugged for a few
    seconds that comes back in its power-on white, or a color set in the bulb maker's app, takes the color again.
    Changes made in Home Assistant (a person, an automation, a scene, any light action) are left alone. The
    integration's own lights are left out: they follow CheerLights in CheerLights mode already.
    """

    def __init__(self, entry: CheerLightsConfigEntry, runtime: ColorRuntime) -> None:
        super().__init__(runtime.hub.coordinator, "follow")
        self._entry = entry
        self._attr_is_on = False
        self._applied: Reading | None = None
        # The contexts of Follow's own calls, so a light that Follow turned on is not set a second time.
        self._own: deque[str] = deque(maxlen=16)
        # The contexts of every light action, Follow's included: a change made through one was asked for.
        self._asked: deque[str] = deque(maxlen=64)
        # The lights picked when the options were last read, so a light picked later can be told apart.
        self._picked: list[str] = list(entry.options.get(CONF_LIGHTS, []))
        # For each picked light that is on: how it looked once it settled after the last change someone asked for.
        self._looks: dict[str, Look] = {}
        # Until when a light's reports are its answer to a change someone asked for.
        self._settling: dict[str, datetime] = {}
        # When Follow last set a light again because it had changed by itself.
        self._set_again_at: dict[str, datetime] = {}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._attr_is_on = last is not None and last.state == STATE_ON
        # The color as it is when Home Assistant starts was applied before it stopped, or will be on the next change.
        self._applied = self.coordinator.data.reading
        # Likewise each light as it is now: how it was left, not a change to undo.
        for entity_id in self._picked:
            if (state := self.hass.states.get(entity_id)) is not None and state.state == STATE_ON:
                self._looks[entity_id] = Look.of(state)
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._light_came_on, event_filter=self._is_light_coming_on)
        )
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._light_changed, event_filter=self._is_picked_light)
        )
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._light_action, event_filter=self._is_light_action)
        )
        self.async_on_remove(self._entry.add_update_listener(self._options_saved))

    @callback
    def _is_light_action(self, data: dict[str, Any]) -> bool:
        return data.get(ATTR_DOMAIN) == LIGHT_DOMAIN

    @callback
    def _light_action(self, event: Event) -> None:
        self._asked.append(event.context.id)

    @callback
    def _is_picked_light(self, data: EventStateChangedData) -> bool:
        return data["entity_id"] in self._picked

    @callback
    def _light_changed(self, event: Event[EventStateChangedData]) -> None:
        """Keeps how each picked light looks, and sets the color again on a light that changed by itself."""
        entity_id, old, new = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        if new is None or new.state != STATE_ON:
            self._looks.pop(entity_id, None)
            return
        look = Look.of(new)
        now = dt_util.utcnow()
        context = new.context
        if context.id in self._asked or context.user_id is not None or context.parent_id is not None:
            self._looks[entity_id] = look
            self._settling[entity_id] = now + SETTLE
            return
        before = self._looks.get(entity_id)
        if (
            old is None
            or old.state != STATE_ON  # coming on: _light_came_on sees to it
            or before is None  # nothing to compare with yet
            or now < self._settling.get(entity_id, now)  # the light's answer to a change someone asked for
            or self.hass.state is not CoreState.running  # a light reporting while Home Assistant starts
            or not self._attr_is_on
        ):
            self._looks[entity_id] = look
            return
        if look.same_as(before):
            return
        reading = self.coordinator.data.reading
        if reading is None or now < self._set_again_at.get(entity_id, now - SET_AGAIN_EVERY) + SET_AGAIN_EVERY:
            return
        _LOGGER.debug("%s changed by itself to %s; setting %s again", entity_id, look, reading.color.hex)
        self._set_again_at[entity_id] = now
        self.hass.async_create_task(self._apply(reading, [entity_id]), eager_start=True)

    async def _options_saved(self, hass: HomeAssistant, entry: CheerLightsConfigEntry) -> None:
        """A light picked while Follow is on takes the current color at once, not at the next new color."""
        before = set(self._picked)
        self._picked = list(entry.options.get(CONF_LIGHTS, []))
        added = [entity_id for entity_id in self._picked if entity_id not in before]
        for gone in before - set(self._picked):
            self._looks.pop(gone, None)
        for entity_id in added:
            if (state := hass.states.get(entity_id)) is not None and state.state == STATE_ON:
                self._looks[entity_id] = Look.of(state)
        reading = self.coordinator.data.reading
        if self._attr_is_on and added and reading is not None:
            await self._apply(reading, added)

    @callback
    def _handle_coordinator_update(self) -> None:
        reading = self.coordinator.data.reading
        if self._attr_is_on and reading is not None and reading != self._applied:
            self._applied = reading
            self.hass.async_create_task(self._apply(reading), eager_start=True)
        super()._handle_coordinator_update()

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()
        reading = self.coordinator.data.reading
        if reading is not None:
            self._applied = reading
            await self._apply(reading)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()

    @callback
    def _is_light_coming_on(self, data: EventStateChangedData) -> bool:
        """A picked light going from off or unavailable to on while Follow is on.

        A light that has just appeared (no old state) and anything during startup are left alone: a restart is not a
        new color, and the lights were set before Home Assistant stopped.
        """
        old, new = data["old_state"], data["new_state"]
        return (
            self._attr_is_on
            and self.hass.state is CoreState.running
            and old is not None
            and old.state != STATE_ON
            and new is not None
            and new.state == STATE_ON
            and data["entity_id"] in self._entry.options.get(CONF_LIGHTS, [])
        )

    async def _light_came_on(self, event: Event[EventStateChangedData]) -> None:
        reading = self.coordinator.data.reading
        new = event.data["new_state"]
        if reading is None or new is None or new.context.id in self._own:
            return
        await self._apply(reading, [event.data["entity_id"]])

    def _targets(self, lights: list[str] | None = None) -> list[str]:
        options = self._entry.options
        registry = er.async_get(self.hass)
        only_on = options.get(CONF_ONLY_ON, True)
        out = []
        for entity_id in options.get(CONF_LIGHTS, []) if lights is None else lights:
            entry = registry.async_get(entity_id)
            if entry is not None and entry.platform == DOMAIN:
                continue
            state = self.hass.states.get(entity_id)
            if state is None or (only_on and state.state != STATE_ON):
                continue
            out.append(entity_id)
        return out

    async def _apply(self, reading: Reading, lights: list[str] | None = None) -> None:
        targets = self._targets(lights)
        if not targets:
            return
        led = self._entry.options.get(CONF_COLORS, COLORS_PUBLISHED) == COLORS_LED
        rgb = reading.color.led_rgb if led else reading.color.rgb
        context = Context()
        self._own.append(context.id)
        until = dt_util.utcnow() + SETTLE
        for entity_id in targets:
            self._settling[entity_id] = until
        try:
            await self.hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: targets, ATTR_RGB_COLOR: list(rgb)},
                blocking=True,
                context=context,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not set %s to %s: %s", ", ".join(targets), reading.color.hex, err)


class TextSwitch(LightDeviceEntity, SwitchEntity):
    """Whether the light's words scroll; off keeps the words for later."""

    @property
    def available(self) -> bool:
        return super().available and self.control.text is not None

    @property
    def is_on(self) -> bool | None:
        t = self.control.text
        return t.on if t else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        t = self.control.text
        if t is not None and not t.message:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_words")
        await self.control.async_set_text(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.control.async_set_text(on=False)
