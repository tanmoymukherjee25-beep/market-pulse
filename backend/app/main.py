from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import asyncio
from zoneinfo import ZoneInfo
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.config import settings
from app.services.fyers_auth import build_login_url, create_oauth_state, validate_oauth_state
from app.services.fyers_token import exchange_auth_code
from app.services.fyers_client import FyersAPIError, FyersDataClient
from app.services.symbol_master import fetch_symbol_master
from app.services.instrument_catalogue import build_coverage_report
from app.services.sentiment_engine import NIFTY50, INDEX_SYMBOLS, VIX_SYMBOL, MCX_SYMBOLS, build_dashboard_payload, select_nearest_nifty_future
from app.services.market_store import (
    persist_market_snapshot,
    get_storage_status,
    store_fyers_session,
    load_fyers_session,
)

app = FastAPI(
    title="market-pulse API",
    version="0.2.0",
    description="India-focused market data and sentiment intelligence API.",
)

STATE_COOKIE = "mp_fyers_oauth_state"
TOKEN_COOKIE = "mp_fyers_session"
IST = ZoneInfo("Asia/Kolkata")
_CATALOGUE_CACHE: dict | None = None
_CATALOGUE_CACHE_AT: datetime | None = None
_CATALOGUE_CACHE_TTL = timedelta(hours=6)
_NSE_FO_CACHE = None
_NSE_FO_CACHE_AT: datetime | None = None


def _token_fernet() -> Fernet:
    if not settings.fyers_app_secret:
        raise HTTPException(status_code=503, detail="FYERS server configuration is incomplete")
    key = hashlib.sha256(settings.fyers_app_secret.encode("utf-8")).digest()
    import base64
    return Fernet(base64.urlsafe_b64encode(key))


def _seconds_until_token_rollover() -> int:
    now = datetime.now(IST)
    rollover = datetime.combine(now.date(), time(6, 30), tzinfo=IST)
    if now >= rollover:
        rollover += timedelta(days=1)
    return max(60, int((rollover - now).total_seconds()))


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "market-pulse-api"}


@app.get("/api/fyers/login")
async def fyers_login() -> RedirectResponse:
    if not settings.fyers_app_id or not settings.fyers_redirect_uri:
        raise HTTPException(status_code=503, detail="FYERS app ID or redirect URL is not configured")
    state = create_oauth_state()
    response = RedirectResponse(
        build_login_url(settings.fyers_app_id, settings.fyers_redirect_uri, state),
        status_code=302,
    )
    response.set_cookie(
        STATE_COOKIE, state, max_age=600, httponly=True, secure=True,
        samesite="lax", path="/api/fyers",
    )
    return response


@app.get("/api/fyers/callback")
async def fyers_callback(
    request: Request,
    response: Response,
    auth_code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    s: str | None = Query(default=None),
) -> dict[str, str]:
    cookie_state = request.cookies.get(STATE_COOKIE)
    if not validate_oauth_state(state or "", cookie_state):
        raise HTTPException(status_code=400, detail="OAuth state is missing or does not match")
    if s == "error" or not auth_code:
        raise HTTPException(status_code=400, detail="FYERS authorization was not completed")
    if not settings.fyers_app_id or not settings.fyers_app_secret:
        raise HTTPException(status_code=503, detail="FYERS server credentials are not configured")

    try:
        payload = await exchange_auth_code(
            settings.fyers_app_id, settings.fyers_app_secret, auth_code
        )
        token = str(payload["access_token"])
        encrypted = _token_fernet().encrypt(token.encode("utf-8")).decode("ascii")
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=_seconds_until_token_rollover())
        if settings.database_url:
            try:
                await store_fyers_session(settings.database_url, encrypted, expires_at)
            except Exception as store_exc:
                raise HTTPException(
                    status_code=503,
                    detail="FYERS login succeeded but secure server-side session storage failed",
                ) from store_exc
    except (RuntimeError, ValueError, InvalidToken) as exc:
        raise HTTPException(status_code=502, detail="FYERS token exchange failed") from exc

    response.delete_cookie(STATE_COOKIE, path="/api/fyers", secure=True, httponly=True, samesite="lax")
    response.set_cookie(
        TOKEN_COOKIE, encrypted, max_age=_seconds_until_token_rollover(),
        httponly=True, secure=True, samesite="lax", path="/",
    )
    return {"status": "connected", "provider": "FYERS", "token_storage": "encrypted_http_only_cookie"}


@app.get("/api/fyers/status")
async def fyers_status(request: Request) -> dict[str, bool | str]:
    encrypted = request.cookies.get(TOKEN_COOKIE)
    if not encrypted:
        return {"connected": False, "provider": "FYERS"}
    try:
        _token_fernet().decrypt(encrypted.encode("ascii"))
    except (InvalidToken, ValueError):
        return {"connected": False, "provider": "FYERS"}
    return {"connected": True, "provider": "FYERS"}


@app.get("/api/market/catalogue")
async def market_catalogue() -> dict:
    """Discover the agreed MARKET PULSE instruments from official daily masters.

    Symbol masters are public metadata. Cache for six hours to avoid downloading
    large files on every page load. No guessed symbols or silent contract rolls.
    """
    global _CATALOGUE_CACHE, _CATALOGUE_CACHE_AT
    now = datetime.now(timezone.utc)
    if (
        _CATALOGUE_CACHE is not None
        and _CATALOGUE_CACHE_AT is not None
        and now - _CATALOGUE_CACHE_AT < _CATALOGUE_CACHE_TTL
    ):
        return _CATALOGUE_CACHE

    try:
        nse_snapshot, mcx_snapshot = await asyncio.gather(
            fetch_symbol_master("NSE_CM"),
            fetch_symbol_master("MCX_COM"),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve the official FYERS instrument masters",
        ) from exc

    report = build_coverage_report({
        "NSE_CM": nse_snapshot,
        "MCX_COM": mcx_snapshot,
    })
    result = {
        "as_of": now.isoformat(),
        "refresh_policy": "6-hour in-process cache; source masters are refreshed by FYERS daily",
        "sources": [
            {
                "provider": "FYERS",
                "segment": nse_snapshot.segment,
                "retrieved_at": nse_snapshot.retrieved_at,
                "sha256": nse_snapshot.sha256,
                "instrument_count": len(nse_snapshot.instruments),
            },
            {
                "provider": "FYERS",
                "segment": mcx_snapshot.segment,
                "retrieved_at": mcx_snapshot.retrieved_at,
                "sha256": mcx_snapshot.sha256,
                "instrument_count": len(mcx_snapshot.instruments),
            },
        ],
        "coverage": report,
        "notes": [
            "Exact index tickers are matched only when present in the current NSE capital-market master.",
            "Commodity candidates are standard-size active futures with explicit expiry; no contract is auto-selected.",
            "Bitcoin is separate from FYERS and remains unconfigured pending provider, quote-currency and display-rights review.",
            "A catalogue match is not proof of live quote permission; every selected symbol still requires a quote test.",
        ],
    }
    _CATALOGUE_CACHE = result
    _CATALOGUE_CACHE_AT = now
    return result





def _daily_performance(candles: list, today_ist) -> dict[str, float | None]:
    """Calculate completed-session returns using daily candle closes.

    1D compares the latest completed close with the prior completed close.
    7D/30D/90D compare the latest completed close with the latest available
    completed close on or before the calendar lookback date.
    """
    rows = []
    for candle in candles or []:
        if not isinstance(candle, (list, tuple)) or len(candle) < 5:
            continue
        try:
            stamp = datetime.fromtimestamp(int(candle[0]), tz=timezone.utc).astimezone(IST)
            close = float(candle[4])
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if stamp.date() < today_ist and close > 0:
            rows.append((stamp.date(), close))
    rows.sort(key=lambda row: row[0])
    # Deduplicate by session date, retaining the final candle if provider duplicates.
    by_date = {day: close for day, close in rows}
    sessions = sorted(by_date.items())
    if len(sessions) < 2:
        return {"1d": None, "7d": None, "30d": None, "90d": None}
    latest_date, latest_close = sessions[-1]
    result: dict[str, float | None] = {}
    for key, days in (("1d", 1), ("7d", 7), ("30d", 30), ("90d", 90)):
        if key == "1d":
            base_close = sessions[-2][1]
        else:
            cutoff = today_ist - timedelta(days=days)
            eligible = [close for day, close in sessions if day <= cutoff]
            base_close = eligible[-1] if eligible else None
        result[key] = round(((latest_close / base_close) - 1) * 100, 2) if base_close else None
    return result

@app.get("/api/market/dashboard")
async def market_dashboard(request: Request) -> dict:
    """Return one consolidated snapshot for the dashboard and provisional sentiment engine.

    Uses two batched quote calls (50-symbol maximum each) instead of firing a
    separate REST request for every card. This reduces rate-limit pressure.
    """
    encrypted = request.cookies.get(TOKEN_COOKIE)
    if not encrypted:
        raise HTTPException(status_code=401, detail="FYERS session is not connected")
    try:
        token = _token_fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise HTTPException(status_code=401, detail="FYERS session is invalid or expired") from exc

    global _NSE_FO_CACHE, _NSE_FO_CACHE_AT
    future_symbol = None
    now_utc = datetime.now(timezone.utc)
    if _NSE_FO_CACHE is None or _NSE_FO_CACHE_AT is None or now_utc - _NSE_FO_CACHE_AT >= _CATALOGUE_CACHE_TTL:
        try:
            _NSE_FO_CACHE = await fetch_symbol_master("NSE_FO")
            _NSE_FO_CACHE_AT = now_utc
        except Exception:
            # Preserve the rest of the dashboard if the derivatives master is temporarily unavailable.
            _NSE_FO_CACHE = None
            _NSE_FO_CACHE_AT = now_utc
    if _NSE_FO_CACHE is not None:
        future_symbol = select_nearest_nifty_future(_NSE_FO_CACHE.instruments)

    constituent_symbols = [f"NSE:{ticker}-EQ" for ticker in NIFTY50]
    other_symbols = list(INDEX_SYMBOLS.values()) + [VIX_SYMBOL] + list(MCX_SYMBOLS.values())
    if future_symbol:
        other_symbols.append(future_symbol)
    symbols = constituent_symbols + other_symbols
    client = FyersDataClient(settings.fyers_app_id, token)
    try:
        payloads = []
        for start in range(0, len(symbols), 50):
            payloads.append(await client.quotes(symbols[start:start + 50]))
        result = build_dashboard_payload(payloads, future_symbol)
        result["nifty_future_symbol"] = future_symbol

        # Fetch daily candles for the five displayed indices and calculate
        # completed-session returns. Requests are spaced to respect FYERS limits.
        today_ist = datetime.now(IST).date()
        history_from = today_ist - timedelta(days=120)
        history_rows = []
        for item in result["indices"]:
            history_payload = None
            history_error = None
            # FYERS may intermittently reject an index-history request or return
            # a transient rate-limit response. Retry with backoff before marking
            # that index unavailable; never substitute another index's values.
            for attempt in range(3):
                try:
                    history_payload = await client.history(
                        item["symbol"], "D", history_from, today_ist
                    )
                    candles = history_payload.get("candles", [])
                    if candles:
                        break
                    history_error = "FYERS returned no daily candles for this symbol"
                except FyersAPIError as history_exc:
                    history_error = str(history_exc)
                    if history_exc.status_code not in (None, 429, 502, 503) and "rate limit" not in str(history_exc).lower():
                        break
                if attempt < 2:
                    await asyncio.sleep(1.0 * (2 ** attempt))
            candles = (history_payload or {}).get("candles", [])
            performance = _daily_performance(candles, today_ist) if candles else {
                "1d": None, "7d": None, "30d": None, "90d": None
            }
            history_rows.append({
                "symbol": item["symbol"],
                "performance": performance,
                "status": "OK" if candles and any(v is not None for v in performance.values()) else "UNAVAILABLE",
                "reason": None if candles else history_error,
            })
            await asyncio.sleep(0.5)

        history_by_symbol = {row["symbol"]: row for row in history_rows}
        for item in result["indices"]:
            history_row = history_by_symbol.get(item["symbol"], {})
            item["performance"] = history_row.get(
                "performance", {"1d": None, "7d": None, "30d": None, "90d": None}
            )
            item["history_status"] = history_row.get("status", "UNAVAILABLE")

        # Store raw provider observations and derived components for audit/backtesting.
        result["historical_storage"] = await persist_market_snapshot(
            settings.database_url, payloads, result
        )
        return result
    except FyersAPIError as exc:
        status = 401 if exc.status_code == 401 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to retrieve consolidated FYERS market snapshot") from exc
    finally:
        await client.close()


@app.get("/api/market/collect")
async def scheduled_market_collection(request: Request) -> dict:
    """Authenticated scheduled collector. No browser cookie is required."""
    configured_secret = settings.cron_secret
    supplied = request.headers.get("authorization", "")
    expected = f"Bearer {configured_secret}" if configured_secret else ""
    if not configured_secret or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Collector authentication failed")

    session = await load_fyers_session(settings.database_url)
    if not session:
        raise HTTPException(status_code=503, detail="No unexpired server-side FYERS session")

    try:
        token = _token_fernet().decrypt(
            str(session["encrypted_access_token"]).encode("ascii")
        ).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise HTTPException(status_code=503, detail="Stored FYERS session cannot be decrypted") from exc

    symbols = (
        [f"NSE:{ticker}-EQ" for ticker in NIFTY50]
        + list(INDEX_SYMBOLS.values())
        + [VIX_SYMBOL]
        + list(MCX_SYMBOLS.values())
    )
    client = FyersDataClient(settings.fyers_app_id, token)
    try:
        payloads = []
        for start in range(0, len(symbols), 50):
            payloads.append(await client.quotes(symbols[start:start + 50]))
        now = datetime.now(IST)
        snapshot = {
            "provider": "FYERS",
            "as_of": now.isoformat(),
            "market_state": "TRADING_WINDOW" if now.weekday() < 5 and time(9, 15) <= now.time().replace(tzinfo=None) <= time(15, 30) else "MARKET_CLOSED",
            "score": None,
            "label": "INSUFFICIENT VERIFIED DATA",
            "score_type": "BACKGROUND_COLLECTION_NO_SCORE",
            "score_method": "Automated background quote collection; sentiment withheld pending validated source timestamps.",
            "score_ready": False,
            "components": [],
            "nifty_future_symbol": None,
        }
        stored = await persist_market_snapshot(settings.database_url, payloads, snapshot)
        if not stored.get("persisted"):
            raise HTTPException(status_code=503, detail="Market snapshot persistence failed")
        return {
            "status": "collected",
            "provider": "FYERS",
            "instrument_count": stored.get("instrument_count", 0),
            "sentiment_calculated": False,
            "captured_at": stored.get("captured_at"),
        }
    except FyersAPIError as exc:
        if exc.status_code == 401:
            raise HTTPException(status_code=503, detail="FYERS session expired; manual reauthentication required") from exc
        raise HTTPException(status_code=502, detail="FYERS market collection failed") from exc
    finally:
        await client.close()


@app.get("/api/market/storage-status")
async def market_storage_status() -> dict:
    """Expose whether historical persistence is configured and collecting."""
    return await get_storage_status(settings.database_url)


@app.get("/api/market/quote")
async def market_quote(
    request: Request,
    symbol: str = "NSE:NIFTY50-INDEX",
) -> dict:
    """Return a live FYERS quote for one requested symbol; never expose the token."""
    encrypted = request.cookies.get(TOKEN_COOKIE)
    if not encrypted:
        raise HTTPException(status_code=401, detail="FYERS session is not connected")
    try:
        token = _token_fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise HTTPException(status_code=401, detail="FYERS session is invalid or expired") from exc

    if not symbol.strip() or len(symbol) > 80:
        raise HTTPException(status_code=400, detail="A valid FYERS symbol is required")

    client = FyersDataClient(settings.fyers_app_id, token)
    try:
        payload = await client.quotes([symbol.strip()])
    except FyersAPIError as exc:
        status = 401 if exc.status_code == 401 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to retrieve market quote from FYERS") from exc
    finally:
        await client.close()

    return {
        "provider": "FYERS",
        "instrument": symbol.strip(),
        "market_data": payload,
    }


@app.post("/api/fyers/logout")
async def fyers_logout(response: Response) -> dict[str, str]:
    response.delete_cookie(TOKEN_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return {"status": "disconnected", "provider": "FYERS"}


# Serve the mobile-first dashboard from the same-origin FastAPI application.
_STATIC_DIR = Path(__file__).resolve().parent / "static"
if _STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_STATIC_DIR), html=True), name="dashboard")
