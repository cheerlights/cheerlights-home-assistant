"""The CheerLights color feed: MQTT push from mqtt.cheerlights.com, with ThingSpeak for when a color was set.

No Home Assistant imports, so the client can move into a library on its own.

The broker keeps the current color as a retained message on `hex`, so a new subscriber has it at once, and each
change after arrives as it happens. A retained message says nothing about when the color was set, so the feed
reads ThingSpeak channel 1417 once after each connect for that. When MQTT cannot connect, such as on a network
that blocks port 1883, the feed polls ThingSpeak instead until MQTT comes back.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiohttp
import aiomqtt

from .colors import Color, parse_hex

_LOGGER = logging.getLogger(__name__)

MQTT_HOST = "mqtt.cheerlights.com"
MQTT_PORT = 1883
MQTT_TOPIC = "hex"
THINGSPEAK_LAST = "https://api.thingspeak.com/channels/1417/feeds/last.json"

RETRY_FIRST_S = 2.0
RETRY_MAX_S = 120.0
FALLBACK_AFTER_S = 30.0  # MQTT down this long, and ThingSpeak takes over
FALLBACK_EVERY_S = 60.0
FALLBACK_LIVE_S = 150.0  # a ThingSpeak poll counts as live this long
SAME_SET_S = 120.0  # the same color dated this close is the same set, seen two ways
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=10)


@dataclass(frozen=True, slots=True)
class Reading:
    """The current color and when it was set."""

    color: Color
    set_at: datetime


@dataclass(frozen=True, slots=True)
class Status:
    """Whether the feed is hearing from CheerLights, and how."""

    live: bool
    source: str | None  # "mqtt", "thingspeak", or None while it hears nothing


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_time(text: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


async def fetch_last(session: aiohttp.ClientSession) -> Reading | None:
    """The last color ThingSpeak holds and when it was set, or None if ThingSpeak does not answer usefully."""
    try:
        async with session.get(THINGSPEAK_LAST, timeout=HTTP_TIMEOUT) as r:
            if r.status != 200:
                _LOGGER.debug("ThingSpeak answered %s", r.status)
                return None
            body: Any = await r.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("ThingSpeak did not answer: %s", err)
        return None
    if not isinstance(body, dict):
        return None
    color = parse_hex(str(body.get("field2") or ""))
    set_at = _parse_time(str(body.get("created_at") or ""))
    if color is None or set_at is None:
        return None
    return Reading(color, set_at)


class Feed:
    """Runs until cancelled, calling on_reading for each color and on_status when live or the source changes."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        on_reading: Callable[[Reading], None],
        on_status: Callable[[Status], None],
        *,
        host: str = MQTT_HOST,
        port: int = MQTT_PORT,
        topic: str = MQTT_TOPIC,
        fetch: Callable[[aiohttp.ClientSession], Awaitable[Reading | None]] = fetch_last,
        clock: Callable[[], datetime] = _now,
        loop_clock: Callable[[], float] | None = None,
        known: Reading | None = None,
    ) -> None:
        """known is the last reading from before a restart: if the broker still has that color, it keeps its time."""
        self._session = session
        self._on_reading = on_reading
        self._on_status = on_status
        self._host, self._port, self._topic = host, port, topic
        self._fetch = fetch
        self._clock = clock
        self._loop_clock = loop_clock
        self.reading: Reading | None = known
        self._published = False  # whether the current reading has gone out; a known one waits for confirmation
        self.status = Status(False, None)
        self._mqtt_up = False
        self._mqtt_down_since: float | None = None
        self._polled_at: float | None = None

    def _mono(self) -> float:
        return self._loop_clock() if self._loop_clock else asyncio.get_running_loop().time()

    async def run(self) -> None:
        """Runs MQTT and the ThingSpeak fallback side by side until cancelled."""
        self._mqtt_down_since = self._mono()
        async with asyncio.TaskGroup() as tg:
            tg.create_task(self._mqtt_loop())
            tg.create_task(self._fallback_loop())

    # --- state ---

    def _set_status(self) -> None:
        if self._mqtt_up:
            status = Status(True, "mqtt")
        elif self._polled_at is not None and self._mono() - self._polled_at < FALLBACK_LIVE_S:
            status = Status(True, "thingspeak")
        else:
            status = Status(False, None)
        if status != self.status:
            self.status = status
            self._on_status(status)

    def _publish(self, reading: Reading) -> None:
        self.reading = reading
        self._published = True
        self._on_reading(reading)

    def _same_set(self, reading: Reading) -> bool:
        """Whether a reading is the set already known: the same color, dated within SAME_SET_S of it.

        A live set is dated when it arrives and ThingSpeak dates it when it stores it, a second or so apart, so the
        same set seen both ways must not count twice.
        """
        known = self.reading
        return (
            known is not None
            and known.color == reading.color
            and abs((reading.set_at - known.set_at).total_seconds()) <= SAME_SET_S
        )

    def _publish_known(self) -> None:
        """Shows the known reading once, such as the one kept from before a restart when the broker confirms it."""
        if self.reading is not None and not self._published:
            self._publish(self.reading)

    # --- MQTT ---

    async def _mqtt_loop(self) -> None:
        delay = RETRY_FIRST_S
        while True:
            try:
                async with aiomqtt.Client(self._host, self._port, keepalive=60, timeout=15) as client:
                    await client.subscribe(self._topic)
                    self._mqtt_up = True
                    self._mqtt_down_since = None
                    self._set_status()
                    delay = RETRY_FIRST_S
                    _LOGGER.debug("Connected to %s:%s", self._host, self._port)
                    async for message in client.messages:
                        await self._on_message(message.payload, message.retain)
            except aiomqtt.MqttError as err:
                _LOGGER.debug("MQTT %s:%s: %s", self._host, self._port, err)
            if self._mqtt_up:
                _LOGGER.info("Lost the CheerLights feed at %s; reconnecting", self._host)
            self._mqtt_up = False
            if self._mqtt_down_since is None:
                self._mqtt_down_since = self._mono()
            self._set_status()
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_S)

    async def _on_message(self, payload: Any, retained: bool) -> None:
        text = payload.decode("utf-8", "replace") if isinstance(payload, bytes | bytearray) else str(payload)
        color = parse_hex(text)
        if color is None:
            _LOGGER.debug("Ignored payload %r", text)
            return
        if not retained:
            # Someone set the color just now, even if it is the same color as before.
            self._publish(Reading(color, self._clock()))
            return
        # The stored color, sent on connect. Keep the time already known for it, or ask ThingSpeak when it was set.
        if self.reading is not None and self.reading.color == color:
            self._publish_known()
            return
        last = await self._fetch(self._session)
        set_at = last.set_at if last is not None and last.color == color else self._clock()
        self._publish(Reading(color, set_at))

    # --- ThingSpeak fallback ---

    async def _fallback_loop(self) -> None:
        while True:  # noqa: ASYNC110  a timed poll, not a wait for an event
            await asyncio.sleep(await self._fallback_step())

    async def _fallback_step(self) -> float:
        """Polls ThingSpeak once if MQTT has been down long enough; returns how long to wait before the next step."""
        down = self._mqtt_down_since
        if self._mqtt_up or down is None or self._mono() - down < FALLBACK_AFTER_S:
            self._set_status()
            return 5.0
        last = await self._fetch(self._session)
        if last is not None:
            self._polled_at = self._mono()
            if self._same_set(last):
                self._publish_known()
            elif self.reading is None or last.set_at > self.reading.set_at or last.color != self.reading.color:
                self._publish(last)
        self._set_status()
        return FALLBACK_EVERY_S
