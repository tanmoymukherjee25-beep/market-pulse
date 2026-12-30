from datetime import date

import httpx
import pytest

from app.services.fyers_client import FyersAPIError, FyersDataClient


@pytest.mark.asyncio
async def test_quotes_builds_authorized_request_and_returns_payload():
    seen = {}

    async def handler(request):
        seen["path"] = request.url.path
        seen["symbols"] = request.url.params["symbols"]
        seen["authorization"] = request.headers["Authorization"]
        return httpx.Response(200, json={"s": "ok", "d": []}, request=request)

    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(handler),
    ) as http:
        client = FyersDataClient("APP-100", "TOKEN", client=http)
        payload = await client.quotes(["NSE:NIFTY50-INDEX"])

    assert payload["s"] == "ok"
    assert seen == {
        "path": "/data/quotes",
        "symbols": "NSE:NIFTY50-INDEX",
        "authorization": "APP-100:TOKEN",
    }


@pytest.mark.asyncio
async def test_quotes_rejects_over_standard_limit():
    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
    ) as http:
        client = FyersDataClient("APP-100", "TOKEN", client=http)
        with pytest.raises(ValueError):
            await client.quotes([f"NSE:TEST{i}-EQ" for i in range(51)])


@pytest.mark.asyncio
async def test_history_uses_documented_endpoint_and_parameters():
    seen = {}

    async def handler(request):
        seen["path"] = request.url.path
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json={"s": "ok", "candles": []}, request=request)

    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(handler),
    ) as http:
        client = FyersDataClient("APP-100", "TOKEN", client=http)
        payload = await client.history(
            "NSE:NIFTY50-INDEX", "D", date(2025, 1, 1), date(2025, 1, 31)
        )

    assert payload["s"] == "ok"
    assert seen["path"] == "/data/history"
    assert seen["params"] == {
        "symbol": "NSE:NIFTY50-INDEX",
        "resolution": "D",
        "date_format": "1",
        "range_from": "2025-01-01",
        "range_to": "2025-01-31",
    }


@pytest.mark.asyncio
async def test_history_rejects_too_large_daily_range():
    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
    ) as http:
        client = FyersDataClient("APP-100", "TOKEN", client=http)
        with pytest.raises(ValueError):
            await client.history("NSE:NIFTY50-INDEX", "D", date(2024, 1, 1), date(2025, 1, 2))


@pytest.mark.asyncio
async def test_permission_error_is_explained():
    async def handler(request):
        return httpx.Response(403, json={"s": "error", "message": "permission"}, request=request)

    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(handler),
    ) as http:
        client = FyersDataClient("APP-100", "TOKEN", client=http)
        with pytest.raises(FyersAPIError, match="permission"):
            await client.quotes(["NSE:NIFTY50-INDEX"])
