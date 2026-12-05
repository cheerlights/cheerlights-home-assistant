# How it works

## The feed

The integration keeps its own MQTT connection to `mqtt.cheerlights.com` on port 1883 and subscribes to `hex`.
It does not use Home Assistant's MQTT integration, which connects to one broker, usually your own.

The broker keeps the current color as a retained message, so the color arrives as soon as the integration connects.
Each change after that arrives as it happens.
The feed runs while the color entry or any Bluetooth light is loaded, and stops when the last one unloads.

## When the color was set

A live change is dated when it arrives, and setting the same color again counts as a new set.
A retained message does not say when the color was set, so after a connect the integration reads the last entry of ThingSpeak channel 1417 once to get the time.
The last color and its time are kept in Home Assistant's storage, so after a restart the same color keeps its time and does not show up in the history as a new set.
A live change and ThingSpeak's entry for it are about a second apart; a reading of the same color within two minutes counts as the same set.

## When the network drops

The integration reconnects with a growing delay, from 2 seconds to 2 minutes.
When MQTT has been out of reach for 30 seconds, such as on a network that blocks port 1883, it reads ThingSpeak once a minute until MQTT comes back.
`binary_sensor.cheerlights_connected` is on while either source is live, and its `source` attribute says which.

## Wi-Fi lights

A light announces `_cheerlights._tcp` over mDNS, and Home Assistant offers it under Discovered.
When the light shows up at a new address, its entry follows it.
The integration then talks to the light over its [local HTTP API](https://github.com/cheerlights/cheerlights-firmware/blob/main/docs/wifi.md): it reads the state every 10 seconds, and each change is one request that answers with the whole state.
Discovery needs Home Assistant and the light on the same network segment; on a network that blocks multicast, add the light by its address instead.
[How it fits together](https://github.com/cheerlights/cheerlights-firmware/blob/main/docs/how-it-works.md), in the firmware's docs, shows the whole system.
