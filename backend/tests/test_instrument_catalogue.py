from datetime import datetime, timedelta, timezone

from app.services.instrument_catalogue import (
    TARGET_INSTRUMENTS,
    build_coverage_report,
    discover_instrument,
)
from app.services.symbol_master import SymbolMasterSnapshot


def snapshot(segment: str, instruments: dict) -> SymbolMasterSnapshot:
    return SymbolMasterSnapshot(
        segment=segment,
        retrieved_at="2026-12-31T00:00:00+05:30",
        sha256="test-hash",
        instruments=instruments,
    )


def test_index_discovery_requires_exact_ticker():
    spec = next(item for item in TARGET_INSTRUMENTS if item.key == "NIFTY_50")
    master = snapshot("NSE_CM", {
        "NSE:NIFTY50-INDEX": {"symTicker": "NSE:NIFTY50-INDEX", "exSymName": "NIFTY 50"},
        "NSE:NIFTY50-EQ": {"symTicker": "NSE:NIFTY50-EQ", "exSymName": "NIFTY50 company"},
    })
    found = discover_instrument(spec, master)
    assert [item["symbol"] for item in found] == ["NSE:NIFTY50-INDEX"]


def test_commodity_discovery_only_returns_active_standard_futures_with_expiry():
    spec = next(item for item in TARGET_INSTRUMENTS if item.key == "GOLD")
    future = int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp())
    expired = int((datetime.now(timezone.utc) - timedelta(days=30)).timestamp())
    master = snapshot("MCX_COM", {
        "MCX:GOLD27JANFUT": {
            "symTicker": "MCX:GOLD27JANFUT", "expiryDate": str(future),
            "tradeStatus": 1, "minLotSize": 1, "tickSize": 1,
        },
        "MCX:GOLDM27JANFUT": {"symTicker": "MCX:GOLDM27JANFUT", "expiryDate": str(future), "tradeStatus": 1},
        "MCX:GOLD27NOVFUT": {"symTicker": "MCX:GOLD27NOVFUT", "expiryDate": str(expired), "tradeStatus": 1},
        "MCX:GOLD27FEBFUT": {"symTicker": "MCX:GOLD27FEBFUT", "expiryDate": str(future), "tradeStatus": 0},
    })
    found = discover_instrument(spec, master)
    assert [item["symbol"] for item in found] == ["MCX:GOLD27JANFUT"]
    assert found[0]["expiry_date"] is not None
    assert found[0]["lot_size"] == 1


def test_coverage_report_includes_eight_fyers_instruments_and_separate_bitcoin():
    report = build_coverage_report({})
    assert len(report) == 9
    assert all(item["status"] == "MASTER_NOT_LOADED" for item in report[:8])
    assert report[-1]["key"] == "BITCOIN"
    assert report[-1]["status"] == "NOT_CONFIGURED"


def test_smallcap_discovery_accepts_smlcap_abbreviation_without_index_suffix():
    master = snapshot("NSE_CM", {
        "NSE:NIFTYSMLCAP250": {
            "symTicker": "NSE:NIFTYSMLCAP250",
            "exSymName": "NIFTY SMLCAP 250",
            "tradeStatus": 1,
            "fyToken": "12345",
        },
        "NSE:NIFTYSMALLCAP100-INDEX": {
            "symTicker": "NSE:NIFTYSMALLCAP100-INDEX",
            "exSymName": "NIFTY SMALLCAP 100",
            "tradeStatus": 1,
            "fyToken": "67890",
        },
    })
    report = build_coverage_report({"NSE_CM": master})
    smallcap = next(item for item in report if item["key"] == "NIFTY_SMALLCAP_250")
    symbols = {item["symbol"] for item in smallcap["discovery_candidates"]}
    assert "NSE:NIFTYSMLCAP250" in symbols
    assert "NSE:NIFTYSMALLCAP100-INDEX" in symbols


def test_smallcap_250_uses_verified_fyers_symbol():
    spec = next(item for item in TARGET_INSTRUMENTS if item.key == "NIFTY_SMALLCAP_250")
    master = snapshot("NSE_CM", {
        "NSE:NIFTYSMLCAP250-INDEX": {
            "symTicker": "NSE:NIFTYSMLCAP250-INDEX",
            "exSymName": "NIFTYSMLCAP250",
            "tradeStatus": 1,
            "fyToken": "verified-test-token",
        },
        "NSE:NIFTYSMALLCAP250-INDEX": {
            "symTicker": "NSE:NIFTYSMALLCAP250-INDEX",
            "exSymName": "unverified alternate",
            "tradeStatus": 1,
            "fyToken": "wrong-test-token",
        },
    })
    found = discover_instrument(spec, master)
    assert [item["symbol"] for item in found] == ["NSE:NIFTYSMLCAP250-INDEX"]
