from app.services.sentiment_engine import (
    INDEX_SYMBOLS, VIX_SYMBOL, NIFTY50, build_dashboard_payload
)


def _quote(symbol, chp=0.0, volume=1000, lp=100.0):
    return {"n": symbol, "v": {"lp": lp, "ch": chp, "chp": chp,
                                "high_price": lp + 1, "low_price": lp - 1,
                                "volume": volume}}


def test_sentiment_score_requires_all_four_market_inputs():
    symbols = [f"NSE:{ticker}-EQ" for ticker in NIFTY50]
    rows = [_quote(symbol, 1.0, 1000) for symbol in symbols]
    rows += [_quote(symbol, 0.5, 0, 25000) for symbol in list(INDEX_SYMBOLS.values())[:3]]
    payload = build_dashboard_payload([{"d": rows}])
    assert payload["score"] is None
    assert payload["score_ready"] is False
    assert payload["components"][4]["score"] is None


def test_sentiment_score_is_provisional_when_four_inputs_are_available():
    symbols = [f"NSE:{ticker}-EQ" for ticker in NIFTY50]
    rows = [_quote(symbol, 1.0 if i < 35 else -0.5, 1000) for i, symbol in enumerate(symbols)]
    rows += [_quote(symbol, 0.4, 0, 25000) for symbol in INDEX_SYMBOLS.values()]
    rows += [_quote(VIX_SYMBOL, 0.0, 0, 14.0)]
    future = _quote("NSE:NIFTY27JANFUT", 0.4, 0, 25000)
    future["v"]["oichp"] = 5.0
    rows.append(future)
    payload = build_dashboard_payload([{"d": rows[:50]}, {"d": rows[50:]}], "NSE:NIFTY27JANFUT")
    assert payload["score_ready"] is True
    assert isinstance(payload["score"], int)
    assert 0 <= payload["score"] <= 100
    assert payload["score_type"] == "PROVISIONAL_5_FACTOR_EQUAL_WEIGHT"
    assert payload["components"][4]["score"] is None
    assert payload["coverage"]["nifty50_constituents"] == 50


def test_constituent_universe_has_fifty_unique_tickers():
    assert len(NIFTY50) == 50
    assert len(set(NIFTY50)) == 50
