"""Blink a light so you can tell which one it is."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry, LightRuntime
from .entity import LightDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    assert isinstance(runtime, LightRuntime)
    if runtime.control.can_blink:
        async_add_entities([BlinkButton(entry, "blink")])


class BlinkButton(LightDeviceEntity, ButtonEntity):
    """The light blinks white for three seconds, even while it is off."""

    _attr_device_class = ButtonDeviceClass.IDENTIFY
    _attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        await self.control.async_blink()
