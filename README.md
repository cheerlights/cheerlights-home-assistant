# CheerLights for Home Assistant

The CheerLights color in Home Assistant, your own lights following it, and CheerLights Wi-Fi and Bluetooth lights as devices.

[![Release](https://img.shields.io/github/v/release/cheerlights/cheerlights-home-assistant)](https://github.com/cheerlights/cheerlights-home-assistant/releases) [![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.3%2B-blue)](hacs.json) [![Validate](https://github.com/cheerlights/cheerlights-home-assistant/actions/workflows/validate.yaml/badge.svg)](https://github.com/cheerlights/cheerlights-home-assistant/actions/workflows/validate.yaml) [![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

![The CheerLights service in Home Assistant 2026.11: the Follow switch on, the Color sensor at Orange, set 9 minutes ago, and the feed connected](docs/images/cheerlights-device.png)

[CheerLights](https://cheerlights.com) is a global network of lights that all show the same color, set by anyone on the [CheerLights Discord](https://cheerlights.com/discord) or on [Bluesky](https://bsky.app/profile/cheerlights.bsky.social).
This integration brings that color into Home Assistant as a sensor, pushed over MQTT as it changes, with no YAML.
A Follow switch keeps any lights you pick on the current color.
Lights running the [CheerLights firmware](https://github.com/cheerlights/cheerlights-firmware) are found on their own, over mDNS on Wi-Fi or by Bluetooth, and become devices you control.

## Quick start

1. Install CheerLights from the Marketplace:
   - Home Assistant 2026.11 or later: open Settings, Marketplace, search for CheerLights, and choose Install.
     No restart is needed.
   - Home Assistant 2026.3 to 2026.10 with HACS: open HACS, search for CheerLights, download it, and restart Home Assistant.
2. Open Settings, Devices and services, Add integration, and pick CheerLights, then The CheerLights color.
   On 2026.11 or later, the Marketplace offers this step as soon as the install finishes.

Within a second you have `sensor.cheerlights_color` with the color everyone sees.
CheerLights Wi-Fi lights on the same network appear under Discovered; Bluetooth lights appear when a Bluetooth adapter or an ESPHome Bluetooth proxy hears them.

## Example

Someone set the color to orange, and a few minutes later Home Assistant 2026.11.3 showed these states and attributes, read on 2026-11-27.

```text
sensor.cheerlights_color: orange
  hex: "#ffa500"
  rgb_color: [255, 165, 0]
  led_rgb_color: [255, 64, 0]
sensor.cheerlights_color_set: 2026-11-27T16:43:25+00:00
binary_sensor.cheerlights_connected: on (source: mqtt)
```

The state is one of the eleven CheerLights colors, so an automation can trigger on a color by picking it from a list.
`led_rgb_color` is the value CheerLights lights send to LED strips, where some published colors look wrong.

## Features

- The color as an enum sensor, with its hex and RGB values, the RGB tuned for LED strips, and a sensor for when it was set.
- History and Activity show each color in its own color, on Home Assistant 2026.12 or later.
- Push over MQTT from `mqtt.cheerlights.com`, the current color on connect, and ThingSpeak while MQTT is out of reach.
- A Follow switch: the lights you pick change to each new color, take the current one when they come on or when a power blip or another app changes them, and by default only lights that are on change.
- CheerLights Wi-Fi lights found over mDNS, followed to a new address, and checked every 10 seconds.
- CheerLights Bluetooth lights found by their service, with Home Assistant sending them the color as the CheerLights app does.
- For each light: on and off, a color of your own (fun mode), brightness, the light's animations, speed, scrolling words on a grid, and Blink.
  The animations are in an Animation list on the light's device page, and in its Effect.
- Read-only for the shared color: setting it stays with Discord, Bluesky, and the CheerLights app.

![A CheerLights Matrix light on firmware 0.9.0 in Home Assistant 2026.11, with its Animation list open: Solid, Breathe, Sparkle, Ripple, Rainbow, and Flow](docs/images/light-animations.png)

## Limits

- Turning a light off from Home Assistant needs firmware 0.8.0 or later; older lights show as always on.
- A Bluetooth light needs a Bluetooth adapter or an ESPHome Bluetooth proxy in range, and each one keeps an active connection; an ESPHome proxy holds three by default.
- A phone running the CheerLights app and Home Assistant can both hold a Bluetooth light; the last one to write wins.
- Follow leaves brightness alone, and some bulbs show a saturated color wrong when dim: see [when a light shows the wrong color](docs/follow.md#when-a-light-shows-the-wrong-color).
- The CheerLights broker has no TLS port, so the color arrives over plain MQTT on port 1883.
- Tested on Home Assistant 2026.3.4 and 2026.11.3 with the live feed, TP-Link Kasa KL135 bulbs following the color, and a LilyGO T-Display and a Waveshare ESP32-S3-Matrix over Wi-Fi.
  Bluetooth lights are tested against a real Waveshare ESP32-S3-Matrix with the integration's wire format, not yet through Home Assistant's own Bluetooth.

## Documentation

- [Tutorial](docs/tutorial.md): from installing to your porch lights following the color, a CheerLights light as a device, and three automations.
- [Entities](docs/entities.md): every entity for the color and for each light, with its attributes.
- [Follow the color](docs/follow.md): picking lights, the options, and an automation instead.
- [Bluetooth lights](docs/bluetooth.md): adapters, ESPHome proxies, and sharing a light with the app.
- [How it works](docs/how-it-works.md): the feed, when a color counts as set, and what happens when the network drops.

## Development

The tests run Home Assistant's test harness in Docker, on Home Assistant 2026.3 and 2026.10:

```bash
sh scripts/test.sh 2026.10
sh scripts/test.sh 2026.3
```

`uv run scripts/mutants.py` plants six bugs and checks the tests catch each one.

## License

MIT, see [LICENSE](LICENSE).
CheerLights is a project by Hans Scharler.
