from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .symbol_master import SymbolMasterSnapshot, find_symbols


@dataclass(frozen=True)
class InstrumentSpec:
    key: str
    display_name: str
    segment: str
    exact_tickers: tuple[str, ...] = ()
    commodity_code: str | None = None
    instrument_kind: str = "index"


# Index tickers are candidates only when the exact ticker exists in today's
# official NSE_CM master. Do not manufacture symbols from display names.
TARGET_INSTRUMENTS = (
    InstrumentSpec("NIFTY_50", "NIFTY 50", "NSE_CM", ("NSE:NIFTY50-INDEX",)),
    InstrumentSpec("NIFTY_500", "NIFTY 500", "NSE_CM", ("NSE:NIFTY500-INDEX",)),
    InstrumentSpec("BANK_NIFTY", "BANK NIFTY", "NSE_CM",
                   ("NSE:NIFTYBANK-INDEX", "NSE:BANKNIFTY-INDEX")),
    InstrumentSpec("NIFTY_MIDCAP_150", "NIFTY MIDCAP 150", "NSE_CM",
                   ("NSE:NIFTYMIDCAP150-INDEX",)),
    InstrumentSpec("NIFTY_SMALLCAP_250", "NIFTY SMALLCAP 250", "NSE_CM",
                   ("NSE:NIFTYSMALLCAP250-INDEX",)),
    InstrumentSpec("GOLD", "Gold (standard MCX futures)", "MCX_COM",
                   commodity_code="GOLD", instrument_kind="commodity_future"),
    InstrumentSpec("SILVER", "Silver (standard MCX futures)", "MCX_COM",
                   commodity_code="SILVER", instrument_kind="commodity_future"),
    InstrumentSpec("CRUDE_OIL", "Crude Oil (standard MCX futures)", "MCX_COM",
                   commodity_code="CRUDEOIL", instrument_kind="commodity_future"),
)


def _expiry_iso(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        stamp = int(float(value))
        # FYERS symbol-master expiryDate is an epoch timestamp.
        return datetime.fromtimestamp(stamp, tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def discover_instrument(
    spec: InstrumentSpec,
    snapshot: SymbolMasterSnapshot,
) -> list[dict[str, Any]]:
    """Resolve only exact index tickers or standard, dated MCX futures.

    No arbitrary contract is selected. Commodity candidates are returned with
    exact expiry metadata so a later quote/permission test can select safely.
    """
    if spec.instrument_kind == "index":
        found = []
        for ticker in spec.exact_tickers:
            details = snapshot.instruments.get(ticker)
            if isinstance(details, dict):
                found.append({
                    "symbol": ticker,
                    "provider_name": details.get("exSymName") or details.get("symDetails"),
                    "trade_status": details.get("tradeStatus"),
                    "fy_token": details.get("fyToken"),
                })
        return found

    if not spec.commodity_code:
        return []

    # Standard-size contracts only. This deliberately excludes mini/micro
    # variants (e.g. GOLDM / SILVERM) rather than mixing unlike contracts.
    pattern = re.compile(
        "^MCX:" + re.escape(spec.commodity_code) + "[0-9]{2}[A-Z]{3}FUT$",
        re.IGNORECASE,
    )
    today = datetime.now(timezone.utc).date()
    found = []
    for ticker, details in snapshot.instruments.items():
        if not pattern.fullmatch(ticker):
            continue
        if not isinstance(details, dict) or str(details.get("tradeStatus", "1")) != "1":
            continue
        expiry = _expiry_iso(details.get("expiryDate"))
        if not expiry or expiry < today.isoformat():
            continue
        found.append({
            "symbol": ticker,
            "expiry_date": expiry,
            "trade_status": details.get("tradeStatus"),
            "lot_size": details.get("minLotSize"),
            "tick_size": details.get("tickSize"),
            "fy_token": details.get("fyToken"),
        })
    return sorted(found, key=lambda item: (item["expiry_date"], item["symbol"]))


def build_coverage_report(
    snapshots: dict[str, SymbolMasterSnapshot],
) -> list[dict[str, Any]]:
    report = []
    for spec in TARGET_INSTRUMENTS:
        snapshot = snapshots.get(spec.segment)
        if snapshot is None:
            report.append({
                "key": spec.key,
                "name": spec.display_name,
                "provider": "FYERS",
                "segment": spec.segment,
                "status": "MASTER_NOT_LOADED",
                "candidates": [],
            })
            continue

        candidates = discover_instrument(spec, snapshot)
        discovery_candidates = []
        if spec.instrument_kind == "index" and not candidates and spec.key == "NIFTY_SMALLCAP_250":
            # FYERS may abbreviate "Smallcap" as "SMLCAP" in provider tickers.
            # Search both ticker and metadata fields; do not assume an -INDEX suffix.
            seen_symbols: set[str] = set()
            for term in ("SMALLCAP", "SMLCAP", "SMALL CAP", "NIFTY SMALL"):
                for item in find_symbols(snapshot, term, limit=100):
                    ticker = str(item.get("symbol", ""))
                    label = str(item.get("exSymName") or item.get("symDetails") or "")
                    searchable = (ticker + " " + label).upper()
                    if not ticker or ticker in seen_symbols:
                        continue
                    if not any(token in searchable for token in ("SMALLCAP", "SMLCAP", "SMALL CAP")):
                        continue
                    seen_symbols.add(ticker)
                    discovery_candidates.append({
                        "symbol": ticker,
                        "provider_name": label,
                        "trade_status": item.get("tradeStatus"),
                        "fy_token": item.get("fyToken"),
                    })
        report.append({
            "key": spec.key,
            "name": spec.display_name,
            "provider": "FYERS",
            "segment": spec.segment,
            "status": "EXACT_MATCH_FOUND" if candidates else "NOT_FOUND_IN_CURRENT_MASTER",
            "candidate_count": len(candidates),
            "candidates": candidates,
            "discovery_candidates": discovery_candidates,
            "selection_policy": (
                "Exact ticker only; quote test required"
                if spec.instrument_kind == "index"
                else "Standard-size active futures only; expiry shown; quote test required"
            ),
        })

    # Bitcoin is intentionally separate: it is not a FYERS/NSE/MCX instrument.
    report.append({
        "key": "BITCOIN",
        "name": "Bitcoin",
        "provider": "EXTERNAL_PROVIDER_REQUIRED",
        "segment": None,
        "status": "NOT_CONFIGURED",
        "candidates": [],
        "selection_policy": "Choose a quote currency and confirm provider display/licensing terms before integration",
    })
    return report
