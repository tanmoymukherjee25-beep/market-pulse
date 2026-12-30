from __future__ import annotations

from typing import Any

import httpx

from .fyers_auth import calculate_app_id_hash

FYERS_AUTH_BASE_URL = "https://api-t1.fyers.in"


async def exchange_auth_code(
    app_id: str,
    app_secret: str,
    auth_code: str,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Exchange a one-time FYERS auth code for an access token.

    Call only from a trusted backend. Never log the request body or response,
    because they contain credentials/tokens.
    """
    if not auth_code:
        raise ValueError("FYERS authorization code is required")

    owns_client = client is None
    http = client or httpx.AsyncClient(
        base_url=FYERS_AUTH_BASE_URL,
        timeout=20.0,
    )
    try:
        response = await http.post(
            "/api/v3/validate-authcode",
            json={
                "grant_type": "authorization_code",
                "appIdHash": calculate_app_id_hash(app_id, app_secret),
                "code": auth_code,
            },
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("s") != "ok":
            message = payload.get("message", "FYERS token exchange failed") if isinstance(payload, dict) else "Unexpected FYERS response"
            raise RuntimeError(str(message))
        if not payload.get("access_token"):
            raise RuntimeError("FYERS response did not contain an access token")
        return payload
    finally:
        if owns_client:
            await http.aclose()
