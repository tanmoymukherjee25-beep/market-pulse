import pytest

from app.services.market_store import get_storage_status, persist_market_snapshot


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
