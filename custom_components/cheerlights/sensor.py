"""The CheerLights color, and when it was set."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry, ColorRuntime
from .colors import NAMES
from .entity import ColorEntity
from .hub import ColorCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    assert isinstance(runtime, ColorRuntime)
    coordinator = runtime.hub.coordinator
    async_add_entities([ColorSensor(coordinator), SetAtSensor(coordinator)])


class ColorSensor(ColorEntity, SensorEntity):
    """The color everyone shares, by name, with its values for automations."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(NAMES)

    def __init__(self, coordinator: ColorCoordinator) -> None:
        super().__init__(coordinator, "color")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.reading is not None

    @property
    def native_value(self) -> str | None:
        reading = self.coordinator.data.reading
        return reading.color.name if reading else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        reading = self.coordinator.data.reading
        if reading is None:
            return None
        return {
            "hex": reading.color.hex,
            "rgb_color": list(reading.color.rgb),
            "led_rgb_color": list(reading.color.led_rgb),
        }


class SetAtSensor(ColorEntity, SensorEntity):
    """When someone set the color."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: ColorCoordinator) -> None:
        super().__init__(coordinator, "set_at")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.reading is not None

    @property
    def native_value(self) -> datetime | None:
        reading = self.coordinator.data.reading
        return reading.set_at if reading else None
