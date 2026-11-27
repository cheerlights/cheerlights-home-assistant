"""The color feed's rules: what a retained message means, when a color was set, and the ThingSpeak fallback."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.cheerlights.colors import parse_hex
from custom_components.cheerlights.feed import FALLBACK_AFTER_S, FALLBACK_LIVE_S, Feed, Reading, Status

T0 = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


class Harness:
    """A feed with a fake ThingSpeak, a fixed wall clock, and a loop clock the test moves."""

    def __init__(self, thingspeak: Reading | None) -> None:
        self.thingspeak = thingspeak
        self.fetches = 0
        self.readings: list[Reading] = []
        self.statuses: list[Status] = []
        self.now = T0
        self.mono = 1000.0

        async def fetch(_session: object) -> Reading | None:
            self.fetches += 1
            return self.thingspeak

        self.feed = Feed(
            None,  # type: ignore[arg-type]  the fake fetch never uses a session
            self.readings.append,
            self.statuses.append,
            fetch=fetch,
            clock=lambda: self.now,
            loop_clock=lambda: self.mono,
        )


async def test_the_retained_color_takes_its_time_from_thingspeak() -> None:
    blue_at = T0 - timedelta(hours=2)
    h = Harness(Reading(parse_hex("#0000ff"), blue_at))
    await h.feed._on_message(b"#0000ff", True)
    assert h.readings == [Reading(parse_hex("#0000ff"), blue_at)]
    # The same retained color again, after a reconnect, is not a new set and keeps its time.
    await h.feed._on_message(b"#0000ff", True)
    assert len(h.readings) == 1 and h.fetches == 1


async def test_a_color_kept_from_before_a_restart_keeps_its_time() -> None:
    set_live = T0 - timedelta(minutes=30)
    h = Harness(Reading(parse_hex("#ffa500"), set_live + timedelta(seconds=1)))  # ThingSpeak dates it a second later
    h.feed.reading = Reading(parse_hex("#ffa500"), set_live)  # as the hub hands it over: known, not yet shown
    await h.feed._on_message(b"#ffa500", True)
    assert h.readings == [Reading(parse_hex("#ffa500"), set_live)]
    assert h.fetches == 0
    await h.feed._on_message(b"#ffa500", True)  # a reconnect: still the same set, shown once
    assert len(h.readings) == 1


async def test_a_kept_color_the_broker_no_longer_has_is_replaced() -> None:
    h = Harness(Reading(parse_hex("#0000ff"), T0 - timedelta(minutes=2)))
    h.feed.reading = Reading(parse_hex("#ffa500"), T0 - timedelta(hours=1))
    await h.feed._on_message(b"#0000ff", True)
    assert h.readings == [Reading(parse_hex("#0000ff"), T0 - timedelta(minutes=2))]


async def test_thingspeak_seeing_the_same_set_a_second_later_is_not_a_new_set() -> None:
    h = Harness(Reading(parse_hex("#ffa500"), T0 + timedelta(seconds=1)))
    await h.feed._on_message(b"#ffa500", False)  # live, dated on arrival
    h.feed._mqtt_down_since = h.mono - FALLBACK_AFTER_S
    await h.feed._fallback_step()
    assert h.readings == [Reading(parse_hex("#ffa500"), T0)]


async def test_a_retained_color_thingspeak_does_not_have_yet_is_dated_now() -> None:
    h = Harness(Reading(parse_hex("#ff0000"), T0 - timedelta(minutes=5)))
    await h.feed._on_message(b"#00ff00", True)
    assert h.readings == [Reading(parse_hex("#00ff00"), T0)]


async def test_a_live_set_is_a_new_reading_even_for_the_same_color() -> None:
    h = Harness(None)
    await h.feed._on_message(b"#ffa500", False)
    h.now = T0 + timedelta(minutes=3)
    await h.feed._on_message(b"#ffa500", False)
    assert [r.set_at for r in h.readings] == [T0, T0 + timedelta(minutes=3)]
    assert h.fetches == 0  # a live set needs no lookup


async def test_payloads_that_are_not_a_color_are_ignored() -> None:
    h = Harness(None)
    for payload in (b"", b"red", b"#12345", b"\xff\xfe"):
        await h.feed._on_message(payload, False)
    assert h.readings == []


async def test_thingspeak_takes_over_while_mqtt_is_down_and_hands_back() -> None:
    h = Harness(Reading(parse_hex("#800080"), T0 - timedelta(minutes=1)))
    h.feed._mqtt_down_since = h.mono
    # Down, but not for long: no poll yet, and not live.
    assert await h.feed._fallback_step() == 5.0
    assert h.fetches == 0 and h.feed.status == Status(False, None)
    h.mono += FALLBACK_AFTER_S
    await h.feed._fallback_step()
    assert h.fetches == 1
    assert h.feed.status == Status(True, "thingspeak")
    assert h.readings[-1].color.name == "purple"
    # The same entry polled again is not a new reading.
    await h.feed._fallback_step()
    assert len(h.readings) == 1
    # ThingSpeak stops answering: live for a while on the last poll, then not.
    h.thingspeak = None
    h.mono += FALLBACK_LIVE_S + 1
    await h.feed._fallback_step()
    assert h.feed.status == Status(False, None)
    # MQTT comes back: live over MQTT, and the fallback stands down.
    h.feed._mqtt_up = True
    h.feed._mqtt_down_since = None
    fetches = h.fetches
    await h.feed._fallback_step()
    assert h.feed.status == Status(True, "mqtt") and h.fetches == fetches
    assert [s.source for s in h.statuses] == ["thingspeak", None, "mqtt"]
