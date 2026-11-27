"""Constants for the CheerLights integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "cheerlights"
MANUFACTURER: Final = "CheerLights"

# What a config entry is: the color everyone shares, one Wi-Fi light, or one Bluetooth light.
CONF_KIND: Final = "kind"
KIND_COLOR: Final = "color"
KIND_WIFI: Final = "wifi"
KIND_BLUETOOTH: Final = "bluetooth"
COLOR_UNIQUE_ID: Final = "color"

CONF_NAME: Final = "name"
CONF_FLAGS: Final = "flags"  # a Bluetooth light's Info capability bits, kept so its entities exist before it connects

# The follow switch's options.
CONF_LIGHTS: Final = "lights"
CONF_ONLY_ON: Final = "only_on"
CONF_COLORS: Final = "colors"
COLORS_PUBLISHED: Final = "published"
COLORS_LED: Final = "led"

# A Bluetooth light's mode and fun color live in its entry's options, because Home Assistant plays the phone.
CONF_MODE: Final = "mode"
CONF_FUN_COLOR: Final = "fun_color"
MODE_CHEERLIGHTS: Final = "cheerlights"
MODE_FUN: Final = "fun"
MODES: Final = [MODE_CHEERLIGHTS, MODE_FUN]
DEFAULT_FUN_COLOR: Final = "#ff00ff"

WIFI_POLL_SECONDS: Final = 10
FIRMWARE_ON_OFF: Final = "0.8.0"
