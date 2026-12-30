from __future__ import annotations

from datetime import datetime, time, timezone
import re
from zoneinfo import ZoneInfo
from typing import Any

IST = ZoneInfo("Asia/Kolkata")

# Constituent universe snapshot: NIFTY 50 members published for Dec 2026.
# Review/update this list whenever NSE Indices announces a constituent change.
NIFTY50 = [
    "ADANIENT","ADANIPORTS","APOLLOHOSP","ASIANPAINT","AXISBANK",
    "BAJAJ-AUTO","BAJAJFINSV","BAJFINANCE","BEL","BHARTIARTL",
    "BSE","CIPLA","COALINDIA","DRREDDY","EICHERMOT","ETERNAL",
    "GRASIM","HCLTECH","HDFCBANK","HDFCLIFE","HINDALCO","HINDUNILVR",
    "ICICIBANK","INDIGO","INFY","ITC","JIOFIN","JSWSTEEL","KOTAKBANK",
    "LT","M&M","MARUTI","MAXHEALTH","NESTLEIND","NTPC","ONGC",
    "POWERGRID","RELIANCE","SBILIFE","SBIN","SHRIRAMFIN","SUNPHARMA",
    "TATACONSUM","TATASTEEL","TCS","TECHM","TITAN","TMPV","TRENT",
    "ULTRACEMCO",
]

INDEX_SYMBOLS = {
    "NIFTY 50": "NSE:NIFTY50-INDEX",
    "NIFTY 500": "NSE:NIFTY500-INDEX",
    "BANK NIFTY": "NSE:NIFTYBANK-INDEX",
    "NIFTY MIDCAP 150": "NSE:NIFTYMIDCAP150-INDEX",
    "NIFTY SMALLCAP 250": "NSE:NIFTYSMLCAP250-INDEX",
}
VIX_SYMBOL = "NSE:INDIAVIX-INDEX"
MCX_SYMBOLS = {
    "Gold": "MCX:GOLD27FEBFUT",
    "Silver": "MCX:SILVER27MARFUT",
    "Crude Oil": "MCX:CRUDEOIL27JANFUT",
}


def _num(value: Any) -> float | None:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _item_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for item in payload.get("d", []) or []:
        if isinstance(item, dict) and item.get("n") and isinstance(item.get("v"), dict):
            result[str(item["n"])] = item["v"]
    return result


def _clamp(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 1)


def _quote_epoch(value: Any) -> int | None:
    number = _num(value)
    if number is None or number <= 0:
        return None
    try:
        return int(number)
    except (TypeError, ValueError, OverflowError):
        return None


def _market_state(now: datetime) -> str:
    # Calendar holidays are not inferred; this is only a weekday/session-window check.
    if now.weekday() >= 5:
        return "MARKET_CLOSED"
    current = now.timetz().replace(tzinfo=None)
    if time(9, 15) <= current <= time(15, 30):
        return "TRADING_WINDOW"
    return "MARKET_CLOSED"



def select_nearest_nifty_future(instruments: dict[str, dict[str, Any]]) -> str | None:
    """Select nearest active standard NIFTY index future from official NSE_FO master."""
    today = datetime.now(timezone.utc).date()
    pattern = re.compile(r"^NSE:NIFTY[0-9]{2}[A-Z]{3}FUT$", re.IGNORECASE)
    candidates = []
    for symbol, details in instruments.items():
        if not pattern.fullmatch(symbol) or not isinstance(details, dict):
            continue
        if str(details.get("tradeStatus", "1")) != "1":
            continue
        try:
            expiry = datetime.fromtimestamp(int(float(details.get("expiryDate"))), tz=timezone.utc).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if expiry >= today:
            candidates.append((expiry, symbol))
    return min(candidates)[1] if candidates else None


def build_dashboard_payload(quote_payloads: list[dict[str, Any]], nifty_future_symbol: str | None = None) -> dict[str, Any]:
    quotes: dict[str, dict[str, Any]] = {}
    for payload in quote_payloads:
        quotes.update(_item_map(payload))

    now = datetime.now(IST)
    indices = []
    for name, symbol in INDEX_SYMBOLS.items():
        v = quotes.get(symbol, {})
        indices.append({
            "name": name, "symbol": symbol, "price": _num(v.get("lp")),
            "change": _num(v.get("ch")), "change_pct": _num(v.get("chp")),
            "high": _num(v.get("high_price")), "low": _num(v.get("low_price")),
            "volume": _num(v.get("volume")), "status": "SNAPSHOT_RECEIVED" if _num(v.get("lp")) is not None else "MISSING",
        })

    commodities = []
    for name, symbol in MCX_SYMBOLS.items():
        v = quotes.get(symbol, {})
        commodities.append({
            "name": name, "symbol": symbol, "price": _num(v.get("lp")),
            "change": _num(v.get("ch")), "change_pct": _num(v.get("chp")),
            "high": _num(v.get("high_price")), "low": _num(v.get("low_price")),
            "status": "SNAPSHOT_RECEIVED" if _num(v.get("lp")) is not None else "MISSING",
        })

    stock_rows = []
    required_quote_epochs: list[int] = []
    missing_quote_timestamps: list[str] = []
    for ticker in NIFTY50:
        symbol = f"NSE:{ticker}-EQ"
        v = quotes.get(symbol, {})
        change_pct = _num(v.get("chp"))
        volume = _num(v.get("volume"))
        source_epoch = _quote_epoch(v.get("tt"))
        if change_pct is not None:
            stock_rows.append({"symbol": symbol, "change_pct": change_pct, "volume": max(0.0, volume or 0.0)})
        if source_epoch is not None:
            required_quote_epochs.append(source_epoch)
        else:
            missing_quote_timestamps.append(symbol)

    for symbol in list(INDEX_SYMBOLS.values()) + [VIX_SYMBOL]:
        source_epoch = _quote_epoch(quotes.get(symbol, {}).get("tt"))
        if source_epoch is not None:
            required_quote_epochs.append(source_epoch)
        else:
            missing_quote_timestamps.append(symbol)

    source_dates = {datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone(IST).date() for epoch in required_quote_epochs}
    timestamps_complete = len(required_quote_epochs) == len(NIFTY50) + len(INDEX_SYMBOLS) + 1
    timestamps_same_session = timestamps_complete and len(source_dates) == 1
    latest_source_epoch = max(required_quote_epochs) if required_quote_epochs else None
    earliest_source_epoch = min(required_quote_epochs) if required_quote_epochs else None
    source_spread_seconds = latest_source_epoch - earliest_source_epoch if latest_source_epoch is not None and earliest_source_epoch is not None else None
    source_age_seconds = int(now.timestamp()) - latest_source_epoch if latest_source_epoch is not None else None
    oldest_source_age_seconds = int(now.timestamp()) - earliest_source_epoch if earliest_source_epoch is not None else None
    trading_window = _market_state(now) == "TRADING_WINDOW"
    max_allowed_age = 300 if trading_window else 36 * 3600
    timestamps_fresh = (
        timestamps_same_session
        and oldest_source_age_seconds is not None
        and oldest_source_age_seconds >= -60
        and oldest_source_age_seconds <= max_allowed_age
    )

    advancing = sum(1 for row in stock_rows if row["change_pct"] > 0)
    declining = sum(1 for row in stock_rows if row["change_pct"] < 0)
    unchanged = sum(1 for row in stock_rows if row["change_pct"] == 0)
    total_volume = sum(row["volume"] for row in stock_rows)
    advancing_volume = sum(row["volume"] for row in stock_rows if row["change_pct"] > 0)

    breadth_score = _clamp((advancing / len(stock_rows)) * 100) if stock_rows else None
    volume_score = _clamp((advancing_volume / total_volume) * 100) if total_volume > 0 else None

    valid_index_changes = [row["change_pct"] for row in indices if row["change_pct"] is not None]
    momentum_score = None
    if len(valid_index_changes) >= 3:
        avg_change = sum(valid_index_changes) / len(valid_index_changes)
        # Transparent bounded mapping: -3% => 0, 0% => 50, +3% => 100.
        momentum_score = _clamp(50 + (avg_change * (50 / 3)))

    vix_value = _num(quotes.get(VIX_SYMBOL, {}).get("lp"))
    volatility_score = _clamp(100 - ((vix_value - 10) * 5)) if vix_value is not None else None

    future = quotes.get(nifty_future_symbol or "", {})
    future_change = _num(future.get("chp"))
    oi_change_pct = _num(future.get("oichp"))
    oi_change = _num(future.get("oich"))
    derivatives_score = None
    derivatives_detail = "Nearest NIFTY futures quote or open-interest change unavailable"
    if future_change is not None and (oi_change_pct is not None or oi_change is not None):
        oi_direction = oi_change_pct if oi_change_pct is not None else oi_change
        intensity = min(40.0, abs(oi_direction) * 2.0)
        if future_change > 0 and oi_direction > 0:
            derivatives_score = _clamp(50 + intensity)
            interpretation = "Long build-up"
        elif future_change < 0 and oi_direction > 0:
            derivatives_score = _clamp(50 - intensity)
            interpretation = "Short build-up"
        elif future_change > 0 and oi_direction < 0:
            derivatives_score = _clamp(50 + min(25.0, abs(oi_direction) * 1.25))
            interpretation = "Short covering"
        elif future_change < 0 and oi_direction < 0:
            derivatives_score = _clamp(50 - min(25.0, abs(oi_direction) * 1.25))
            interpretation = "Long unwinding"
        else:
            derivatives_score = 50.0
            interpretation = "No material price/OI direction"
        derivatives_detail = f"{interpretation} · futures {future_change:+.2f}% · OI change {oi_direction:+.2f}"

    components = [
        {"key": "breadth", "name": "Market breadth", "score": breadth_score,
         "detail": f"{advancing} advancing · {declining} declining · {unchanged} unchanged of {len(stock_rows)} constituents",
         "coverage": f"{len(stock_rows)}/50"},
        {"key": "momentum", "name": "Momentum & trend", "score": momentum_score,
         "detail": f"Average change across {len(valid_index_changes)} available indices" if momentum_score is not None else "At least three index quotes required",
         "coverage": f"{len(valid_index_changes)}/5"},
        {"key": "volatility", "name": "Volatility", "score": volatility_score,
         "detail": f"India VIX {vix_value:.2f}" if vix_value is not None else "India VIX quote unavailable",
         "coverage": "1/1" if vix_value is not None else "0/1"},
        {"key": "volume", "name": "Volume confirmation", "score": volume_score,
         "detail": f"Advancing constituents account for {volume_score:.1f}% of observed constituent volume" if volume_score is not None else "Usable constituent volume unavailable",
         "coverage": f"{len(stock_rows)}/50"},
        {"key": "derivatives", "name": "Derivatives positioning", "score": derivatives_score,
         "detail": derivatives_detail,
         "coverage": "1/1" if derivatives_score is not None else "0/1"},
    ]

    available = [item["score"] for item in components if item["score"] is not None]
    enough_breadth = len(stock_rows) == 50
    enough_indices = len(valid_index_changes) == 5
    enough_vix = vix_value is not None
    enough_volume = volume_score is not None
    # Four independent core inputs drive the simple sentiment gauge.
    # Futures positioning is supplementary only; it must not suppress the
    # gauge when FYERS does not return open-interest fields.
    core_scores = [breadth_score, momentum_score, volatility_score, volume_score]
    ready = enough_breadth and enough_indices and enough_vix and enough_volume and timestamps_fresh
    score = round(sum(core_scores) / 4) if ready and all(x is not None for x in core_scores) else None

    if score is None:
        label = "INSUFFICIENT VERIFIED DATA"
    elif score <= 20:
        label = "EXTREME FEAR"
    elif score <= 40:
        label = "FEAR"
    elif score <= 59:
        label = "NEUTRAL"
    elif score <= 79:
        label = "GREED"
    else:
        label = "EXTREME GREED"

    return {
        "provider": "FYERS",
        "as_of": now.isoformat(),
        "market_state": _market_state(now),
        "data_state": "QUOTE_SNAPSHOT_NOT_TICK_STREAM",
        "quote_timestamp_quality": {"complete": timestamps_complete, "same_session_date": timestamps_same_session, "fresh_for_current_state": timestamps_fresh, "source_age_seconds": source_age_seconds, "oldest_source_age_seconds": oldest_source_age_seconds, "source_timestamp_spread_seconds": source_spread_seconds, "missing_timestamp_count": len(missing_quote_timestamps), "missing_timestamp_symbols": missing_quote_timestamps[:10]},
        "score": score,
        "label": label,
        "score_type": "PROVISIONAL_4_FACTOR_EQUAL_WEIGHT",
        "score_method": "Arithmetic mean of four equally weighted core inputs: NIFTY 50 breadth, multi-index momentum, India VIX risk appetite and advancing-volume share. NIFTY futures positioning is supplementary and does not block the gauge. Equal weights and mappings are prototype assumptions requiring historical validation.",
        "score_ready": ready,
        "coverage": {"nifty50_constituents": len(stock_rows), "nifty50_expected": 50},
        "breadth": {"advancing": advancing, "declining": declining, "unchanged": unchanged,
                    "advance_decline_ratio": round(advancing / declining, 2) if declining else (None if advancing == 0 else "INF"),
                    "advancing_volume_share_pct": volume_score},
        "components": components,
        "indices": indices,
        "commodities": commodities,
        "vix": {"symbol": VIX_SYMBOL, "value": vix_value},
        "limitations": [
            "NIFTY 50 breadth is a 50-constituent proxy, not full NSE market breadth; the gauge is withheld unless all 50 constituent quotes are usable.",
            "Multi-index momentum is withheld unless all five displayed index quotes are usable.",
            "The score is withheld unless all 50 constituent, five index and India VIX quote timestamps are present, on the same IST session date and fresh for the current market state.",
            "India VIX is used as the volatility/risk-appetite proxy; its score mapping needs historical calibration.",
            "Volume confirmation is advancing-constituent volume share, not volume versus a historical average.",
            "Derivatives positioning uses the nearest active NIFTY futures price/OI quadrant as a directional proxy; it is not full options-chain positioning and requires validation.",
            "FYERS quote snapshots are not tick-by-tick streaming. Do not label this data LIVE.",
            "The constituent universe is a dated snapshot and must be refreshed after official index reviews.",
        ],
    }
