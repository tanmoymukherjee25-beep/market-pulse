# MARKET PULSE

Indian market intelligence dashboard focused on Indian indices and selected assets.

## Initial scope

### Indian indices
- NIFTY 50
- NIFTY 500
- BANK NIFTY
- NIFTY MIDCAP 150
- NIFTY SMALLCAP 250

Display 1D, 7D, 30D and 90D performance, using the latest available completed close and the most recent available close on or before each calendar lookback date.

### Other assets
- Gold
- Silver
- Crude Oil
- Bitcoin

Display price, quote currency/unit, percentage movement, source and last-updated timestamp. Commodity futures must show the exact contract and expiry; never silently mix spot and futures or roll contracts.

Global equity indices and global sentiment are deferred.

## Product principles
1. Accuracy and source transparency before visual polish.
2. Never label stale, delayed, estimated or demo data as live.
3. Preserve historical observations, source timestamps and data-quality flags.
4. Keep all provider credentials server-side; never commit secrets.
5. This is a monitoring and intelligence product, not an order-execution system.
6. Do not redistribute exchange data without the required permissions.

## Proposed architecture
- Indian market data: FYERS Standard, subject to account-level symbol and permission validation.
- Commodities: validate supported MCX instruments and public-display rights.
- Bitcoin: separate provider, subject to licence and attribution review.
- Backend: server-side ingestion, normalisation, validation and calculation.
- Database: PostgreSQL for historical prices, constituent snapshots and sentiment records.
- Frontend: responsive dashboard consuming a normalised backend API.

All technology and provider choices remain provisional until tested.

## Fear & Greed research
Candidate dimensions:
- Market breadth and participation
- Price momentum
- Volatility
- Trading activity and volume confirmation
- Derivatives sentiment, only if it adds independent information

No weights or thresholds are final. Historical testing must precede release. Preserve component values and data-quality flags; withhold or downgrade scores when critical inputs are missing or stale.

## Project isolation
This is a completely independent project. Do not clone, import, modify or deploy from any existing repository or Vercel project. Use only this dedicated repository and separately provisioned infrastructure.
