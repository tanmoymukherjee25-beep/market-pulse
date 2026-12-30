from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

_SCHEMA = """
CREATE TABLE IF NOT EXISTS market_snapshots (
 id BIGSERIAL PRIMARY KEY, captured_at TIMESTAMPTZ NOT NULL,
 session_date DATE NOT NULL, provider TEXT NOT NULL, market_state TEXT NOT NULL,
 score DOUBLE PRECISION, label TEXT NOT NULL, score_ready BOOLEAN NOT NULL,
 data_state TEXT NOT NULL, quote_timestamp_quality JSONB NOT NULL,
 components JSONB NOT NULL, dashboard_payload JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_market_snapshots_time ON market_snapshots(captured_at DESC);
CREATE TABLE IF NOT EXISTS instrument_observations (
 id BIGSERIAL PRIMARY KEY,
 snapshot_id BIGINT NOT NULL REFERENCES market_snapshots(id) ON DELETE CASCADE,
 symbol TEXT NOT NULL, instrument_type TEXT NOT NULL, last_price DOUBLE PRECISION,
 change_value DOUBLE PRECISION, change_pct DOUBLE PRECISION, volume DOUBLE PRECISION,
 open_interest DOUBLE PRECISION, open_interest_change_pct DOUBLE PRECISION,
 source_timestamp TIMESTAMPTZ, raw_payload JSONB NOT NULL,
 UNIQUE(snapshot_id,symbol)
);
CREATE INDEX IF NOT EXISTS ix_observations_symbol ON instrument_observations(symbol,snapshot_id DESC);
CREATE TABLE IF NOT EXISTS universe_membership (
 id BIGSERIAL PRIMARY KEY, universe_name TEXT NOT NULL, symbol TEXT NOT NULL,
 effective_from DATE NOT NULL, effective_to DATE, source TEXT NOT NULL,
 recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(universe_name,symbol,effective_from)
);
"""

def _dsn(raw: str) -> str:
    p = urlsplit(raw)
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    q.pop("sslmode", None)
    q.pop("channel_binding", None)
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(q),p.fragment))

def _num(v: Any) -> float | None:
    try:
        n=float(v)
        return n if n == n and abs(n) != float("inf") else None
    except (TypeError,ValueError):
        return None

def _epoch(v: Any) -> datetime | None:
    try:
        n=int(float(v))
        return datetime.fromtimestamp(n,tz=timezone.utc) if n>0 else None
    except (TypeError,ValueError,OverflowError,OSError):
        return None

def _kind(symbol: str) -> str:
    if symbol.endswith("-EQ"): return "NIFTY50_CONSTITUENT"
    if symbol.endswith("-INDEX"): return "INDEX_OR_VIX"
    if symbol.startswith("MCX:"): return "MCX_FUTURE"
    if symbol.startswith("NSE:") and symbol.endswith("FUT"): return "NIFTY_FUTURE"
    return "OTHER"

async def persist_market_snapshot(database_url: str, quote_payloads: list[dict[str,Any]], dashboard: dict[str,Any]) -> dict[str,Any]:
    if not database_url:
        return {"persisted":False,"status":"NOT_CONFIGURED","reason":"DATABASE_URL is not configured"}
    quotes={}
    for payload in quote_payloads:
        for item in payload.get("d",[]) or []:
            if isinstance(item,dict) and item.get("n") and isinstance(item.get("v"),dict):
                quotes[str(item["n"])]=item["v"]
    captured=datetime.now(timezone.utc)
    conn=None
    try:
        conn=await asyncio.wait_for(asyncpg.connect(_dsn(database_url),ssl="require",timeout=8),timeout=10)
        await conn.execute(_SCHEMA)
        async with conn.transaction():
            sid=await conn.fetchval(
                """INSERT INTO market_snapshots
                (captured_at,session_date,provider,market_state,score,label,score_ready,data_state,
                 quote_timestamp_quality,components,dashboard_payload)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10::jsonb,$11::jsonb) RETURNING id""",
                captured,datetime.fromisoformat(dashboard["as_of"]).date(),
                str(dashboard.get("provider","FYERS")),str(dashboard.get("market_state","UNKNOWN")),
                _num(dashboard.get("score")),str(dashboard.get("label","UNKNOWN")),
                bool(dashboard.get("score_ready",False)),str(dashboard.get("data_state","UNKNOWN")),
                json.dumps(dashboard.get("quote_timestamp_quality",{})),
                json.dumps(dashboard.get("components",[])),
                json.dumps(dashboard,separators=(",",":"),default=str))
            for symbol,v in quotes.items():
                await conn.execute(
                    """INSERT INTO instrument_observations
                    (snapshot_id,symbol,instrument_type,last_price,change_value,change_pct,volume,
                     open_interest,open_interest_change_pct,source_timestamp,raw_payload)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb)
                    ON CONFLICT(snapshot_id,symbol) DO NOTHING""",
                    sid,symbol,_kind(symbol),_num(v.get("lp")),_num(v.get("ch")),
                    _num(v.get("chp")),_num(v.get("volume")),_num(v.get("oi")),
                    _num(v.get("oichp")),_epoch(v.get("tt")),
                    json.dumps(v,separators=(",",":"),default=str))
        return {"persisted":True,"status":"STORED","snapshot_id":sid,
                "instrument_count":len(quotes),"captured_at":captured.isoformat()}
    except Exception as exc:
        return {"persisted":False,"status":"WRITE_FAILED","reason":type(exc).__name__,
                "captured_at":captured.isoformat()}
    finally:
        if conn is not None: await conn.close()

async def get_storage_status(database_url: str) -> dict[str,Any]:
    if not database_url:
        return {"configured":False,"status":"NOT_CONFIGURED","snapshot_count":0}
    conn=None
    try:
        conn=await asyncio.wait_for(asyncpg.connect(_dsn(database_url),ssl="require",timeout=5),timeout=7)
        exists=await conn.fetchval("SELECT to_regclass('public.market_snapshots') IS NOT NULL")
        if not exists:
            return {"configured":True,"status":"SCHEMA_NOT_INITIALIZED","snapshot_count":0}
        row=await conn.fetchrow("SELECT COUNT(*) AS n,MIN(captured_at) AS first_at,MAX(captured_at) AS last_at FROM market_snapshots")
        return {"configured":True,"status":"CONNECTED","snapshot_count":row["n"],
                "first_capture":row["first_at"].isoformat() if row["first_at"] else None,
                "last_capture":row["last_at"].isoformat() if row["last_at"] else None}
    except Exception as exc:
        return {"configured":True,"status":"UNAVAILABLE","reason":type(exc).__name__}
    finally:
        if conn is not None: await conn.close()
