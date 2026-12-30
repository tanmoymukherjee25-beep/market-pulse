from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

FYERS_SYMBOL_MASTERS = {
    "NSE_CM": "https://public.fyers.in/sym_details/NSE_CM_sym_master.json",
    "NSE_FO": "https://public.fyers.in/sym_details/NSE_FO_sym_master.json",
    "MCX_COM": "https://public.fyers.in/sym_details/MCX_COM_sym_master.json",
}


@dataclass(frozen=True)
class SymbolMasterSnapshot:
    segment: str
    retrieved_at: str
    sha256: str
    instruments: dict[str, dict[str, Any]]


async def fetch_symbol_master(
    segment: str,
    client: httpx.AsyncClient | None = None,
) -> SymbolMasterSnapshot:
    """Fetch and parse the official FYERS JSON symbol master.

    The caller should persist the returned hash and retrieval timestamp for
    auditability. No API credentials are needed for this public metadata file.
    """
    if segment not in FYERS_SYMBOL_MASTERS:
        raise ValueError(f"Unsupported symbol-master segment: {segment}")

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=30.0)
    try:
        response = await http.get(FYERS_SYMBOL_MASTERS[segment])
        response.raise_for_status()
        raw = response.content
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Unexpected FYERS symbol-master format")

        instruments: dict[str, dict[str, Any]] = {}
        for symbol, details in payload.items():
            if isinstance(symbol, str) and isinstance(details, dict):
                instruments[symbol] = details

        return SymbolMasterSnapshot(
            segment=segment,
            retrieved_at=datetime.now(timezone.utc).isoformat(),
            sha256=hashlib.sha256(raw).hexdigest(),
            instruments=instruments,
        )
    finally:
        if owns_client:
            await http.aclose()


def find_symbols(
    snapshot: SymbolMasterSnapshot,
    query: str,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Case-insensitive ticker/metadata search; returns exact provider symbols."""
    term = query.strip().casefold()
    if not term:
        return []

    matches = []
    for ticker, details in snapshot.instruments.items():
        searchable = " ".join([ticker, *(str(v) for v in details.values())])
        if term in searchable.casefold():
            matches.append({"symbol": ticker, **details})
            if len(matches) >= max(1, min(limit, 100)):
                break
    return matches
