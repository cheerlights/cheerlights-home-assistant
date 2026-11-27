"""Stand-ins for CheerLights lights that follow the firmware's documented rules (docs/wifi.md, docs/ble-profile.md).

A Wi-Fi light is a real HTTP server on localhost. A Bluetooth light is a GATT client double: the integration writes
and reads its characteristics as it would over the air, and the double applies the profile's rules to them.
"""

from __future__ import annotations

import copy
import re
from dataclasses import replace
from typing import Any

from aiohttp import web

from custom_components.cheerlights import ble_protocol as bp

LED_EFFECTS = [
    {"id": 0, "name": "Solid", "showsColor": True},
    {"id": 1, "name": "Breathe", "showsColor": True},
    {"id": 2, "name": "Sparkle", "showsColor": True},
    {"id": 3, "name": "Ripple", "showsColor": True},
    {"id": 4, "name": "Rainbow", "showsColor": False},
]


class FakeWifiLight:
    """GET /api/v1/info and /state, POST /state (all or nothing) and /identify, as firmware 0.8.0 answers them."""

    def __init__(self, *, on_off: bool = True, text: bool = True, blink: bool = True) -> None:
        self.info = {
            "api": 1,
            "name": "CL-6B70",
            "fw": "0.8.0" if on_off else "0.7.0",
            "chip": "esp32s3",
            "board": "Waveshare ESP32-S3-Matrix, 8x8",
            "output": "pixels",
        }
        self.state: dict[str, Any] = {
            "mode": "cheerlights",
            "cheerlights": {"name": "orange", "hex": "#ffa500", "live": True},
            "fun": {"hex": "#ff00ff"},
            "brightness": 255,
            "effect": 0,
            "speed": 128,
            "effects": copy.deepcopy(LED_EFFECTS),
        }
        if on_off:
            self.state = {"on": True, **self.state}
        if text:
            self.state["text"] = {"message": "", "on": False, "color": "auto", "speed": 128, "turn": 0, "max": 64}
        self.blink = blink
        self.posts: list[dict[str, Any]] = []
        self.blinks = 0
        self.down = False
        self.state_reads = 0

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/api/v1/info", self._info)
        app.router.add_get("/api/v1/state", self._get_state)
        app.router.add_post("/api/v1/state", self._post_state)
        app.router.add_post("/api/v1/identify", self._identify)
        return app

    async def _info(self, _request: web.Request) -> web.Response:
        if self.down:
            raise web.HTTPServiceUnavailable
        return web.json_response(self.info)

    async def _get_state(self, _request: web.Request) -> web.Response:
        self.state_reads += 1
        if self.down:
            raise web.HTTPServiceUnavailable
        return web.json_response(self.state)

    async def _identify(self, _request: web.Request) -> web.Response:
        if not self.blink:
            return web.json_response({"error": "No such path."}, status=404)
        self.blinks += 1
        return web.json_response({"identifying": 3000})

    async def _post_state(self, request: web.Request) -> web.Response:
        if request.content_type != "application/json":
            return web.json_response({"error": "Send the body as JSON."}, status=415)
        body = await request.json()
        self.posts.append(body)
        why = self._apply(body)
        if why is not None:
            return web.json_response({"error": why}, status=400)
        return web.json_response(self.state)

    def _apply(self, body: dict[str, Any]) -> str | None:
        nxt = copy.deepcopy(self.state)
        if "on" in body and "on" in nxt:  # older firmware ignores fields it does not know
            if not isinstance(body["on"], bool):
                return "on is true or false."
            nxt["on"] = body["on"]
        if "mode" in body:
            if body["mode"] not in ("fun", "cheerlights"):
                return "mode is cheerlights or fun."
            nxt["mode"] = body["mode"]
        if "fun" in body:
            hex_ = (body["fun"] or {}).get("hex", "") if isinstance(body["fun"], dict) else ""
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", hex_):
                return "fun is an object with hex."
            nxt["fun"] = {"hex": hex_.lower()}
        for key in ("brightness", "speed"):
            if key in body:
                v = body[key]
                if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 255:
                    return f"{key} is a whole number, 1 to 255."
                nxt[key] = v
        effect = body.get("effect")
        if effect is not None:
            if not any(e["id"] == effect for e in nxt["effects"]):
                return "effect is an id from this light's effects."
            nxt["effect"] = effect
        shows = next(e["showsColor"] for e in nxt["effects"] if e["id"] == nxt["effect"])
        if nxt["mode"] == "cheerlights" and not shows:
            if effect is not None:
                return "In CheerLights mode the light takes only effects that show the color."
            nxt["effect"] = 0
        if "text" in body:
            if "text" not in nxt:
                return "This light cannot show text. It needs a grid of at least 8 by 8 LEDs."
            t = body["text"]
            if "message" in t:
                kept = t["message"].replace("\u2019", "'")
                if any(not " " <= c <= "~" for c in kept):
                    return "The text has a character this light cannot show."
                if len(kept) > 64:
                    return "The text is longer than 64 characters."
                nxt["text"]["message"] = kept
            for key in ("on", "color", "speed", "turn"):
                if key in t:
                    nxt["text"][key] = t[key]
            if not nxt["text"]["message"]:
                if t.get("on"):
                    return "Set the words first."
                nxt["text"]["on"] = False
        self.state = nxt
        return None


class FakeGattLight:
    """The GATT side of a Bluetooth light on firmware 0.8.0: what the integration writes, and what it reads back."""

    def __init__(self, *, on_off: bool = True, text: bool = True) -> None:
        flags = bp.CAP_DISPLAY | bp.CAP_LIGHT | bp.CAP_IDENTIFY | (bp.CAP_TEXT if text else 0)
        flags |= bp.CAP_ON_OFF if on_off else 0
        board = b"Waveshare ESP32-S3-Matrix, 8x8"
        self.info = bytes([1, 0, 8 if on_off else 7, 0, flags, len(board)]) + board
        self.light = bp.Light(255, 0, 128, True if on_off else None)
        self.on_off = on_off
        self.text = bp.Text() if text else None
        self.frames: list[bytes] = []
        self.light_writes: list[bytes] = []
        self.identifies = 0
        self.is_connected = True

    def effects_value(self) -> bytes:
        out = bytes([bp.EFFECTS_VERSION, len(LED_EFFECTS)])
        for e in LED_EFFECTS:
            name = e["name"].encode()
            out += bytes([3 + len(name), e["id"], 1 if e["showsColor"] else 0, len(name)]) + name
        return out

    async def read_gatt_char(self, uuid: str) -> bytearray:
        if uuid == bp.INFO_UUID:
            return bytearray(self.info)
        if uuid == bp.LIGHT_UUID:
            return bytearray(bp.encode_light(self.light))
        if uuid == bp.EFFECTS_UUID:
            return bytearray(self.effects_value())
        if uuid == bp.COLOR_UUID:
            return bytearray(self.frames[-1] if self.frames else bytes(10))
        if uuid == bp.TEXT_UUID and self.text is not None:
            t = self.text
            message = t.message.encode()
            flags = (1 if t.on else 0) | (2 if t.auto_color else 0) | (t.turn << 2)
            return bytearray(bytes([1, flags, t.speed, *t.color, t.refusal, len(message)]) + message)
        raise AssertionError(f"read of an unknown characteristic {uuid}")

    async def write_gatt_char(self, uuid: str, data: bytes, response: bool = True) -> None:
        data = bytes(data)
        if uuid == bp.COLOR_UUID:
            self.frames.append(data)
        elif uuid == bp.LIGHT_UUID:
            self.light_writes.append(data)
            parsed = bp.parse_light(data)
            assert parsed is not None
            # A four-byte write leaves on or off as it was.
            on = parsed.on if parsed.on is not None and self.on_off else self.light.on
            self.light = bp.Light(parsed.brightness, parsed.effect, parsed.speed, on)
        elif uuid == bp.IDENTIFY_UUID:
            self.identifies += 1
        elif uuid == bp.TEXT_UUID and self.text is not None:
            written = bp.parse_text(data)
            assert written is not None
            if len(written.message) > 64:
                self.text = _with(self.text, refusal=2)  # keeps its words and says why
            else:
                self.text = _with(written, on=written.on and bool(written.message), refusal=0)
        else:
            raise AssertionError(f"write to an unknown characteristic {uuid}")

    async def disconnect(self) -> None:
        self.is_connected = False


def _with(text: bp.Text, **changes: Any) -> bp.Text:
    return replace(text, **changes)
