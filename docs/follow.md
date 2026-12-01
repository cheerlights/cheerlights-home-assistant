# Follow the color

The Follow switch makes lights you already have, such as Hue bulbs or a WLED strip, change to each new CheerLights color.

## Pick the lights

1. Open Settings, Devices and services, CheerLights, and choose the gear next to CheerLights color.
2. Pick the lights.
3. Leave Only change lights that are already on set, unless you want the lights to come on by themselves when the color changes.
4. Choose the colors: As published suits bulbs; Tuned for LED strips sends the values CheerLights lights use on LEDs.
5. Turn on `switch.cheerlights_follow`.

The lights change at once to the current color, then to each new one.
A picked light that comes on later, such as a porch bulb on a timer or a wall switch, takes the current color as it comes on.
A light added to the list while Follow is on takes the current color when you save the options.
Turning Follow off leaves them as they are.

CheerLights lights in the list are skipped: in CheerLights mode they follow the color already, and Follow would move them to fun mode.

## The same thing as an automation

For a rule of your own, such as only in the evening, use the color sensor in an automation instead of the switch:

```yaml
alias: Porch follows CheerLights in the evening
triggers:
  - trigger: state
    entity_id: sensor.cheerlights_color
conditions:
  - condition: time
    after: "17:00:00"
    before: "23:00:00"
actions:
  - action: light.turn_on
    target:
      entity_id: light.porch
    data:
      rgb_color: "{{ state_attr('sensor.cheerlights_color', 'rgb_color') }}"
```

A state trigger fires when the color changes.
When someone sets the same color again, the state does not change; trigger on `sensor.cheerlights_color_set` to catch every set.
