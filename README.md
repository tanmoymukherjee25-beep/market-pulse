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
## Historical storage (PostgreSQL)

The API can persist each successful dashboard snapshot to PostgreSQL. It stores the complete dashboard calculation, provider quote payloads, source timestamps, per-instrument observations, and data-quality flags. The schema is created idempotently on the first successful write.

1. Create a dedicated PostgreSQL database for MARKET PULSE (Neon Free is sufficient for initial development; current allowance is 1 GB storage and 100 compute-hours/month).
2. Add its pooled connection string to the dedicated Vercel project's Production environment as `DATABASE_URL`. Keep credentials out of GitHub and chat.
3. Redeploy production so the environment variable is available.
4. Open `/api/market/storage-status` and confirm `CONNECTED`.
5. Open the dashboard while FYERS is authenticated. Each dashboard refresh then stores one snapshot; inspect `historical_storage` in the dashboard API response for `STORED`.

The current collector stores observations when the dashboard is requested. It is not yet an unattended intraday collector: automatic scheduled collection requires server-side encrypted FYERS session storage and a supported schedule plan. Never infer continuous historical coverage from occasional dashboard refreshes.

Tables: `market_snapshots`, `instrument_observations`, and `universe_membership`. The membership table is reserved for dated constituent-universe history so future backtests can avoid survivorship bias.
