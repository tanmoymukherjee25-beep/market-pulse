import hashlib
import json

import httpx
import pytest

from app.services.symbol_master import fetch_symbol_master, find_symbols


@pytest.mark.asyncio
async def test_fetch_symbol_master_parses_and_hashes_response():
    payload = {
        "NSE:NIFTY50-INDEX": {
            "symTicker": "NSE:NIFTY50-INDEX",
            "exSymName": "NIFTY 50",
            "tradeStatus": 1,
        }
    }
    raw = json.dumps(payload).encode()

    async def handler(request):
        return httpx.Response(200, content=raw, request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await fetch_symbol_master("NSE_CM", client)

    assert result.sha256 == hashlib.sha256(raw).hexdigest()
    assert "NSE:NIFTY50-INDEX" in result.instruments
    assert find_symbols(result, "nifty 50")[0]["symbol"] == "NSE:NIFTY50-INDEX"


@pytest.mark.asyncio
async def test_rejects_unknown_segment():
    with pytest.raises(ValueError):
        await fetch_symbol_master("UNKNOWN")
