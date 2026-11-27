"""Adding CheerLights: the color everyone shares, a Wi-Fi light, or a Bluetooth light."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak, async_discovered_service_info
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_ADDRESS, CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .ble_protocol import SERVICE_UUID
from .const import (
    COLOR_UNIQUE_ID,
    COLORS_LED,
    COLORS_PUBLISHED,
    CONF_COLORS,
    CONF_KIND,
    CONF_LIGHTS,
    CONF_NAME,
    CONF_ONLY_ON,
    DOMAIN,
    KIND_BLUETOOTH,
    KIND_COLOR,
    KIND_WIFI,
)
from .wifi_api import API_VERSION, LightUnreachable, WifiLightClient

_LOGGER = logging.getLogger(__name__)


def _host_and_port(text: str) -> tuple[str, int]:
    """An address as typed: a name or IPv4 address with an optional :port, or an IPv6 address, bracketed with one."""
    text = text.strip().removeprefix("http://").rstrip("/")
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        return host, int(rest[1:]) if rest.startswith(":") and rest[1:].isdigit() else 80
    if text.count(":") == 1:
        host, _, port = text.partition(":")
        if port.isdigit():
            return host, int(port)
    return text, 80


class CheerLightsConfigFlow(ConfigFlow, domain=DOMAIN):
    """The user picks what to add; lights are also found on their own, by mDNS and by Bluetooth."""

    VERSION = 1

    def __init__(self) -> None:
        self._host: str | None = None
        self._port: int = 80
        self._name: str | None = None
        self._board: str | None = None
        self._address: str | None = None
        self._bluetooth: dict[str, BluetoothServiceInfoBleak] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FollowOptionsFlow()

    @classmethod
    @callback
    def async_supports_options_flow(cls, config_entry: ConfigEntry) -> bool:
        return config_entry.data.get(CONF_KIND) == KIND_COLOR

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["color", "wifi", "bluetooth_pick"])

    # --- the color everyone shares ---

    async def async_step_color(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(COLOR_UNIQUE_ID)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="CheerLights color", data={CONF_KIND: KIND_COLOR})

    # --- a Wi-Fi light ---

    async def async_step_wifi(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host, port = _host_and_port(user_input[CONF_HOST])
            client = WifiLightClient(async_get_clientsession(self.hass), host, port)
            try:
                info = await client.info()
            except LightUnreachable:
                errors["base"] = "cannot_connect"
            else:
                if int(info.get("api", 0)) != API_VERSION:
                    return self.async_abort(reason="not_supported")
                name = str(info["name"])
                await self.async_set_unique_id(name)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
                return self.async_create_entry(
                    title=name, data={CONF_KIND: KIND_WIFI, CONF_HOST: host, CONF_PORT: port, CONF_NAME: name}
                )
        return self.async_show_form(
            step_id="wifi", data_schema=vol.Schema({vol.Required(CONF_HOST): str}), errors=errors
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """A light announced _cheerlights._tcp; its instance name is its device name, such as CL-6B70."""
        if discovery_info.properties.get("api") not in (None, str(API_VERSION)):
            return self.async_abort(reason="not_supported")
        name = discovery_info.name.split(".", 1)[0]
        host = discovery_info.host
        port = discovery_info.port or 80
        await self.async_set_unique_id(name)
        # A light that moved to a new address is found there, and its entry follows it.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host, CONF_PORT: port})
        client = WifiLightClient(async_get_clientsession(self.hass), host, port)
        try:
            info = await client.info()
        except LightUnreachable:
            return self.async_abort(reason="cannot_connect")
        self._host, self._port, self._name, self._board = host, port, name, info.get("board")
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._name is not None
        if user_input is not None:
            return self.async_create_entry(
                title=self._name,
                data={CONF_KIND: KIND_WIFI, CONF_HOST: self._host, CONF_PORT: self._port, CONF_NAME: self._name},
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"name": self._name, "board": self._board or "", "host": self._host or ""},
        )

    # --- a Bluetooth light ---

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self._name = discovery_info.name or discovery_info.address
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._address is not None and self._name is not None
        if user_input is not None:
            return self._create_bluetooth(self._address, self._name)
        self._set_confirm_only()
        return self.async_show_form(step_id="bluetooth_confirm", description_placeholders={"name": self._name})

    async def async_step_bluetooth_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            info = self._bluetooth[address]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return self._create_bluetooth(address, info.name or address)
        configured = self._async_current_ids(include_ignore=False)
        self._bluetooth = {
            i.address: i
            for i in async_discovered_service_info(self.hass, connectable=True)
            if SERVICE_UUID in [u.lower() for u in i.service_uuids] and i.address not in configured
        }
        if not self._bluetooth:
            return self.async_abort(reason="no_bluetooth_lights")
        choices = {a: f"{i.name or a} ({a})" for a, i in self._bluetooth.items()}
        return self.async_show_form(
            step_id="bluetooth_pick", data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(choices)})
        )

    def _create_bluetooth(self, address: str, name: str) -> ConfigFlowResult:
        return self.async_create_entry(
            title=name, data={CONF_KIND: KIND_BLUETOOTH, CONF_ADDRESS: address, CONF_NAME: name}
        )


class FollowOptionsFlow(OptionsFlow):
    """Which lights follow CheerLights, whether they must be on already, and which values they get."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(CONF_LIGHTS, default=options.get(CONF_LIGHTS, [])): EntitySelector(
                    EntitySelectorConfig(domain="light", multiple=True)
                ),
                vol.Optional(CONF_ONLY_ON, default=options.get(CONF_ONLY_ON, True)): BooleanSelector(),
                vol.Optional(CONF_COLORS, default=options.get(CONF_COLORS, COLORS_PUBLISHED)): SelectSelector(
                    SelectSelectorConfig(
                        options=[COLORS_PUBLISHED, COLORS_LED],
                        mode=SelectSelectorMode.LIST,
                        translation_key=CONF_COLORS,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
