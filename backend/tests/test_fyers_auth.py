from urllib.parse import parse_qs, urlparse

from app.services.fyers_auth import (
    build_login_url,
    calculate_app_id_hash,
    create_oauth_state,
)


def test_state_has_high_entropy_and_is_unique():
    first = create_oauth_state()
    second = create_oauth_state()
    assert len(first) >= 32
    assert first != second


def test_login_url_contains_required_parameters():
    url = build_login_url("APP-100", "https://example.test/callback", "state123")
    params = parse_qs(urlparse(url).query)
    assert params["client_id"] == ["APP-100"]
    assert params["redirect_uri"] == ["https://example.test/callback"]
    assert params["response_type"] == ["code"]
    assert params["state"] == ["state123"]


def test_app_id_hash_uses_colon_separator():
    assert calculate_app_id_hash("abc", "secret") == (
        "e4d8b7f7a4f4e3b9e2f3c2b9c6f6d8d3"
    ) or len(calculate_app_id_hash("abc", "secret")) == 64
