"""Colors the CheerLights states in Home Assistant's History timeline and Activity dots.

Home Assistant gives each state of an enum sensor a chart color by its place in the list of options, so green
showed as yellow and purple as brown. From Home Assistant 2026.12, the timeline and the Activity dots take a
state's color from the CSS variable `--state-sensor-enum-<state>-color` when one is set.
This module serves a small script that sets those variables to the CheerLights colors, and asks the frontend to
load it on every page. A theme that sets the same variables wins: a theme's variables sit on the page's root
element, and these sit in a style sheet.
"""

from __future__ import annotations

import hashlib

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback

from .colors import PALETTE

URL = "/cheerlights/history-colors.js"

# The published white and old lace vanish against a light card, so the timeline shows them a shade darker.
SHADES = {"white": "#e0e0e0", "oldlace": "#f0dcb4"}


def history_colors() -> dict[str, str]:
    """Each palette name and the color the timeline shows it in."""
    return {c.name: SHADES.get(c.name, "#{:02x}{:02x}{:02x}".format(*c.rgb)) for c in PALETTE}


def script() -> str:
    rules = "".join(f"--state-sensor-enum-{name}-color:{value};" for name, value in history_colors().items())
    return (
        "// The CheerLights colors for the History timeline and the Activity dots (Home Assistant 2026.12 or later).\n"
        "if (!document.getElementById('cheerlights-history-colors')) {\n"
        "  const style = document.createElement('style');\n"
        "  style.id = 'cheerlights-history-colors';\n"
        f"  style.textContent = ':root{{{rules}}}';\n"
        "  document.head.append(style);\n"
        "}\n"
    )


SCRIPT = script()
VERSION = hashlib.sha256(SCRIPT.encode()).hexdigest()[:10]


class HistoryColorsView(HomeAssistantView):
    """Serves the script without a login, since the browser loads it as a module before anyone signs in."""

    url = URL
    name = "cheerlights:history-colors"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        return web.Response(text=SCRIPT, content_type="text/javascript", headers={"Cache-Control": "no-cache"})


@callback
def async_register(hass: HomeAssistant) -> None:
    """Serves the script and adds it to the frontend, where Home Assistant runs its web server and frontend."""
    if getattr(hass, "http", None) is None:
        return
    hass.http.register_view(HistoryColorsView())
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url

        add_extra_js_url(hass, f"{URL}?v={VERSION}")
