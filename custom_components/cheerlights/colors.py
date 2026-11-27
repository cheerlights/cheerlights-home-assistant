"""The CheerLights palette: each color's published value and the value tuned for LEDs.

The published values come from the live feed. The LED values are the ones the CheerLights firmware sends to
addressable LEDs, picked by eye on a strip, because a strip shows some published colors badly: pink comes out
almost white and green dim.
"""

from __future__ import annotations

from dataclasses import dataclass

RGB = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class PaletteColor:
    """A color anyone can set."""

    name: str
    rgb: RGB
    led_rgb: RGB


PALETTE: tuple[PaletteColor, ...] = (
    PaletteColor("red", (0xFF, 0x00, 0x00), (0xFF, 0x00, 0x00)),
    PaletteColor("green", (0x00, 0x80, 0x00), (0x00, 0xFF, 0x00)),
    PaletteColor("blue", (0x00, 0x00, 0xFF), (0x00, 0x00, 0xFF)),
    PaletteColor("cyan", (0x00, 0xFF, 0xFF), (0x00, 0xFF, 0xFF)),
    PaletteColor("white", (0xFF, 0xFF, 0xFF), (0xFF, 0xFF, 0xFF)),
    PaletteColor("oldlace", (0xFD, 0xF5, 0xE6), (0xFF, 0x90, 0x40)),
    PaletteColor("purple", (0x80, 0x00, 0x80), (0x60, 0x00, 0xC0)),
    PaletteColor("magenta", (0xFF, 0x00, 0xFF), (0xFF, 0x00, 0xFF)),
    PaletteColor("yellow", (0xFF, 0xFF, 0x00), (0xFF, 0xC0, 0x00)),
    PaletteColor("orange", (0xFF, 0xA5, 0x00), (0xFF, 0x40, 0x00)),
    PaletteColor("pink", (0xFF, 0xC0, 0xCB), (0xFF, 0x24, 0x54)),
)
NAMES: tuple[str, ...] = tuple(c.name for c in PALETTE)
_BY_RGB = {c.rgb: c for c in PALETTE}
PALETTE_NONE = 0xFF


@dataclass(frozen=True, slots=True)
class Color:
    """A CheerLights color as published: a palette color, or in principle any RGB value."""

    rgb: RGB

    @property
    def hex(self) -> str:
        return "#{:02x}{:02x}{:02x}".format(*self.rgb)

    @property
    def palette(self) -> PaletteColor | None:
        return _BY_RGB.get(self.rgb)

    @property
    def name(self) -> str | None:
        """The palette name, or None for a color outside the palette."""
        p = self.palette
        return p.name if p else None

    @property
    def index(self) -> int:
        """The palette index the Bluetooth color frame carries, or PALETTE_NONE."""
        p = self.palette
        return PALETTE.index(p) if p else PALETTE_NONE

    @property
    def led_rgb(self) -> RGB:
        """The value for LEDs: the tuned palette value, or the color itself outside the palette."""
        p = self.palette
        return p.led_rgb if p else self.rgb


def parse_hex(text: str) -> Color | None:
    """Reads "#rrggbb", as the feed publishes it, ignoring case and spaces around it."""
    t = text.strip()
    if len(t) != 7 or t[0] != "#":
        return None
    try:
        value = int(t[1:], 16)
    except ValueError:
        return None
    return Color(((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF))
