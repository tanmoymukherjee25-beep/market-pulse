from __future__ import annotations

from datetime import date
from typing import Any

import httpx


API_BASE_URL = "https://api-t1.fyers.in"


class FyersAPIError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class FyersDataClient:
    """Read-only FYERS market-data adapter. No order endpoints are implemented."""

    def __init__(
        self,
        app_id: str,
        access_token: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not app_id or not access_token:
            raise ValueError("FYERS app ID and access token are required")
        self._authorization = f"{app_id}:{access_token}"
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=API_BASE_URL,
            timeout=20.0,
            headers={"Authorization": self._authorization},
        )
        if client is not None:
            self._client.headers.update({"Authorization": self._authorization})

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        response = await self._client.get(path, params=params)
        if response.status_code == 401:
            raise FyersAPIError("FYERS authentication failed or token expired", 401)
        if response.status_code == 403:
            raise FyersAPIError("FYERS account/app lacks the required market-data permission", 403)
        if response.status_code == 429:
            raise FyersAPIError("FYERS rate limit reached; retry after backoff", 429)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise FyersAPIError("Unexpected FYERS response format", response.status_code)
        if payload.get("s") == "error":
            raise FyersAPIError(
                str(payload.get("message") or "FYERS returned an API error"),
                response.status_code,
            )
        return payload

    async def quotes(self, symbols: list[str]) -> dict[str, Any]:
        clean = list(dict.fromkeys(s.strip() for s in symbols if s.strip()))
        if not clean:
            raise ValueError("At least one symbol is required")
        if len(clean) > 50:
            raise ValueError("FYERS Standard supports at most 50 quote symbols per request")
        return await self._get("/data/quotes", {"symbols": ",".join(clean)})

    async def history(
        self,
        symbol: str,
        resolution: str,
        range_from: date,
        range_to: date,
    ) -> dict[str, Any]:
        if not symbol.strip():
            raise ValueError("A symbol is required")
        if range_from > range_to:
            raise ValueError("range_from must be on or before range_to")
        if resolution not in {"D", "1D", "1W", "1M", "1", "2", "3", "5", "10", "15", "20", "30", "60", "120", "240"}:
            raise ValueError("Unsupported FYERS Standard history resolution")
        if resolution in {"D", "1D", "1W", "1M"} and (range_to - range_from).days > 366:
            raise ValueError("Daily/weekly/monthly requests are limited to 366 days")
        if resolution not in {"D", "1D", "1W", "1M"} and (range_to - range_from).days > 100:
            raise ValueError("Intraday requests are limited to 100 days")
        return await self._get(
            "/data/history",
            {
                "symbol": symbol,
                "resolution": resolution,
                "date_format": "1",
                "range_from": range_from.isoformat(),
                "range_to": range_to.isoformat(),
            },
        )
