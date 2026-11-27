# Tutorial: CheerLights in Home Assistant

This tutorial takes you from installing the integration to your own lights following the color everyone shares.

By the end:

- Home Assistant shows the CheerLights color and when it was set.
- Your porch lights change to each new color whenever they are on.
- An LED strip follows the color with values tuned for LEDs.
- A CheerLights light on your desk is a device you control, and it turns off at bedtime.
- Home Assistant tells you when someone sets your favorite color.

The examples use one real setup: two TP-Link Kasa KL135 color bulbs on a front porch, a Philips Hue color lamp, a WLED strip, and a LilyGO T-Display running the CheerLights firmware.
Use your own lights in their place.

## What you need

- Home Assistant 2026.3 or later, with internet access.
- Lights in Home Assistant that take a color, for the Follow switch.
- For the device part, a light running the [CheerLights firmware](https://github.com/cheerlights/cheerlights-esp32) 0.8.0 or later, set up on the same network as Home Assistant.

## 1. Install the integration

On Home Assistant 2026.11 or later:

1. Open Settings, then Marketplace.
2. Choose Add from link, paste `https://github.com/cheerlights/cheerlights-home-assistant`, and choose Add.
3. The first time, the Marketplace asks you to connect GitHub.
   It reads public information only.
4. Open CheerLights in the Marketplace and download it.
5. Restart Home Assistant.

![The Marketplace's Add from a GitHub link dialog with the CheerLights repository link filled in](images/tutorial-add-from-link.png)

On Home Assistant 2026.3 to 2026.10, use HACS instead.
Open HACS, then the menu, then Custom repositories.
Add the same link with the type Integration, download CheerLights, and restart Home Assistant.

## 2. Add the CheerLights color

1. Open Settings, Devices and services, and choose Add integration.
2. Search for CheerLights and pick it.
3. Choose The CheerLights color, for automations and for your own lights to follow.

![The CheerLights menu: the CheerLights color, a Wi-Fi light by its address, or a Bluetooth light nearby](images/tutorial-add-menu.png)

A service called CheerLights appears with three entities:

- `sensor.cheerlights_color`: the color by name, such as `orange`.
- `sensor.cheerlights_color_set`: when someone set it.
- `binary_sensor.cheerlights_connected`: on while the color arrives live.

The color arrives within a second.
To see it change, set the color on the [CheerLights Discord](https://cheerlights.com/discord) with `/cheerlights blue`, or post `#cheerlights blue` on Bluesky.

![The CheerLights service in Home Assistant: the Follow switch, the Color sensor, Color set, and Connected](images/tutorial-color-service.png)

## 3. Make your lights follow the color

1. On the CheerLights integration's page, choose the gear next to CheerLights color.
2. Under Lights, add the lights that should follow.
   The example adds `light.front_porch_1`, `light.front_porch_2`, and `light.cheerlights`, the Hue lamp.
3. Leave Only change lights that are already on set.
   The porch bulbs come on at sunset by their own schedule, so they show the CheerLights color in the evening and nothing turns them on at night.
4. Leave Colors at As published, for bulbs.
5. Choose Submit, then turn on `switch.cheerlights_follow`.

![The Follow options: the lights to follow, Only change lights that are already on, and the colors to send](images/tutorial-follow-options.png)

The lights change to the current color at once, then to each new one.
Turning Follow off leaves them as they are.

## 4. Send LED colors to a strip

An LED strip shows some published colors badly: pink looks almost white and green looks dim.
The color sensor carries the values CheerLights lights use on LEDs in its `led_rgb_color` attribute.
Follow sends one kind of color to all its lights, so give the strip its own automation.

Open Settings, Automations and scenes, create an automation, choose Edit in YAML, and paste:

```yaml
alias: WLED follows CheerLights
triggers:
  - trigger: state
    entity_id: sensor.cheerlights_color_set
conditions:
  - condition: state
    entity_id: light.wled
    state: "on"
actions:
  - action: light.turn_on
    target:
      entity_id: light.wled
    data:
      rgb_color: "{{ state_attr('sensor.cheerlights_color', 'led_rgb_color') }}"
mode: queued
```

It triggers on Color set rather than on Color, so it also runs when someone sets the same color again.

## 5. Add a CheerLights light

A light running the CheerLights firmware on Wi-Fi announces itself on the network.
Open Settings, Devices and services.
The light appears under Discovered with its name, such as `CL-8F00`.
Choose Add, then Submit.

![A CheerLights light found on the network, under Discovered](images/tutorial-discovered.png)

If it does not appear, your network may block the multicast that discovery uses.
Add it by its address instead: Add integration, CheerLights, A CheerLights Wi-Fi light, by its address.
The light prints its address with `about` on its USB console, and its page shows it too.

The light becomes a device with on and off, brightness, its animations, a Mode, and Blink.
In CheerLights mode it shows the color everyone shares.
Picking a color for it in Home Assistant puts it in fun mode, showing your color on this light only.

![A CheerLights light as a device: on and off, Mode, and Blink, with its board and firmware](images/tutorial-light-device.png)

## 6. Turn the light off at bedtime

Lights on firmware 0.8.0 or later turn off and on from Home Assistant.
Create an automation in YAML:

```yaml
alias: Desk CheerLights light sleeps at night
triggers:
  - trigger: time
    at: "23:00:00"
    id: night
  - trigger: time
    at: "07:00:00"
    id: morning
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: night
        sequence:
          - action: light.turn_off
            target:
              entity_id: light.cl_8f00
    default:
      - action: light.turn_on
        target:
          entity_id: light.cl_8f00
```

Off keeps the light's mode, color, and animation, so it comes back on as it was.

## 7. Hear about your favorite color

Create an automation in YAML that posts a notification when someone sets the color to purple:

```yaml
alias: Someone set CheerLights to purple
triggers:
  - trigger: state
    entity_id: sensor.cheerlights_color
    to: purple
actions:
  - action: persistent_notification.create
    data:
      title: CheerLights is purple
      message: "Someone set CheerLights to purple at {{ as_timestamp(states('sensor.cheerlights_color_set')) | timestamp_custom('%-I:%M %p') }}."
```

## Where to go next

- [Entities](entities.md) lists every entity and attribute.
- [Follow the color](follow.md) covers the Follow options in detail.
- [Bluetooth lights](bluetooth.md) covers lights without Wi-Fi, through a Bluetooth adapter or an ESPHome proxy.
- [How it works](how-it-works.md) explains the feed and what happens when the network drops.
