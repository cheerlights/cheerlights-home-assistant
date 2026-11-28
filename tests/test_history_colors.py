"""The script that colors the CheerLights states in History and Activity, and how Home Assistant gets it."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.cheerlights import history_colors
from custom_components.cheerlights.colors import NAMES
from custom_components.cheerlights.const import DOMAIN


def test_every_color_gets_its_own_color() -> None:
    colors = history_colors.history_colors()
    assert list(colors) == list(NAMES)
    assert colors["green"] == "#008000"
    assert colors["purple"] == "#800080"
    assert colors["orange"] == "#ffa500"
    # White and old lace are a shade darker, or they vanish against a light card.
    assert colors["white"] == "#e0e0e0"
    assert colors["oldlace"] == "#f0dcb4"
    for name, value in colors.items():
        assert f"--state-sensor-enum-{name}-color:{value};" in history_colors.SCRIPT


async def test_the_frontend_loads_the_script(hass: HomeAssistant, hass_client_no_auth, feed) -> None:
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")  # stands in for the frontend, which the test harness does not ship
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "color"})
        await hass.async_block_till_done()
    add.assert_called_once_with(hass, f"{history_colors.URL}?v={history_colors.VERSION}")

    client = await hass_client_no_auth()
    response = await client.get(history_colors.URL)  # no login: the browser loads it before anyone signs in
    assert response.status == 200
    assert response.content_type == "text/javascript"
    assert await response.text() == history_colors.SCRIPT


async def test_no_web_server_no_script(hass: HomeAssistant, feed) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "color"})
    await hass.async_block_till_done()
    assert result["result"].state is config_entries.ConfigEntryState.LOADED
