"""The words a grid of LEDs scrolls over the color."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry, LightRuntime
from .entity import LightDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    assert isinstance(runtime, LightRuntime)
    if runtime.control.has_text:
        async_add_entities([ScrollingText(entry, "text")])


class ScrollingText(LightDeviceEntity, TextEntity):
    """Setting words turns them on; clearing them turns the text off. The light keeps them as its font has them."""

    _attr_native_min = 0

    @property
    def native_max(self) -> int:
        t = self.control.text
        return t.max if t else 64

    @property
    def available(self) -> bool:
        return super().available and self.control.text is not None

    @property
    def native_value(self) -> str | None:
        t = self.control.text
        return t.message if t else None

    async def async_set_value(self, value: str) -> None:
        words = value.strip()
        await self.control.async_set_text(message=words, on=bool(words))
