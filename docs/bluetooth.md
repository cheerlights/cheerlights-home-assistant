# Bluetooth lights

A CheerLights light set to Bluetooth has no network of its own: something nearby writes the color to it.
With this integration, Home Assistant writes it, as the CheerLights app does from a phone.

## What it needs

- A Bluetooth adapter Home Assistant can use, or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) within range of the light with active connections turned on.
- The light set up and set to Bluetooth, on the [install page](https://cheerlights.github.io/cheerlights-firmware/).

Home Assistant finds the light by the CheerLights service it advertises, and offers it under Discovered.
It can also be added from Add integration, CheerLights, A CheerLights Bluetooth light nearby.

## What Home Assistant does

- Keeps a connection open to each light, and reconnects when the light comes back in range.
- Writes the CheerLights color on each change, and once a minute so the light knows how old the color is.
- Marks the color stale when the feed is lost, and the light dims it.
- In fun mode, writes your own color instead.
  The mode and the fun color are kept in Home Assistant, as the app keeps them on a phone.
- Reads what the light has (animations, text, Blink, on and off) when it first connects, and adds the matching entities.

## Connections

Each light holds one active connection the whole time.
An ESPHome proxy has three connection slots by default, up to nine on the esp-idf framework, and other Bluetooth devices may use some of them.
Place a proxy near the lights, or add one, when a light stays unavailable.

## Sharing a light with the app

The light takes the color from whichever writes last.
If a phone with the CheerLights app is also connected, the light shows the phone's choices until Home Assistant writes again, at the next color change or the next minute.
Use one or the other for a given light.
