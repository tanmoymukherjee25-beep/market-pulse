# FYERS Integration Foundation

Status: implementation specification, 31 December 2026. No credentials or live API calls have been used in this commit.

## Confirmed app model
MARKET PULSE will initially connect to the owner's own FYERS Individual Non-Trading App. FYERS documents that this app type provides historical data, quotes and market data, but does not grant order placement. Individual apps work only for the app creator; they are not a public multi-user OAuth solution.

Official references:
- https://fyers.in/api-docs/v3/getting-started/create-an-app/individual-app/
- https://fyers.in/api-docs/v3/api/authentication/individual-app/
- https://fyers.in/api-docs/v3/api/authentication/individual-app/authentication-flow
- https://fyers.in/api-docs/v3/api/authentication/individual-app/generate-auth-code/
- https://fyers.in/api-docs/v3/api/authentication/individual-app/validate-auth-code/

## Authentication sequence
1. Backend creates a cryptographically random, short-lived OAuth state value and stores it server-side with an expiry and one-time-use flag.
2. Browser is redirected to the FYERS authorization URL using the app ID, exact redirect URI registered in the FYERS app, response_type=code and the generated state.
3. FYERS redirects to the registered URI with auth_code and state.
4. Backend compares returned state with the stored state; reject missing, mismatched, expired or reused state.
5. Backend computes SHA-256 of the literal app_id:app_secret string and exchanges auth_code at the Validate Auth Code endpoint.
6. Backend stores the resulting access token in server-side secret storage only. Never return it to the browser or write it to logs.
7. All data requests use the documented Authorization header format app_id:access_token.
8. FYERS documents that access tokens expire daily at 6:30 AM IST. The app must expose a clear reconnect/reauthorize state and must not pretend data is live when the token expires.

Important: FYERS individual-app login requires the account holder to complete the provider's login/2FA flow. Do not attempt to bypass this or assume unattended token refresh is available.

## Redirect URI
Use only the exact redirect URI already registered in the FYERS app. Do not change it until the existing value is confirmed. The callback endpoint must be HTTPS, controlled by this project, and must avoid storing auth_code in analytics, access logs or browser history beyond what is necessary.

## Secret handling
Required server-side environment variables:
- FYERS_APP_ID
- FYERS_APP_SECRET
- FYERS_REDIRECT_URI
- FYERS_ACCESS_TOKEN (runtime secret, set only after successful authentication)

Rules:
- Never commit .env, tokens, app secrets, auth codes or account identifiers.
- Commit .env.example with variable names only and blank values.
- Add .env, .env.* (except .env.example), token files and local credential stores to .gitignore.
- Redact Authorization headers and OAuth query parameters from logs.
- Use HTTPS for all callback and API traffic.
- Do not request credentials in ChatGPT. The owner enters them directly into a secure server environment or the FYERS login page.

## Instrument discovery
Use the daily official FYERS Symbol Master JSON rather than guessed ticker strings:
- NSE Capital Market: https://public.fyers.in/sym_details/NSE_CM_sym_master.json
- MCX Commodity: https://public.fyers.in/sym_details/MCX_COM_sym_master.json

The symbol master is refreshed daily. Store its retrieval timestamp and content hash. Resolve exact ticker, fytoken, segment, instrument type, underlying, expiry and trade status where present. Never hard-code an expired commodity contract. For MCX, choose an explicit contract and expiry and display that contract clearly.

Index candidate identifiers mentioned in FYERS documentation include NSE:NIFTY50-INDEX. Other index tickers must be discovered from the current master or validated by authenticated quote/history calls; do not guess.

## Read-only connectivity test plan
After the owner has configured the exact redirect URI and secrets in the dedicated backend:
1. Complete interactive FYERS login.
2. Verify state and exchange auth_code server-side.
3. Verify the returned token by requesting a harmless read-only endpoint.
4. Query quotes for the five target indices, one at a time or in a small batch.
5. Request a small daily-history range for each supported index.
6. Resolve and test one candidate Gold, Silver and Crude contract from the current MCX master.
7. Test one small WebSocket subscription set and confirm timestamps/updates.
8. Record success, provider error code, symbol, source time, receive time and data quality; redact all credentials.
9. Do not invoke order, trade, modify-order or position-management endpoints.

## FYERS Standard capacity design
Design to the documented Standard limits: up to 100 subscribed symbols on the Data WebSocket and up to 50 symbols per Quotes request. Start with the five indices and a small pilot set. Do not reserve all 100 slots in advance. A 100-symbol stream cannot be described as complete live NIFTY 500 breadth.

## Data quality and operating states
Every data point must carry source, symbol, exchange/segment, currency/unit, source_timestamp, received_at and quality_status.
Quality states: LIVE, DELAYED, STALE, MISSING, ERROR, HISTORICAL. Never display stale or historical values with a live label.

## Immediate implementation order
1. Create backend skeleton and secret-safe configuration.
2. Add symbol-master downloader/parser with snapshot hashing and tests.
3. Add OAuth state/callback/token exchange.
4. Add read-only quote/history adapter.
5. Add WebSocket collector with reconnect and stale-feed handling.
6. Add instrument coverage report for the five indices and three MCX assets.
7. Only after this, select database and dashboard integration details.

## Out of scope
- Order placement or trading.
- Public multi-user FYERS login using an Individual App.
- Storing FYERS credentials in GitHub or frontend code.
- Claiming full-market live breadth with partial symbol coverage.
- Deploying into any pre-existing Vercel project or repository.