"""The CheerLights BLE profile's wire formats, protocol version 1.

The profile is documented in the firmware repository, docs/ble-profile.md, with test vectors in
docs/ble-vectors.json. No Home Assistant or Bluetooth imports, so every format is tested on its own.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .colors import RGB

SERVICE_UUID = "b73a0a04-bdb7-4051-9135-815aac2abaa3"
COLOR_UUID = "0fc3891d-11a7-408c-9283-b14dffc5bcff"
INFO_UUID = "3554cfbc-0bcc-47f2-9af2-3b313c97a59d"
LIGHT_UUID = "0a8345b7-afa9-47df-9d63-e98130514e19"
EFFECTS_UUID = "c4fa31c4-e81e-49d2-be0c-530c01865776"
IDENTIFY_UUID = "ee2d928a-492c-4ef4-a9be-b3dadd663819"
TEXT_UUID = "ed858a13-e5b3-48eb-993a-2440da02a36c"

PROTOCOL_VERSION = 1
LIGHT_VERSION = 1
EFFECTS_VERSION = 3
TEXT_VERSION = 1
IDENTIFY = bytes([1])

CAP_DISPLAY = 0x01
CAP_OFF_CONTROL = 0x02
CAP_LIGHT = 0x04
CAP_NEEDS_SETUP = 0x08
CAP_IDENTIFY = 0x10
CAP_TEXT = 0x20
CAP_ON_OFF = 0x40

TEXT_MAX = 64
TEXT_REFUSALS = {
    1: "The light cannot show a character in those words.",
    2: "Those words are longer than 64 characters.",
}


def encode_frame(rgb: RGB, palette_index: int, sequence: int, age_minutes: int, stale: bool) -> bytes:
    """The 10-byte Color frame."""
    return bytes([(PROTOCOL_VERSION << 4) | (1 if stale else 0), palette_index & 0xFF, *rgb]) + struct.pack(
        "<HHB", sequence & 0xFFFF, max(0, min(age_minutes, 0xFFFF)), 0
    )


@dataclass(frozen=True, slots=True)
class Info:
    """What the light is and what it has."""

    protocol: int
    firmware: str
    flags: int
    board: str | None

    @property
    def needs_setup(self) -> bool:
        return bool(self.flags & CAP_NEEDS_SETUP)

    @property
    def has_light(self) -> bool:
        return bool(self.flags & CAP_LIGHT)

    @property
    def has_identify(self) -> bool:
        return bool(self.flags & CAP_IDENTIFY)

    @property
    def has_text(self) -> bool:
        return bool(self.flags & CAP_TEXT)

    @property
    def has_on_off(self) -> bool:
        return bool(self.flags & CAP_ON_OFF)


def parse_info(data: bytes) -> Info | None:
    if len(data) < 5:
        return None
    board = None
    if len(data) >= 6:
        n = data[5]
        if len(data) >= 6 + n:
            try:
                board = data[6 : 6 + n].decode("utf-8")
            except UnicodeDecodeError:
                board = None
    return Info(data[0], f"{data[1]}.{data[2]}.{data[3]}", data[4], board)


@dataclass(frozen=True, slots=True)
class Light:
    """Brightness, effect, speed, and, on firmware that has it, on or off (None when the light did not say)."""

    brightness: int = 255
    effect: int = 0
    speed: int = 128
    on: bool | None = None


def parse_light(data: bytes) -> Light | None:
    if len(data) < 4 or data[0] != LIGHT_VERSION:
        return None
    on = bool(data[4] & 0x01) if len(data) >= 5 else None
    return Light(data[1] or 1, data[2], data[3] or 1, on)


def encode_light(light: Light) -> bytes:
    """Five bytes when on is set, so the light turns on or off; four bytes leave it as it is."""
    base = bytes(
        [LIGHT_VERSION, max(1, min(light.brightness, 255)), light.effect & 0xFF, max(1, min(light.speed, 255))]
    )
    return base if light.on is None else base + bytes([0x01 if light.on else 0x00])


@dataclass(frozen=True, slots=True)
class Effect:
    id: int
    name: str
    shows_color: bool


def parse_effects(data: bytes) -> list[Effect] | None:
    if len(data) < 2 or data[0] != EFFECTS_VERSION:
        return None
    count, pos, out = data[1], 2, []
    for _ in range(count):
        if pos >= len(data):
            break
        size = data[pos]
        entry = data[pos + 1 : pos + 1 + size]
        pos += 1 + size
        if len(entry) < 3 or len(entry) < 3 + entry[2]:
            break
        try:
            name = entry[3 : 3 + entry[2]].decode("utf-8")
        except UnicodeDecodeError:
            name = f"Effect {entry[0]}"
        out.append(Effect(entry[0], name, bool(entry[1] & 0x01)))
    return out


@dataclass(frozen=True, slots=True)
class Text:
    """The words a grid scrolls, and how."""

    message: str = ""
    on: bool = False
    auto_color: bool = True
    turn: int = 0  # quarter turns clockwise, 0 to 3
    speed: int = 128
    color: RGB = (0xFF, 0xFF, 0xFF)
    refusal: int = 0  # in a read: why the light turned down the last write


def parse_text(data: bytes) -> Text | None:
    if len(data) < 8 or data[0] != TEXT_VERSION:
        return None
    length = data[7]
    if len(data) < 8 + length:
        return None
    flags = data[1]
    return Text(
        message=data[8 : 8 + length].decode("utf-8", "replace"),
        on=bool(flags & 0x01),
        auto_color=bool(flags & 0x02),
        turn=(flags >> 2) & 0x03,
        speed=data[2] or 1,
        color=(data[3], data[4], data[5]),
        refusal=data[6],
    )


def encode_text(text: Text) -> bytes:
    """A write: the words as typed, and refusal zero. The light applies its own rules: no words turn the text off,
    and a speed of 0 reads as 1."""
    message = text.message.encode("utf-8")[:255]
    flags = (0x01 if text.on else 0) | (0x02 if text.auto_color else 0) | ((text.turn & 0x03) << 2)
    return bytes([TEXT_VERSION, flags, text.speed & 0xFF, *text.color, 0, len(message)]) + message
