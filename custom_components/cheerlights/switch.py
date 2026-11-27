"""Follow CheerLights with your own lights, and turn a light's scrolling text on and off."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import ATTR_RGB_COLOR
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant, callback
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

    By default only lights that are already on change, so a bulb never comes on by itself in the night. The
    integration's own lights are left out: they follow CheerLights in CheerLights mode already.
    """

    def __init__(self, entry: CheerLightsConfigEntry, runtime: ColorRuntime) -> None:
        super().__init__(runtime.hub.coordinator, "follow")
        self._entry = entry
        self._attr_is_on = False
        self._applied: Reading | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._attr_is_on = last is not None and last.state == STATE_ON
        # The color as it is when Home Assistant starts was applied before it stopped, or will be on the next change.
        self._applied = self.coordinator.data.reading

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

    def _targets(self) -> list[str]:
        options = self._entry.options
        registry = er.async_get(self.hass)
        only_on = options.get(CONF_ONLY_ON, True)
        out = []
        for entity_id in options.get(CONF_LIGHTS, []):
            entry = registry.async_get(entity_id)
            if entry is not None and entry.platform == DOMAIN:
                continue
            state = self.hass.states.get(entity_id)
            if state is None or (only_on and state.state != STATE_ON):
                continue
            out.append(entity_id)
        return out

    async def _apply(self, reading: Reading) -> None:
        targets = self._targets()
        if not targets:
            return
        led = self._entry.options.get(CONF_COLORS, COLORS_PUBLISHED) == COLORS_LED
        rgb = reading.color.led_rgb if led else reading.color.rgb
        try:
            await self.hass.services.async_call(
                LIGHT_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: targets, ATTR_RGB_COLOR: list(rgb)}, blocking=True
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
