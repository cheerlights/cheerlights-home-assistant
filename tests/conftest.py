"""Shared fixtures: a feed the tests drive, and a Wi-Fi light served on localhost."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Generator
from datetime import UTC, datetime
from unittest.mock import patch

import aiomqtt
import pytest
from aiohttp import web

from custom_components.cheerlights.colors import parse_hex
from custom_components.cheerlights.feed import Reading, Status

from .fake_lights import FakeWifiLight

SET_AT = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None, mock_bluetooth: None) -> None:
    """Loads this integration from custom_components in every test.

    The integration depends on Home Assistant's Bluetooth, so every test that sets it up starts Bluetooth too;
    mock_bluetooth keeps that from reaching for a real adapter, which the test harness blocks.
    """


@pytest.fixture(autouse=True)
def no_real_broker(request: pytest.FixtureRequest) -> Generator[None]:
    """Fails a test that lets the integration reach for mqtt.cheerlights.com instead of using the feed fixture.

    The test harness blocks the connection anyway, but the client it leaves behind is cleaned up later, after its
    event loop has closed, and shows up as a warning in whichever test is running then.
    """
    tried: list[tuple[object, ...]] = []

    def client(*args: object, **_kwargs: object) -> None:
        tried.append(args)
        raise aiomqtt.MqttError("tests never connect to the real broker")

    with patch.object(aiomqtt, "Client", client):
        yield
    assert not tried, f"{request.node.name} connected to the real broker {tried[0]}; give it the feed fixture"


class FakeFeed:
    """Stands in for the MQTT feed: the test pushes readings and status through the same callbacks."""

    instances: list[FakeFeed] = []

    def __init__(
        self,
        _session: object,
        on_reading: Callable[[Reading], None],
        on_status: Callable[[Status], None],
        known: Reading | None = None,
    ) -> None:
        self.known = known
        self.on_reading = on_reading
        self.on_status = on_status
        self.running = False
        self.cancelled = False
        FakeFeed.instances.append(self)

    async def run(self) -> None:
        self.running = True
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    def push(self, hex_: str, set_at: datetime = SET_AT) -> Reading:
        reading = Reading(parse_hex(hex_), set_at)  # type: ignore[arg-type]
        self.on_reading(reading)
        return reading

    def live(self, source: str | None = "mqtt") -> None:
        self.on_status(Status(source is not None, source))


@pytest.fixture
def feed() -> Generator[Callable[[], FakeFeed]]:
    """Patches the hub's feed; call the fixture's value to get the one the hub started."""
    FakeFeed.instances.clear()
    with patch("custom_components.cheerlights.hub.Feed", FakeFeed):
        yield lambda: FakeFeed.instances[-1]


async def _serve(runner: web.AppRunner) -> int:
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]


@pytest.fixture
async def wifi_light(socket_enabled: None) -> AsyncGenerator[tuple[FakeWifiLight, int]]:
    """A firmware 0.8.0 Wi-Fi light on 127.0.0.1, and its port. light.move() serves it on a new port too."""
    light = FakeWifiLight()
    runner = web.AppRunner(light.app(), access_log=None)
    await runner.setup()
    light.move = lambda: _serve(runner)  # type: ignore[attr-defined]
    yield light, await _serve(runner)
    await runner.cleanup()
