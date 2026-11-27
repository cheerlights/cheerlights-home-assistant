"""One set of controls over both kinds of light, so each entity platform serves Wi-Fi and Bluetooth lights alike.

A Wi-Fi light keeps its own mode and fun color and answers each change with its whole state. A Bluetooth light
keeps only what it shows; Home Assistant keeps its mode and fun color and writes the frames. The entities see the
same shape either way.

Anything that overrides the CheerLights color (a color picked in Home Assistant, or an animation that draws its
own colors) moves the light to fun mode, so CheerLights mode always shows the color everyone shares.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from homeassistant.exceptions import HomeAssistantError

from . import ble_protocol as bp
from .bluetooth_light import BluetoothLightCoordinator, BluetoothLightState
from .colors import RGB, parse_hex
from .const import CONF_FLAGS, DOMAIN, MODE_CHEERLIGHTS, MODE_FUN
from .wifi import WifiLightCoordinator

TURNS = (0, 90, 180, 270)
LETTERS_AUTO, LETTERS_WHITE, LETTERS_DARK = "auto", "white", "dark"
LETTERS = (LETTERS_AUTO, LETTERS_WHITE, LETTERS_DARK)
_LETTER_HEX = {LETTERS_WHITE: "#ffffff", LETTERS_DARK: "#000000"}


@dataclass(frozen=True, slots=True)
class EffectChoice:
    id: int
    name: str
    shows_color: bool


@dataclass(frozen=True, slots=True)
class TextState:
    message: str
    on: bool
    letters: str  # auto, white, dark, or a hex color set elsewhere
    turn: int  # degrees
    speed: int
    max: int


def _letters(auto: bool, rgb_hex: str) -> str:
    if auto:
        return LETTERS_AUTO
    for name, value in _LETTER_HEX.items():
        if rgb_hex.lower() == value:
            return name
    return rgb_hex.lower()


class LightControl(Protocol):
    """What every light entity reads and calls."""

    @property
    def available(self) -> bool: ...
    @property
    def is_on(self) -> bool: ...
    @property
    def has_on_off(self) -> bool: ...
    @property
    def mode(self) -> str: ...
    @property
    def shown_rgb(self) -> RGB | None: ...
    @property
    def brightness(self) -> int: ...
    @property
    def effects(self) -> list[EffectChoice]: ...
    @property
    def effect(self) -> int: ...
    @property
    def speed(self) -> int: ...
    @property
    def has_speed(self) -> bool: ...
    @property
    def has_text(self) -> bool: ...
    @property
    def text(self) -> TextState | None: ...
    @property
    def can_blink(self) -> bool: ...

    async def async_change(
        self,
        *,
        on: bool | None = None,
        mode: str | None = None,
        fun_rgb: RGB | None = None,
        brightness: int | None = None,
        effect: int | None = None,
        speed: int | None = None,
    ) -> None: ...

    async def async_set_text(
        self,
        *,
        message: str | None = None,
        on: bool | None = None,
        letters: str | None = None,
        turn: int | None = None,
        speed: int | None = None,
    ) -> None: ...

    async def async_blink(self) -> None: ...


def _effect_after(effects: list[EffectChoice], current: int, effect: int | None, mode: str) -> tuple[int | None, str]:
    """The effect to send and the mode it needs: an effect that draws its own colors plays in fun mode only."""
    chosen = effect if effect is not None else current
    match = next((e for e in effects if e.id == chosen), None)
    if match is not None and not match.shows_color and mode == MODE_CHEERLIGHTS:
        if effect is not None:
            return effect, MODE_FUN  # asked for: switch to fun mode to play it
        return 0, mode  # back to CheerLights with a rainbow playing: solid, so it shows the shared color
    return effect, mode


class WifiControl:
    """A Wi-Fi light, through its coordinator."""

    def __init__(self, coordinator: WifiLightCoordinator) -> None:
        self.coordinator = coordinator

    @property
    def _s(self) -> dict[str, Any]:
        return self.coordinator.data or {}

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return bool(self._s.get("on", True))

    @property
    def has_on_off(self) -> bool:
        return "on" in self._s

    @property
    def mode(self) -> str:
        return MODE_FUN if self._s.get("mode") == MODE_FUN else MODE_CHEERLIGHTS

    @property
    def shown_rgb(self) -> RGB | None:
        if self.mode == MODE_FUN:
            c = parse_hex(str((self._s.get("fun") or {}).get("hex", "")))
        else:
            c = parse_hex(str((self._s.get("cheerlights") or {}).get("hex", "")))
        return c.rgb if c else None

    @property
    def brightness(self) -> int:
        return int(self._s.get("brightness", 255))

    @property
    def effects(self) -> list[EffectChoice]:
        return [
            EffectChoice(int(e["id"]), str(e["name"]), bool(e.get("showsColor", True)))
            for e in self._s.get("effects", [])
        ]

    @property
    def effect(self) -> int:
        return int(self._s.get("effect", 0))

    @property
    def speed(self) -> int:
        return int(self._s.get("speed", 128))

    @property
    def has_speed(self) -> bool:
        return self.coordinator.info.get("output") != "screen"

    @property
    def has_text(self) -> bool:
        return isinstance(self._s.get("text"), dict)

    @property
    def text(self) -> TextState | None:
        t = self._s.get("text")
        if not isinstance(t, dict):
            return None
        color = str(t.get("color", "auto"))
        return TextState(
            message=str(t.get("message", "")),
            on=bool(t.get("on", False)),
            letters=LETTERS_AUTO if color == "auto" else _letters(False, color),
            turn=int(t.get("turn", 0)),
            speed=int(t.get("speed", 128)),
            max=int(t.get("max", 64)),
        )

    @property
    def can_blink(self) -> bool:
        return True

    async def async_change(
        self,
        *,
        on: bool | None = None,
        mode: str | None = None,
        fun_rgb: RGB | None = None,
        brightness: int | None = None,
        effect: int | None = None,
        speed: int | None = None,
    ) -> None:
        if on is not None and not self.has_on_off:
            if on:
                on = None  # a light without on and off is always on
            else:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_on_off")
        new_mode = mode or (MODE_FUN if fun_rgb is not None else self.mode)
        effect, new_mode = _effect_after(self.effects, self.effect, effect, new_mode)
        changes: dict[str, Any] = {}
        if on is not None:
            changes["on"] = on
        if new_mode != self.mode:
            changes["mode"] = new_mode
        if fun_rgb is not None:
            changes["fun"] = {"hex": "#{:02x}{:02x}{:02x}".format(*fun_rgb)}
        if brightness is not None:
            changes["brightness"] = max(1, min(int(brightness), 255))
        if effect is not None and effect != self.effect:
            changes["effect"] = effect
        if speed is not None:
            changes["speed"] = max(1, min(int(speed), 255))
        if changes:
            await self.coordinator.async_apply(changes)

    async def async_set_text(
        self,
        *,
        message: str | None = None,
        on: bool | None = None,
        letters: str | None = None,
        turn: int | None = None,
        speed: int | None = None,
    ) -> None:
        t: dict[str, Any] = {}
        if message is not None:
            t["message"] = message
        if on is not None:
            t["on"] = on
        if letters is not None:
            t["color"] = "auto" if letters == LETTERS_AUTO else _LETTER_HEX.get(letters, letters)
        if turn is not None:
            t["turn"] = turn
        if speed is not None:
            t["speed"] = max(1, min(int(speed), 255))
        if t:
            await self.coordinator.async_apply({"text": t})

    async def async_blink(self) -> None:
        await self.coordinator.async_identify()


class BluetoothControl:
    """A Bluetooth light, through its coordinator, which holds the connection."""

    def __init__(self, coordinator: BluetoothLightCoordinator) -> None:
        self.coordinator = coordinator

    @property
    def _d(self) -> BluetoothLightState:
        return self.coordinator.data

    @property
    def _flags(self) -> int:
        """Info's capability bits: as read on this connection, or as kept from the last one."""
        info = self._d.info
        return info.flags if info is not None else int(self.coordinator.config_entry.data.get(CONF_FLAGS, 0))

    @property
    def available(self) -> bool:
        return self._d.connected

    @property
    def is_on(self) -> bool:
        return self._d.light.on is not False

    @property
    def has_on_off(self) -> bool:
        return bool(self._flags & bp.CAP_ON_OFF)

    @property
    def mode(self) -> str:
        return self._d.mode

    @property
    def shown_rgb(self) -> RGB | None:
        if self.mode == MODE_FUN:
            c = parse_hex(self._d.fun_color)
            return c.rgb if c else None
        reading = self.coordinator.hub.coordinator.data.reading
        return reading.color.rgb if reading else None

    @property
    def brightness(self) -> int:
        return self._d.light.brightness

    @property
    def effects(self) -> list[EffectChoice]:
        return [EffectChoice(e.id, e.name, e.shows_color) for e in self._d.effects]

    @property
    def effect(self) -> int:
        return self._d.light.effect

    @property
    def speed(self) -> int:
        return self._d.light.speed

    @property
    def has_speed(self) -> bool:
        return bool(self._flags & bp.CAP_LIGHT)

    @property
    def has_text(self) -> bool:
        return bool(self._flags & bp.CAP_TEXT)

    @property
    def text(self) -> TextState | None:
        t = self._d.text
        if t is None:
            return None
        return TextState(
            message=t.message,
            on=t.on,
            letters=_letters(t.auto_color, "#{:02x}{:02x}{:02x}".format(*t.color)),
            turn=t.turn * 90,
            speed=t.speed,
            max=bp.TEXT_MAX,
        )

    @property
    def can_blink(self) -> bool:
        return bool(self._flags & bp.CAP_IDENTIFY)

    async def async_change(
        self,
        *,
        on: bool | None = None,
        mode: str | None = None,
        fun_rgb: RGB | None = None,
        brightness: int | None = None,
        effect: int | None = None,
        speed: int | None = None,
    ) -> None:
        if on is not None and not self.has_on_off:
            if on:
                on = None
            else:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_on_off")
        new_mode = mode or (MODE_FUN if fun_rgb is not None else self.mode)
        effect, new_mode = _effect_after(self.effects, self.effect, effect, new_mode)
        light_changes: dict[str, Any] = {}
        if on is not None:
            light_changes["on"] = on
        if brightness is not None:
            light_changes["brightness"] = max(1, min(int(brightness), 255))
        if effect is not None and effect != self.effect:
            light_changes["effect"] = effect
        if speed is not None:
            light_changes["speed"] = max(1, min(int(speed), 255))
        if light_changes:
            await self.coordinator.async_set_light(**light_changes)
        fun_hex = "#{:02x}{:02x}{:02x}".format(*fun_rgb) if fun_rgb is not None else None
        if new_mode != self.mode or fun_hex is not None:
            await self.coordinator.async_set_mode(new_mode, fun_hex)

    async def async_set_text(
        self,
        *,
        message: str | None = None,
        on: bool | None = None,
        letters: str | None = None,
        turn: int | None = None,
        speed: int | None = None,
    ) -> None:
        current = self._d.text
        if current is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_text")
        changes: dict[str, Any] = {}
        if message is not None:
            changes["message"] = message
        if on is not None:
            changes["on"] = on
        if letters is not None:
            changes["auto_color"] = letters == LETTERS_AUTO
            if letters != LETTERS_AUTO:
                c = parse_hex(_LETTER_HEX.get(letters, letters))
                if c is not None:
                    changes["color"] = c.rgb
        if turn is not None:
            changes["turn"] = (turn // 90) & 0x03
        if speed is not None:
            changes["speed"] = max(1, min(int(speed), 255))
        if changes:
            await self.coordinator.async_set_text(**changes)

    async def async_blink(self) -> None:
        await self.coordinator.async_identify()
