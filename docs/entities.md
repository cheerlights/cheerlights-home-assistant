# Entities

Entity IDs below are the ones Home Assistant gives by default.
A light's IDs start with its device name, such as `cl_6b70` for `CL-6B70`.

## The CheerLights color

Add it once, from Add integration, CheerLights, The CheerLights color.
It shows as a service called CheerLights.

| Entity | What it holds |
|---|---|
| `sensor.cheerlights_color` | The color by name: red, green, blue, cyan, white, oldlace, purple, magenta, yellow, orange, or pink. Unavailable until the first color arrives; after a restart it shows the last color at once |
| `sensor.cheerlights_color_set` | When someone set the color, as a timestamp |
| `binary_sensor.cheerlights_connected` | On while the color arrives live. Its `source` attribute is `mqtt`, or `thingspeak` while MQTT is out of reach |
| `switch.cheerlights_follow` | While on, the lights picked in the options change to each new color ([Follow the color](follow.md)) |

Attributes of `sensor.cheerlights_color`:

| Attribute | Example | Meaning |
|---|---|---|
| `hex` | `#ffa500` | The color as published |
| `rgb_color` | `[255, 165, 0]` | The same, as RGB, ready for `light.turn_on` |
| `led_rgb_color` | `[255, 64, 0]` | The value CheerLights lights send to LED strips, picked by eye on a strip; pink there is `[255, 36, 84]`, because the published pink looks almost white on LEDs |

A color outside the palette has no name, so the sensor's state is unknown while its attributes still carry the value.

On Home Assistant 2026.12 or later, History and Activity show each color in its own color.
White and old lace show a shade darker, `#e0e0e0` and `#f0dcb4`, so they stay visible on a light card.
The colors come from the CSS variables `--state-sensor-enum-<color>-color`, which the integration sets for every enum sensor with these states; a theme that sets `state-sensor-enum-<color>-color` overrides them.

## A CheerLights light

Each Wi-Fi or Bluetooth light is a device with these entities.
An entity appears only when the light has what it controls: text needs a grid of LEDs 8 by 8 or more, and Bluetooth lights say what they have when they first connect.

| Entity | What it does |
|---|---|
| `light.cl_6b70` | On and off, a color of your own, brightness, and the light's animations. Picking a color, or an animation that draws its own colors such as Rainbow, puts the light in fun mode |
| `select.cl_6b70_mode` | CheerLights follows the color everyone shares; Fun shows your own color on this light only |
| `select.cl_6b70_animation` | The light's animations by name, such as Solid, Breathe, Sparkle, Ripple, Rainbow, and Flow on a grid. The same choice as the light's Effect, shown on the device page so it is one tap away. Rainbow and the other animations that draw their own colors put the light in fun mode |
| `text.cl_6b70_words` | Words that scroll over the color, up to 64 characters. Setting words turns the text on; clearing them turns it off. From firmware 0.9.0 the light keeps accents, curly quotes, and symbols such as ♥; older firmware writes letters without their accents and curly quotes as plain ones |
| `switch.cl_6b70_scrolling_text` | Whether the words scroll; off keeps them for later |
| `select.cl_6b70_letters` | Auto, White, or Dark. Auto picks white letters on a dark color and dark letters on a light one |
| `select.cl_6b70_turn_letters` | Turns the letters 0, 90, 180, or 270 degrees, so they read upright however the grid is mounted |
| `number.cl_6b70_speed` | How fast the animation plays, 1 to 255. Not on a screen |
| `number.cl_6b70_text_speed` | How fast the words scroll, 1 to 255 |
| `button.cl_6b70_blink` | Blinks the light white for three seconds, even while it is off, so you can tell which light it is |

The device shows the board and the firmware version, and for a Wi-Fi light, Visit opens the light's own page.

When the light refuses a change, such as words with a character its font does not have, Home Assistant shows the light's reason and the light keeps what it had.
