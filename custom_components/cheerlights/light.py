"""A CheerLights light as a Home Assistant light: on and off, a color of your own, brightness, and animations."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry
from .const import DOMAIN
from .entity import LightDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([CheerLightsLight(entry, None)])


class CheerLightsLight(LightDeviceEntity, LightEntity):
    """Picking a color shows it on this light only, in fun mode; the CheerLights color is set elsewhere."""

    _attr_name = None
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_supported_features = LightEntityFeature.EFFECT

    @property
    def is_on(self) -> bool:
        return self.control.is_on

    @property
    def brightness(self) -> int:
        return self.control.brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        return self.control.shown_rgb

    @property
    def effect_list(self) -> list[str]:
        return [e.name for e in self.control.effects]

    @property
    def effect(self) -> str | None:
        current = self.control.effect
        return next((e.name for e in self.control.effects if e.id == current), None)

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect_id = None
        if (name := kwargs.get(ATTR_EFFECT)) is not None:
            effect_id = next((e.id for e in self.control.effects if e.name == name), None)
            if effect_id is None:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="unknown_effect",
                    translation_placeholders={"effect": name},
                )
        rgb = kwargs.get(ATTR_RGB_COLOR)
        await self.control.async_change(
            on=True,
            fun_rgb=tuple(rgb) if rgb is not None else None,
            brightness=kwargs.get(ATTR_BRIGHTNESS),
            effect=effect_id,
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.control.async_change(on=False)
