"""A light's mode, its animation, and how its scrolling words look."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import CheerLightsConfigEntry, LightRuntime
from .const import MODES
from .control import LETTERS, TURNS
from .entity import LightDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CheerLightsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    assert isinstance(runtime, LightRuntime)
    entities: list[SelectEntity] = [ModeSelect(entry, "mode")]
    if runtime.control.effects:
        entities.append(AnimationSelect(entry, "animation"))
    if runtime.control.has_text:
        entities += [LettersSelect(entry, "text_letters"), TurnSelect(entry, "text_turn")]
    async_add_entities(entities)


class ModeSelect(LightDeviceEntity, SelectEntity):
    """CheerLights follows the color everyone shares; Fun shows a color of your own on this light only."""

    _attr_options = MODES

    @property
    def current_option(self) -> str:
        return self.control.mode

    async def async_select_option(self, option: str) -> None:
        await self.control.async_change(mode=option)


class AnimationSelect(LightDeviceEntity, SelectEntity):
    """The light's animations, by the names the light gives them; the same choice as the light's Effect."""

    @property
    def options(self) -> list[str]:
        return [e.name for e in self.control.effects]

    @property
    def current_option(self) -> str | None:
        current = self.control.effect
        return next((e.name for e in self.control.effects if e.id == current), None)

    async def async_select_option(self, option: str) -> None:
        effect_id = next(e.id for e in self.control.effects if e.name == option)
        await self.control.async_change(effect=effect_id)


class LettersSelect(LightDeviceEntity, SelectEntity):
    """Auto picks white letters on a dark color and dark ones on a light color."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(LETTERS)

    @property
    def current_option(self) -> str | None:
        t = self.control.text
        return t.letters if t and t.letters in LETTERS else None

    async def async_select_option(self, option: str) -> None:
        await self.control.async_set_text(letters=option)


class TurnSelect(LightDeviceEntity, SelectEntity):
    """Turns the letters so they read upright however the grid is mounted."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [str(t) for t in TURNS]

    @property
    def current_option(self) -> str | None:
        t = self.control.text
        return str(t.turn) if t else None

    async def async_select_option(self, option: str) -> None:
        await self.control.async_set_text(turn=int(option))
