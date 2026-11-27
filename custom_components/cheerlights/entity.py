"""Base entities: the CheerLights color service, and a CheerLights light of either kind."""

from __future__ import annotations

from homeassistant.const import CONF_ADDRESS
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import CheerLightsConfigEntry, LightRuntime
from .bluetooth_light import BluetoothLightCoordinator
from .const import COLOR_UNIQUE_ID, DOMAIN, MANUFACTURER
from .hub import ColorCoordinator
from .wifi import WifiLightCoordinator


class ColorEntity(CoordinatorEntity[ColorCoordinator]):
    """An entity of the CheerLights color service."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ColorCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{COLOR_UNIQUE_ID}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, COLOR_UNIQUE_ID)},
            name="CheerLights",
            manufacturer=MANUFACTURER,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://cheerlights.com",
        )


class LightDeviceEntity(CoordinatorEntity[WifiLightCoordinator | BluetoothLightCoordinator]):
    """An entity of one CheerLights light, Wi-Fi or Bluetooth."""

    _attr_has_entity_name = True

    def __init__(self, entry: CheerLightsConfigEntry, key: str | None) -> None:
        runtime = entry.runtime_data
        assert isinstance(runtime, LightRuntime)
        super().__init__(runtime.coordinator)
        self.control = runtime.control
        base = entry.unique_id or entry.entry_id
        self._attr_unique_id = base if key is None else f"{base}_{key}"
        if key is not None:
            self._attr_translation_key = key
        coordinator = runtime.coordinator
        if isinstance(coordinator, WifiLightCoordinator):
            info = coordinator.info
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, base)},
                name=info.get("name", entry.title),
                manufacturer=MANUFACTURER,
                model=info.get("board"),
                sw_version=info.get("fw"),
                configuration_url=coordinator.client.base + "/",
            )
        else:
            data = coordinator.data
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, base)},
                connections={(CONNECTION_BLUETOOTH, entry.data[CONF_ADDRESS])},
                name=entry.title,
                manufacturer=MANUFACTURER,
                model=data.info.board if data.info else None,
                sw_version=data.info.firmware if data.info else None,
            )

    @property
    def available(self) -> bool:
        return super().available and self.control.available
