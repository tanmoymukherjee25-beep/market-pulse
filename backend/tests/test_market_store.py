import pytest

from datetime import datetime, timezone

from app.services.market_store import (
    _epoch,
    _observation_state,
    get_storage_status,
    persist_market_snapshot,
)


@pytest.mark.asyncio
async def test_storage_status_reports_unconfigured_without_database_url():
    result = await get_storage_status("")
    assert result["configured"] is False
    assert result["status"] == "NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_snapshot_write_reports_unconfigured_without_database_url():
    result = await persist_market_snapshot("", [], {"as_of": "2026-12-30T10:00:00+05:30"})
    assert result["persisted"] is False
    assert result["status"] == "NOT_CONFIGURED"



def test_fyers_tt_day_marker_is_not_treated_as_source_timestamp():
    # FYERS tt is the day's start marker, not the last-trade timestamp.
    marker = _epoch("1798588800")
    assert marker is not None
    captured = datetime(2026, 12, 30, 20, 54, tzinfo=timezone.utc)
    assert _observation_state(None, captured, "CLOSED") == "DELAYED"


def test_rest_quote_snapshot_is_never_labelled_live():
    captured = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    assert _observation_state(None, captured, "TRADING_WINDOW") == "DELAYED"


def test_future_source_timestamp_is_error():
    captured = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    future = datetime(2026, 12, 30, 10, 2, tzinfo=timezone.utc)
    assert _observation_state(future, captured, "TRADING_WINDOW") == "ERROR"


def test_old_source_timestamp_is_stale():
    captured = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)
    old = datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc)
    assert _observation_state(old, captured, "TRADING_WINDOW") == "STALE"
