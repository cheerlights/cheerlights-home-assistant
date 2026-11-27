"""A client for a CheerLights Wi-Fi light's local HTTP API, version 1.

The API is documented in the firmware repository, docs/wifi.md. No Home Assistant imports.
"""

from __future__ import annotations

from typing import Any

import aiohttp

API_VERSION = 1
TIMEOUT = aiohttp.ClientTimeout(total=8)


class LightUnreachable(Exception):
    """The light did not answer."""


class LightRefused(Exception):
    """The light answered 400 and changed nothing; the message says why, in the light's words."""


class WifiLightClient:
    """One light at host:port."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int = 80) -> None:
        self._session = session
        self.host = host
        self.port = port

    @property
    def base(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
        try:
            async with self._session.request(method, self.base + path, json=body, timeout=TIMEOUT) as r:
                try:
                    data = await r.json(content_type=None)
                except ValueError:
                    data = None
                return r.status, data
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LightUnreachable(f"{self.host} did not answer: {err}") from err

    async def info(self) -> dict[str, Any]:
        """Name, firmware, chip, board, and output."""
        status, data = await self._request("GET", "/api/v1/info")
        if status != 200 or not isinstance(data, dict) or "name" not in data:
            raise LightUnreachable(f"{self.host} is not a CheerLights light (info answered {status})")
        return data

    async def state(self) -> dict[str, Any]:
        """What the light shows and what its owner chose."""
        status, data = await self._request("GET", "/api/v1/state")
        if status != 200 or not isinstance(data, dict):
            raise LightUnreachable(f"{self.host} answered {status} for its state")
        return data

    async def update(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Applies changes, all or nothing, and returns the full state the light answers with."""
        status, data = await self._request("POST", "/api/v1/state", changes)
        if status == 200 and isinstance(data, dict):
            return data
        if status == 400:
            reason = data.get("error") if isinstance(data, dict) else None
            raise LightRefused(reason or "The light did not take that change.")
        raise LightUnreachable(f"{self.host} answered {status} to a change")

    async def identify(self) -> int | None:
        """Blinks the light; returns how long in milliseconds, or None on firmware without blink."""
        status, data = await self._request("POST", "/api/v1/identify", {})
        if status == 404:
            return None
        if status != 200:
            raise LightUnreachable(f"{self.host} answered {status} to blink")
        return int(data.get("identifying", 3000)) if isinstance(data, dict) else 3000
