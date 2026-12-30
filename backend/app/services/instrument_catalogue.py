from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .symbol_master import SymbolMasterSnapshot, find_symbols


@dataclass(frozen=True)
class InstrumentSpec:
    key: str
    display_name: str
    segment: str
    search_terms: tuple[str, ...]
    instrument_kind: str


TARGET_INSTRUMENTS = (
    InstrumentSpec("NIFTY_50", "NIFTY 50", "NSE_CM", ("NIFTY50-INDEX",), "index"),
    InstrumentSpec("NIFTY_500", "NIFTY 500", "NSE_CM", ("NIFTY500-INDEX",), "index"),
    InstrumentSpec("BANK_NIFTY", "BANK NIFTY", "NSE_CM", ("NIFTYBANK-INDEX", "BANKNIFTY-INDEX"), "index"),
    InstrumentSpec("NIFTY_MIDCAP_150", "NIFTY MIDCAP 150", "NSE_CM", ("NIFTYMIDCAP150-INDEX",), "index"),
    InstrumentSpec("NIFTY_SMALLCAP_250", "NIFTY SMALLCAP 250", "NSE_CM", ("NIFTYSMALLCAP250-INDEX",), "index"),
    InstrumentSpec("GOLD", "Gold (MCX futures)", "MCX_COM", ("GOLD",), "commodity_future"),
    InstrumentSpec("SILVER", "Silver (MCX futures)", "MCX_COM", ("SILVER",), "commodity_future"),
    InstrumentSpec("CRUDE_OIL", "Crude Oil (MCX futures)", "MCX_COM", ("CRUDEOIL",), "commodity_future"),
)


def discover_instrument(
    spec: InstrumentSpec,
    snapshot: SymbolMasterSnapshot,
) -> list[dict[str, Any]]:
    """Return candidate matches; never silently select an arbitrary contract."""
    candidates: list[dict[str, Any]] = []
    for term in spec.search_terms:
        candidates.extend(find_symbols(snapshot, term, limit=100))
    # De-duplicate by exact provider symbol.
    unique = {str(item.get("symbol")): item for item in candidates}
    results = list(unique.values())

    if spec.instrument_kind == "index":
        # Indexes must match the exact index ticker, not merely a similar name.
        expected = {term.upper() for term in spec.search_terms}
        results = [
            item for item in results
            if str(item.get("symbol", "")).upper().split(":")[-1] in expected
        ]
    else:
        # Commodity results are candidates only. Caller must select a live,
        # non-expired contract and show its expiry to the user.
        results = [
            item for item in results
            if str(item.get("symbol", "")).upper().startswith("MCX:")
            and any(term in str(item.get("symbol", "")).upper() for term in spec.search_terms)
        ]
    return sorted(results, key=lambda item: str(item.get("symbol", "")))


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
                "segment": spec.segment,
                "status": "MASTER_NOT_LOADED",
                "candidates": [],
            })
            continue

        candidates = discover_instrument(spec, snapshot)
        report.append({
            "key": spec.key,
            "name": spec.display_name,
            "segment": spec.segment,
            "status": "CANDIDATES_FOUND" if candidates else "NOT_FOUND",
            "candidate_count": len(candidates),
            "candidates": candidates,
            "requires_quote_test": True,
            "requires_history_test": True,
        })
    return report
