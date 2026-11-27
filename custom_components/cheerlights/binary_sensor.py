"""Whether Home Assistant is hearing from CheerLights."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry, ColorRuntime
from .entity import ColorEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    assert isinstance(runtime, ColorRuntime)
    async_add_entities([FeedConnected(runtime.hub.coordinator, "connected")])


class FeedConnected(ColorEntity, BinarySensorEntity):
    """On while the color arrives live: over MQTT, or by ThingSpeak while MQTT is out of reach."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.status.live

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"source": self.coordinator.data.status.source}
