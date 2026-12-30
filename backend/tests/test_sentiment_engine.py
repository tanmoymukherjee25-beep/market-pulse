from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.sentiment_engine import (
    INDEX_SYMBOLS, VIX_SYMBOL, NIFTY50, build_dashboard_payload
)


def _quote(symbol, chp=0.0, volume=1000, lp=100.0, **extra):
    values = {
        "lp": lp, "ch": chp, "chp": chp,
        "high_price": lp + 1, "low_price": lp - 1,
        "volume": volume,
        "tt": int(datetime.now(ZoneInfo("Asia/Kolkata")).timestamp()),
    }
    values.update(extra)
    return {"n": symbol, "v": values}


def _complete_snapshot():
    symbols = [f"NSE:{ticker}-EQ" for ticker in NIFTY50]
    # 35 advancing and 15 declining constituents.
    rows = [
        _quote(symbol, 1.0 if i < 35 else -0.5, 1000)
        for i, symbol in enumerate(symbols)
    ]
    rows += [_quote(symbol, 0.4, 0, 25000) for symbol in INDEX_SYMBOLS.values()]
    rows += [_quote(VIX_SYMBOL, 0.0, 0, 14.0)]
    return rows


def test_sentiment_score_requires_all_four_core_inputs():
    rows = _complete_snapshot()
    # Remove usable volume from every constituent: volume confirmation is absent.
    for row in rows:
        if row["n"].endswith("-EQ"):
            row["v"]["volume"] = 0
    payload = build_dashboard_payload([{"d": rows}])
    assert payload["score"] is None
    assert payload["score_ready"] is False


def test_complete_rest_snapshot_produces_provisional_sentiment_score():
    payload = build_dashboard_payload([{"d": _complete_snapshot()}])
    # FYERS tt remains untrusted, but complete snapshot inputs can produce
    # a provisional gauge value with the timestamp limitation disclosed.
    assert payload["score_ready"] is True
    assert isinstance(payload["score"], (int, float))
    assert 0 <= payload["score"] <= 100
    assert payload["score_confidence"] == "PROVISIONAL"
    assert payload["score_data_quality"] == "REST_SNAPSHOT_SOURCE_TIMESTAMP_UNVERIFIED"
    assert payload["quote_timestamp_quality"]["complete"] is False
    assert "day marker" in payload["quote_timestamp_quality"]["reason"]
    assert payload["coverage"]["nifty50_constituents"] == 50


def test_derivatives_is_supplementary_and_does_not_change_core_score():
    rows = _complete_snapshot()
    base = build_dashboard_payload([{"d": rows}])
    future = _quote(
        "NSE:NIFTY27JANFUT", 0.4, 0, 25000, oichp=5.0
    )
    with_future = build_dashboard_payload(
        [{"d": rows + [future]}], "NSE:NIFTY27JANFUT"
    )
    assert with_future["score"] is not None
    assert base["score"] is not None
    assert with_future["score"] == base["score"]
    assert with_future["components"][4]["score"] is not None


def test_constituent_universe_has_fifty_unique_tickers():
    assert len(NIFTY50) == 50
    assert len(set(NIFTY50)) == 50


def test_missing_index_quote_withholds_sentiment_score():
    rows = _complete_snapshot()
    rows = [row for row in rows if row["n"] != list(INDEX_SYMBOLS.values())[0]]
    payload = build_dashboard_payload([{"d": rows}])
    # A partial index set must not produce a potentially biased market score.
    assert payload["score_ready"] is False
    assert payload["score"] is None
    assert payload["components"][1]["coverage"] == "4/5"


def test_missing_constituent_quote_withholds_sentiment_score():
    rows = _complete_snapshot()
    rows = [row for row in rows if row["n"] != f"NSE:{NIFTY50[0]}-EQ"]
    payload = build_dashboard_payload([{"d": rows}])
    assert payload["score_ready"] is False
    assert payload["score"] is None
    assert payload["coverage"]["nifty50_constituents"] == 49
def test_missing_provider_timestamp_does_not_hide_provisional_snapshot_score():
    rows = _complete_snapshot()
    rows[0]["v"].pop("tt")
    payload = build_dashboard_payload([{"d": rows}])
    assert payload["score_ready"] is True
    assert payload["score"] is not None
    assert payload["quote_timestamp_quality"]["complete"] is False
