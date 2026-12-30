from __future__ import annotations

import hashlib
import secrets
from urllib.parse import urlencode


FYERS_AUTH_URL = "https://api-t1.fyers.in/api/v3/generate-authcode"


def create_oauth_state() -> str:
    """Generate a high-entropy state nonce; caller must store it server-side."""
    return secrets.token_urlsafe(32)


def build_login_url(app_id: str, redirect_uri: str, state: str) -> str:
    if not app_id or not redirect_uri or not state:
        raise ValueError("app_id, redirect_uri and state are required")
    params = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
    }
    return f"{FYERS_AUTH_URL}?{urlencode(params)}"


def calculate_app_id_hash(app_id: str, app_secret: str) -> str:
    if not app_id or not app_secret:
        raise ValueError("FYERS app ID and app secret are required")
    return hashlib.sha256(f"{app_id}:{app_secret}".encode("utf-8")).hexdigest()
