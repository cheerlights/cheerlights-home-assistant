"""The BLE wire formats against the vectors the firmware publishes (tests/fixtures/ble-vectors.json)."""

from __future__ import annotations

import json
from pathlib import Path

from custom_components.cheerlights import ble_protocol as bp
from custom_components.cheerlights.colors import PALETTE, Color, parse_hex

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "ble-vectors.json").read_text(encoding="utf-8"))
COLORS = json.loads((Path(__file__).parent / "fixtures" / "colors.json").read_text(encoding="utf-8"))


def test_palette_matches_the_published_colors() -> None:
    assert [(c.name, "#{:02x}{:02x}{:02x}".format(*c.rgb)) for c in PALETTE] == [
        (c["name"], c["hex"]) for c in COLORS["colors"]
    ]
    orange = parse_hex("#FFA500 ")
    assert orange == Color((0xFF, 0xA5, 0x00))
    assert orange.name == "orange" and orange.index == 9 and orange.led_rgb == (0xFF, 0x40, 0x00)
    odd = parse_hex("#123456")
    assert odd is not None and odd.name is None and odd.index == bp_palette_none() and odd.led_rgb == odd.rgb
    for bad in ("", "123456", "#12345", "#12345g", "red"):
        assert parse_hex(bad) is None


def bp_palette_none() -> int:
    from custom_components.cheerlights.colors import PALETTE_NONE

    return PALETTE_NONE


def test_frames_encode_as_published() -> None:
    for v in VECTORS["frame"]:
        rgb = tuple(bytes.fromhex(v["rgb"]))
        got = bp.encode_frame(rgb, v["paletteIndex"], v["sequence"], v["ageMinutes"], v["stale"])
        assert got.hex() == v["bytes"], v["name"]


def test_info_vectors_read_as_published() -> None:
    for v in VECTORS["info"] + VECTORS["infoNewer"]:
        info = bp.parse_info(bytes.fromhex(v["bytes"]))
        assert info is not None, v["name"]
        assert info.firmware == v["firmware"], v["name"]
        assert info.has_light == v.get("light", False), v["name"]
        assert info.needs_setup == v.get("needsSetup", False), v["name"]
        assert info.has_identify == v.get("identify", False), v["name"]
        assert info.has_text == v.get("text", False), v["name"]
        assert info.has_on_off == v.get("onOff", False), v["name"]
        assert info.board == v.get("board"), v["name"]
    assert bp.parse_info(b"\x01\x00\x08\x00") is None


def test_light_vectors() -> None:
    for v in VECTORS["light"] + VECTORS["lightClamped"] + VECTORS["lightNewer"]:
        light = bp.parse_light(bytes.fromhex(v["bytes"]))
        assert light is not None, v["name"]
        assert (light.brightness, light.effect, light.speed) == (v["brightness"], v["effect"], v["speed"]), v["name"]
        assert light.on == v.get("on"), v["name"]
    for v in VECTORS["lightRejected"]:
        assert bp.parse_light(bytes.fromhex(v["bytes"])) is None, v["name"]
    for v in VECTORS["light"]:
        light = bp.Light(v["brightness"], v["effect"], v["speed"], v.get("on"))
        assert bp.encode_light(light).hex() == v["bytes"], v["name"]


def test_effects_vectors() -> None:
    for v in VECTORS["effects"] + VECTORS["effectsNewer"]:
        effects = bp.parse_effects(bytes.fromhex(v["bytes"]))
        assert effects is not None, v["name"]
        assert [(e.id, e.name, e.shows_color) for e in effects] == [
            (e["id"], e["name"], bool(e["flags"] & 1)) for e in v["entries"]
        ], v["name"]


def test_text_vectors() -> None:
    for v in VECTORS["text"] + VECTORS["textNewer"]:
        text = bp.parse_text(bytes.fromhex(v["bytes"]))
        assert text is not None, v["name"]
        assert text.message == v["message"], v["name"]
        assert (text.on, text.auto_color, text.speed, text.turn * 90, text.refusal) == (
            v["on"],
            v["auto"],
            v["speed"],
            v["turn"],
            v["refusal"],
        ), v["name"]
        assert text.color == tuple(bytes.fromhex(v["rgb"])), v["name"]
    for v in VECTORS["textRejected"]:
        assert bp.parse_text(bytes.fromhex(v["bytes"])) is None, v["name"]
    for v in VECTORS["textWrite"]:
        text = bp.Text(
            message=v["typed"],
            on=v["on"],
            auto_color=v["auto"],
            turn=v["turn"] // 90,
            speed=v["speed"],
            color=tuple(bytes.fromhex(v["rgb"])),
        )
        assert bp.encode_text(text).hex() == v["bytes"], v["name"]


def test_identify_is_one_byte() -> None:
    assert bp.IDENTIFY.hex() == VECTORS["identify"][0]["bytes"]
