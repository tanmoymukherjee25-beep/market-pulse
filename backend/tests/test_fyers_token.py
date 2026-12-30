import httpx
import pytest

from app.services.fyers_token import exchange_auth_code


@pytest.mark.asyncio
async def test_exchange_auth_code_posts_hash_and_code():
    captured = {}

    async def handler(request):
        captured["path"] = request.url.path
        captured["body"] = request.read().decode()
        return httpx.Response(
            200,
            json={"s": "ok", "access_token": "test-token"},
            request=request,
        )

    async with httpx.AsyncClient(
        base_url="https://api-t1.fyers.in",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await exchange_auth_code("app-id", "app-secret", "one-time-code", client)

    assert captured["path"] == "/api/v3/validate-authcode"
    assert '"grant_type":"authorization_code"' in captured["body"]
    assert '"code":"one-time-code"' in captured["body"]
    assert result["access_token"] == "test-token"


@pytest.mark.asyncio
async def test_exchange_rejects_missing_code():
    with pytest.raises(ValueError):
        await exchange_auth_code("app-id", "app-secret", "")
