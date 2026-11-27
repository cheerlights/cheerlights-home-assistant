"""CheerLights for Home Assistant: the color everyone shares, and CheerLights Wi-Fi and Bluetooth lights."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from . import history_colors
from .bluetooth_light import BluetoothLightCoordinator
from .const import CONF_KIND, CONF_NAME, DOMAIN, KIND_BLUETOOTH, KIND_COLOR, KIND_WIFI
from .control import BluetoothControl, LightControl, WifiControl
from .hub import ColorHub, get_hub
from .wifi import WifiLightCoordinator
from .wifi_api import LightUnreachable, WifiLightClient

COLOR_PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]
LIGHT_PLATFORMS = [Platform.BUTTON, Platform.LIGHT, Platform.NUMBER, Platform.SELECT, Platform.SWITCH, Platform.TEXT]


@dataclass(slots=True)
class ColorRuntime:
    hub: ColorHub


@dataclass(slots=True)
class LightRuntime:
    control: LightControl
    coordinator: WifiLightCoordinator | BluetoothLightCoordinator
    hub: ColorHub | None = None  # held by a Bluetooth light, which needs the color to write it


type CheerLightsConfigEntry = ConfigEntry[ColorRuntime | LightRuntime]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    history_colors.async_register(hass)
    return True


def _platforms(entry: ConfigEntry) -> list[Platform]:
    return COLOR_PLATFORMS if entry.data[CONF_KIND] == KIND_COLOR else LIGHT_PLATFORMS


async def async_setup_entry(hass: HomeAssistant, entry: CheerLightsConfigEntry) -> bool:
    kind = entry.data[CONF_KIND]
    if kind == KIND_COLOR:
        hub = get_hub(hass)
        await hub.async_acquire()
        entry.runtime_data = ColorRuntime(hub)
    elif kind == KIND_WIFI:
        client = WifiLightClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data.get(CONF_PORT, 80))
        try:
            info = await client.info()
        except LightUnreachable as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"host": client.host}
            ) from err
        coordinator = WifiLightCoordinator(hass, entry, client, info)
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = LightRuntime(WifiControl(coordinator), coordinator)
    elif kind == KIND_BLUETOOTH:
        hub = get_hub(hass)
        await hub.async_acquire()
        coordinator = BluetoothLightCoordinator(
            hass, entry, entry.data[CONF_ADDRESS], entry.data.get(CONF_NAME, entry.title), hub
        )
        coordinator.async_start()
        entry.runtime_data = LightRuntime(BluetoothControl(coordinator), coordinator, hub)
    else:
        return False
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: CheerLightsConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, _platforms(entry)):
        return False
    runtime = entry.runtime_data
    if isinstance(runtime, ColorRuntime):
        await runtime.hub.async_release()
    elif isinstance(runtime.coordinator, BluetoothLightCoordinator):
        await runtime.coordinator.async_stop()
        if runtime.hub is not None:
            await runtime.hub.async_release()
    return True
