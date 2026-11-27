"""How fast a light's animation plays and its words scroll."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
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
    entities: list[NumberEntity] = []
    if runtime.control.has_speed:
        entities.append(AnimationSpeed(entry, "speed"))
    if runtime.control.has_text:
        entities.append(TextSpeed(entry, "text_speed"))
    async_add_entities(entities)


class _Speed(LightDeviceEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 255
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER


class AnimationSpeed(_Speed):
    """1 to 255, slow to fast."""

    @property
    def native_value(self) -> int:
        return self.control.speed

    async def async_set_native_value(self, value: float) -> None:
        await self.control.async_change(speed=int(value))


class TextSpeed(_Speed):
    """1 to 255, slow to fast."""

    @property
    def available(self) -> bool:
        return super().available and self.control.text is not None

    @property
    def native_value(self) -> int | None:
        t = self.control.text
        return t.speed if t else None

    async def async_set_native_value(self, value: float) -> None:
        await self.control.async_set_text(speed=int(value))
