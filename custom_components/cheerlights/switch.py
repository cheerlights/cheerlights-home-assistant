"""Follow CheerLights with your own lights, and turn a light's scrolling text on and off."""

from __future__ import annotations

import logging
from collections import deque
from typing import Any

from homeassistant.components.light import ATTR_RGB_COLOR
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import Context, CoreState, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import CheerLightsConfigEntry, ColorRuntime
from .const import COLORS_LED, COLORS_PUBLISHED, CONF_COLORS, CONF_LIGHTS, CONF_ONLY_ON, DOMAIN
from .entity import ColorEntity, LightDeviceEntity
from .feed import Reading

_LOGGER = logging.getLogger(__name__)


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
    light that comes on later, such as a porch bulb powered at sunset, takes the current color as it comes on. The
    integration's own lights are left out: they follow CheerLights in CheerLights mode already.
    """

    def __init__(self, entry: CheerLightsConfigEntry, runtime: ColorRuntime) -> None:
        super().__init__(runtime.hub.coordinator, "follow")
        self._entry = entry
        self._attr_is_on = False
        self._applied: Reading | None = None
        # The contexts of Follow's own calls, so a light that Follow turned on is not set a second time.
        self._own: deque[str] = deque(maxlen=16)
        # The lights picked when the options were last read, so a light picked later can be told apart.
        self._picked: list[str] = list(entry.options.get(CONF_LIGHTS, []))

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._attr_is_on = last is not None and last.state == STATE_ON
        # The color as it is when Home Assistant starts was applied before it stopped, or will be on the next change.
        self._applied = self.coordinator.data.reading
        self.async_on_remove(
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._light_came_on, event_filter=self._is_light_coming_on)
        )
        self.async_on_remove(self._entry.add_update_listener(self._options_saved))

    async def _options_saved(self, hass: HomeAssistant, entry: CheerLightsConfigEntry) -> None:
        """A light picked while Follow is on takes the current color at once, not at the next new color."""
        before = set(self._picked)
        self._picked = list(entry.options.get(CONF_LIGHTS, []))
        added = [entity_id for entity_id in self._picked if entity_id not in before]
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
