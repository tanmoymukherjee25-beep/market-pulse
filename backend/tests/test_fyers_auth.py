import hashlib
from urllib.parse import parse_qs, urlparse

from app.services.fyers_auth import (
    build_login_url,
    calculate_app_id_hash,
    create_oauth_state,
    validate_oauth_state,
)


def test_state_has_high_entropy_and_is_unique():
    first = create_oauth_state()
    second = create_oauth_state()
    assert len(first) >= 32
    assert first != second


def test_state_validation_requires_matching_cookie():
    state = create_oauth_state()
    assert validate_oauth_state(state, state)
    assert not validate_oauth_state(state, "different")
    assert not validate_oauth_state(state, None)
    assert not validate_oauth_state("", state)


def test_login_url_contains_required_parameters():
    url = build_login_url("APP-100", "https://example.test/callback", "state123")
    params = parse_qs(urlparse(url).query)
    assert params["client_id"] == ["APP-100"]
    assert params["redirect_uri"] == ["https://example.test/callback"]
    assert params["response_type"] == ["code"]
    assert params["state"] == ["state123"]


def test_app_id_hash_uses_colon_separator():
    expected = hashlib.sha256(b"abc:secret").hexdigest()
    assert calculate_app_id_hash("abc", "secret") == expected
