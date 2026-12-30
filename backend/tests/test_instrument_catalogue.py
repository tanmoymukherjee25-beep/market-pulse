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


def test_commodity_discovery_returns_candidates_not_auto_selection():
    spec = next(item for item in TARGET_INSTRUMENTS if item.key == "GOLD")
    master = snapshot("MCX_COM", {
        "MCX:GOLDM-27JANFUT": {"symTicker": "MCX:GOLDM-27JANFUT", "expiryDate": "1790000000"},
        "MCX:SILVER-27JANFUT": {"symTicker": "MCX:SILVER-27JANFUT"},
    })
    found = discover_instrument(spec, master)
    assert len(found) == 1
    assert found[0]["symbol"].startswith("MCX:GOLD")


def test_coverage_report_marks_missing_master():
    report = build_coverage_report({})
    assert len(report) == 8
    assert all(item["status"] == "MASTER_NOT_LOADED" for item in report)
