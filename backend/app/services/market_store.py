from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg


def _dsn(raw: str) -> str:
    parts = urlsplit(raw)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.pop("sslmode", None)
    query.pop("channel_binding", None)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _num(value: Any) -> float | None:
    try:
        number = float(value)
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _epoch(value: Any) -> datetime | None:
    try:
        stamp = int(float(value))
        return datetime.fromtimestamp(stamp, tz=timezone.utc) if stamp > 0 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _sentiment_label(label: str | None) -> str:
    normalised = (label or "").strip().upper().replace(" ", "_")
    allowed = {"EXTREME_FEAR", "FEAR", "NEUTRAL", "GREED", "EXTREME_GREED"}
    return normalised if normalised in allowed else "UNAVAILABLE"


def _observation_state(source_time: datetime | None, captured: datetime, market_state: str) -> str:
    # FYERS Quotes API documents `tt` as "Today's time" (the day's start
    # marker), not the last-trade or quote-generation timestamp. REST quote
    # snapshots therefore cannot establish source freshness from `tt`.
    # Keep them DELAYED until a timestamped streaming feed is implemented.
    if source_time is None:
        return "DELAYED"
    age = (captured - source_time).total_seconds()
    if age < -60:
        return "ERROR"
    max_age = 300 if market_state == "TRADING_WINDOW" else 36 * 3600
    if age > max_age:
        return "STALE"
    return "DELAYED"


async def persist_market_snapshot(
    database_url: str,
    quote_payloads: list[dict[str, Any]],
    dashboard: dict[str, Any],
) -> dict[str, Any]:
    if not database_url:
        return {"persisted": False, "status": "NOT_CONFIGURED", "reason": "DATABASE_URL is not configured"}

    quotes: dict[str, dict[str, Any]] = {}
    for payload in quote_payloads:
        for item in payload.get("d", []) or []:
            if isinstance(item, dict) and item.get("n") and isinstance(item.get("v"), dict):
                quotes[str(item["n"])] = item["v"]

    captured = datetime.now(timezone.utc)
    connection = None
    try:
        connection = await asyncio.wait_for(
            asyncpg.connect(_dsn(database_url), ssl="require", timeout=8),
            timeout=10,
        )
        async with connection.transaction():
            instrument_rows = await connection.fetch(
                "SELECT id, provider_symbol, instrument_code FROM public.instruments "
                "WHERE provider='FYERS' AND provider_symbol IS NOT NULL AND is_active=TRUE"
            )
            instrument_ids = {row["provider_symbol"]: row["id"] for row in instrument_rows}

            # Resolve the selected NIFTY future explicitly without changing the catalogue's
            # active instrument universe or silently rolling any MCX contract.
            future_symbol = dashboard.get("nifty_future_symbol")
            if future_symbol:
                future_id = await connection.fetchval(
                    "SELECT id FROM public.instruments WHERE instrument_code='NIFTY_FUTURE_NEAREST'"
                )
                if future_id:
                    instrument_ids[str(future_symbol)] = future_id

            saved_observations = 0
            for symbol, values in quotes.items():
                instrument_id = instrument_ids.get(symbol)
                if instrument_id is None:
                    continue
                # Do not interpret FYERS quote field `tt` as a last-trade
                # timestamp. It marks today's date/start, so source time is
                # unknown for this REST snapshot; preserve the raw `tt` below.
                source_time = None
                state = _observation_state(source_time, captured, str(dashboard.get("market_state", "UNKNOWN")))
                await connection.execute(
                    """
                    INSERT INTO public.market_observations
                    (instrument_id, source_timestamp, received_at, last_price, absolute_change,
                     percent_change, volume, open_interest, data_state, provider, raw_payload)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'FYERS',$10::jsonb)
                    """,
                    instrument_id, source_time, captured, _num(values.get("lp")),
                    _num(values.get("ch")), _num(values.get("chp")), _num(values.get("volume")),
                    _num(values.get("oi")), state, json.dumps(values, separators=(",", ":"), default=str),
                )
                saved_observations += 1

            ready = bool(dashboard.get("score_ready")) and _num(dashboard.get("score")) is not None
            quality = "VALID" if ready else "INSUFFICIENT_DATA"
            snapshot_id = await connection.fetchval(
                """
                INSERT INTO public.sentiment_snapshots
                (calculated_at, score, sentiment_label, quality_state, methodology_version, notes)
                VALUES ($1,$2,$3,$4,$5,$6) RETURNING id
                """,
                captured, _num(dashboard.get("score")),
                _sentiment_label(dashboard.get("label")), quality,
                str(dashboard.get("score_type") or "UNSPECIFIED"),
                str(dashboard.get("score_method") or "")[:4000],
            )

            core_keys = {"breadth", "momentum", "volatility", "volume"}
            for component in dashboard.get("components", []) or []:
                if not isinstance(component, dict) or not component.get("key"):
                    continue
                component_score = _num(component.get("score"))
                component_key = str(component["key"])
                component_state = "VALID" if component_score is not None else "MISSING"
                weight = 0.25 if component_key in core_keys else 0.0
                evidence = {
                    "name": component.get("name"),
                    "detail": component.get("detail"),
                    "coverage": component.get("coverage"),
                    "quote_timestamp_quality": dashboard.get("quote_timestamp_quality", {}),
                    "breadth": dashboard.get("breadth", {}),
                }
                await connection.execute(
                    """
                    INSERT INTO public.sentiment_components
                    (snapshot_id, component_key, component_score, weight, data_state, evidence)
                    VALUES ($1,$2,$3,$4,$5,$6::jsonb)
                    """,
                    snapshot_id, component_key, component_score, weight,
                    component_state, json.dumps(evidence, separators=(",", ":"), default=str),
                )

            await connection.execute(
                """
                INSERT INTO public.data_source_status
                (provider, data_domain, status, checked_at, last_success_at, details)
                VALUES ('FYERS','market_snapshot','CONNECTED',$1,$1,$2::jsonb)
                """,
                captured,
                json.dumps({
                    "observation_count": saved_observations,
                    "quote_snapshot_only": True,
                    "streaming": False,
                    "score_ready": ready,
                }),
            )

        return {
            "persisted": True,
            "status": "STORED",
            "snapshot_id": snapshot_id,
            "instrument_count": saved_observations,
            "score_ready": ready,
            "quality_state": quality,
            "captured_at": captured.isoformat(),
        }
    except Exception as exc:
        return {
            "persisted": False,
            "status": "WRITE_FAILED",
            "reason": type(exc).__name__,
            "captured_at": captured.isoformat(),
        }
    finally:
        if connection is not None:
            await connection.close()


async def store_fyers_session(
    database_url: str,
    encrypted_access_token: str,
    expires_at: datetime,
) -> bool:
    """Persist the already-encrypted FYERS token for server-side scheduled jobs."""
    if not database_url:
        return False
    connection = None
    try:
        connection = await asyncio.wait_for(
            asyncpg.connect(_dsn(database_url), ssl="require", timeout=8),
            timeout=10,
        )
        await connection.execute(
            """
            INSERT INTO public.fyers_sessions
            (session_key, encrypted_access_token, expires_at, updated_at, provider, status)
            VALUES ('primary',$1,$2,now(),'FYERS','CONNECTED')
            ON CONFLICT (session_key) DO UPDATE SET
                encrypted_access_token=EXCLUDED.encrypted_access_token,
                expires_at=EXCLUDED.expires_at,
                updated_at=now(),
                provider='FYERS',
                status='CONNECTED'
            """,
            encrypted_access_token,
            expires_at,
        )
        return True
    finally:
        if connection is not None:
            await connection.close()


async def load_fyers_session(database_url: str) -> dict[str, Any] | None:
    """Return the encrypted token record only when it has not expired."""
    if not database_url:
        return None
    connection = None
    try:
        connection = await asyncio.wait_for(
            asyncpg.connect(_dsn(database_url), ssl="require", timeout=8),
            timeout=10,
        )
        row = await connection.fetchrow(
            """
            SELECT encrypted_access_token, expires_at
            FROM public.fyers_sessions
            WHERE session_key='primary' AND provider='FYERS'
              AND status='CONNECTED' AND expires_at > now()
            """
        )
        return dict(row) if row else None
    finally:
        if connection is not None:
            await connection.close()


async def get_storage_status(database_url: str) -> dict[str, Any]:
    if not database_url:
        return {"configured": False, "status": "NOT_CONFIGURED", "snapshot_count": 0}

    connection = None
    try:
        connection = await asyncio.wait_for(
            asyncpg.connect(_dsn(database_url), ssl="require", timeout=5),
            timeout=7,
        )
        exists = await connection.fetchval(
            "SELECT to_regclass('public.sentiment_snapshots') IS NOT NULL"
        )
        if not exists:
            return {"configured": True, "status": "SCHEMA_NOT_INITIALIZED", "snapshot_count": 0}
        row = await connection.fetchrow(
            "SELECT COUNT(*) AS n, MIN(calculated_at) AS first_at, MAX(calculated_at) AS last_at "
            "FROM public.sentiment_snapshots"
        )
        observations = await connection.fetchval("SELECT COUNT(*) FROM public.market_observations")
        return {
            "configured": True,
            "status": "CONNECTED",
            "snapshot_count": row["n"],
            "observation_count": observations,
            "first_capture": row["first_at"].isoformat() if row["first_at"] else None,
            "last_capture": row["last_at"].isoformat() if row["last_at"] else None,
        }
    except Exception as exc:
        return {"configured": True, "status": "UNAVAILABLE", "reason": type(exc).__name__}
    finally:
        if connection is not None:
            await connection.close()
