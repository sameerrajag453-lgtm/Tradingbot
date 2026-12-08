# Multi-Exchange Futures Trading Bot (Streamlit + CCXT)

Nine exchanges only: **Gate.io, MEXC, Binance, OKX, Bybit, Bitget, BingX, KuCoin, CoinEx** (USDT-margined perpetuals).
**Paper mode is the default.** Real orders happen only in LIVE mode after you type `ENABLE LIVE`.

> **Risk notice.** Futures trading with leverage can lose more than you expect, quickly. Run paper mode first,
> then testnet/demo, then tiny live sizes. Nothing here is financial advice and there is no warranty.

## Honest status of the integrations
| What | State |
|---|---|
| Paper engine, risk rules, duplicate guard, kill switch, SL/TP simulation, dashboard logic | Unit-tested (`pytest`) |
| Nine CCXT adapters (balance, ticker, positions, funding, leverage/margin, orders, verification) | Written against CCXT's unified API; **not exercised against live exchanges by the author** |
| Per-exchange order params (OKX `tdMode`, KuCoin/MEXC leverage params, ...) | Best effort - **verify each exchange on testnet/demo or with tiny size before trusting it** |

An exchange shows **LIVE CONNECTED** only after an authenticated balance call succeeded. An order shows success
only after the exchange itself reports it filled or resting. Anything else is `FAILED`, `PARTIAL`, or `UNVERIFIED`.

Known limits: MEXC restricts futures order placement via API at times (orders will show FAILED). Testnet exists only
where CCXT supports it (not MEXC or CoinEx). The bot assumes **one-way (net) position mode** on every exchange.
API withdrawal permission cannot be read through the API: create keys with **trade-only** rights and IP-whitelist them.

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate     # Python 3.11+
pip install -r requirements-dev.txt
cp .env.example .env                                  # edit; never commit
export $(grep -v '^#' .env | xargs)                   # or set variables your own way
streamlit run app.py
```

## Tests
```bash
pytest -q
```
CI runs the same on every push (`.github/workflows/tests.yml`).

## Upload to GitHub
```bash
git init && git add . && git commit -m "Futures bot"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```
Check `git status` first: `.env` and `.streamlit/secrets.toml` are git-ignored and must never be pushed. Use a **private** repo.

## Deploy on Streamlit Community Cloud
1. Go to share.streamlit.io, sign in with GitHub, click **Create app**, pick the repo, branch `main`, main file `app.py`, Python 3.11+.
2. **Advanced settings -> Secrets**: paste values in the format of `.streamlit/secrets.toml.example`.
3. **Set `APP_PASSWORD`** - Streamlit apps are public URLs. LIVE mode refuses to enable without it. Also set the app to private/invite-only in sharing settings.
4. Deploy. Start in Paper mode.

**Persistence caveat:** Streamlit Cloud's disk is ephemeral. SQLite (orders, paper accounts, kill switch) can reset when the app
restarts or redeploys. Live positions and balances are always read from the exchange, so real trading state is never lost;
only the bot's local history is. For durable history, host the app on a VM/container with a mounted volume and set `DB_PATH`.
Also note some exchanges geo-block cloud IPs (e.g. Binance from US hosts); such exchanges show ERROR instead of faking a connection.

## API key setup
Create keys on each exchange with **Read + Futures Trade** only (withdrawals OFF, IP whitelist if possible).
Secret names: `<EXCHANGE>_API_KEY`, `<EXCHANGE>_API_SECRET`, plus `<EXCHANGE>_API_PASSPHRASE` for OKX, Bitget, KuCoin.
Exchange prefixes: `GATEIO MEXC BINANCE OKX BYBIT BITGET BINGX KUCOIN COINEX`. Testnet keys: `<EXCHANGE>_TESTNET_API_KEY` etc.

## Safety features
Paper default - explicit LIVE (typed confirmation + app password) - max order size - leverage cap - max daily loss -
balance/min-quantity validation - duplicate-order guard (10 s window) - reduce-only closes - persisted kill switch
(blocks new positions, closes still allowed; "Kill switch + CLOSE ALL" button) - no automatic retry of order submissions -
orders verified via the exchange (by order id, then client order id) - SL/TP placed only after a confirmed fill and reported separately.

## Layout
`app.py` UI - `config.py` - `exchange_manager.py` - `order_executor.py` - `position_manager.py` - `risk_manager.py` -
`database.py` - `market_data.py` - `exchanges/` (9 adapters + `paper.py`) - `tests/` - `.github/workflows/`

## Timed orders (e.g. 11:30:14)
Trade page > **Execution time > At a set time**: pick date, timezone and `HH:MM:SS`, then press *Schedule OPEN/CLOSE ...*.
Works with market and limit orders. Jobs are stored in SQLite and run by a background thread inside the app, so the app must be
**running** at that time (Railway/VPS yes; Colab or sleeping hosts no). Price/balance/risk checks happen ~10 s early, the order is
sent at the target second, and the Scheduled orders page shows how many ms after target it was sent. Millisecond accuracy is not
guaranteed. A job missed because the app was down is marked MISSED, never executed late. Timed CLOSE ALL is not offered (use Close Long/Short).
Scheduled LIVE orders can only be created after LIVE was enabled; kill switch and limits are checked again at fire time.

## Setup page
Paper (starting balance, reset), Live (key checklist per exchange, test connection, steps) and Risk limits (saved in DB).

## Live prices + paper trades (Markets tab)
Prices come from public exchange data, polled every 3 s. The Paper LONG/SHORT buttons always use the paper account, even if LIVE is selected.

## Telegram alerts
Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (Setup > Telegram explains how). You get a message when an order is confirmed by the exchange
(open or close; paper, testnet, live, timed or manual) and, in live/testnet, when an order FAILS or cannot be verified.

## Exchange-style dashboard, timed close and pending orders
Bottom tabs: Markets, Chart (candles), Trade, Positions, Assets. Every open position has **Market close** and **Close at time / limit**
(limit close = reduce-only limit order; pending until price is reached; cancellable). Pending entry orders appear under Trade > Orders with
**Cancel now / Cancel at time**. Timed closes/cancels run in the same scheduler as timed orders and are verified with the exchange
(cancel shows VERIFIED_CANCELED, or ALREADY_FILLED if it filled first). Charts need `plotly` (in requirements.txt).


---
# Institutional Pro terminal + Scheduled Auto-Close (v3)

## Pages (sidebar)
Overview - Live Trading - Paper Trading - Exchanges - Positions - Orders - Trade History - Risk Management - Settings.
Sidebar also has the **Account mode** (Paper / Testnet / LIVE), timezone and kill-switch status. Paper Trading never talks to real exchanges.

## Scheduled Auto-Close
Configure it on the trade form (next to TP/SL) or add it later to an open position (Positions page).
* **Duration** (30s, 5m, 30m, 1h, 2h30m, custom): the countdown starts when the entry order is **confirmed filled**, not when you click.
  (Limit entries: schedule waits in `WAITING_FILL`; the countdown starts when the fill is detected, within ~5 s.)
* **Fixed date/time + timezone** (stored as UTC).
* At the due time the bot re-reads the REAL position, closes the actual remaining quantity with a **reduce-only market order**,
  verifies on the exchange that the position is gone, records reason `SCHEDULED`, alerts via Telegram.
* TP/SL/manual/partial: closing a position any other way cancels its schedule; a partial close just reduces what is closed later.
* Duplicate-proof: one active schedule per position (DB-level), atomic claim `ARMED -> EXECUTING`, so concurrent threads/processes cannot both close.
* Unknown results (timeout, crash) become `UNVERIFIED` and are **never resubmitted automatically**; the worker reconciles against the real
  position, and you get a Telegram alert. `Retry now` on the Positions page is a deliberate manual action.

### Database (created automatically on start, nothing to migrate manually)
New tables `trades`, `auto_closes`, `equity_snapshots`. Existing tables are untouched. SQLite runs in WAL mode so the web and worker processes share it.

## Railway
1. Service **Variables**: `APP_PASSWORD`, `DB_PATH=/data/bot.db`, exchange keys, optional Telegram + risk variables.
2. **Volume** mounted at `/data` (without it the database, schedules and history reset on every deploy).
3. **Procfile** is now `web: python start.py`. `start.py` runs `worker.py` (timed orders + auto-close + reconciliation, restarted if it dies)
   next to Streamlit on `$PORT`. This is needed because Streamlit only runs `app.py` when someone opens the page: without a worker, a schedule due after
   a redeploy would wait for the next visitor. **Rollback** (if anything goes wrong): `web: streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true`.
4. Keep ONE replica of the service (claims are atomic, but one is simplest).

## Tests
`pytest -q` (45 tests): paper trading, TP/SL, duration + fixed auto-close, manual/partial close, duplicate prevention, restart recovery,
concurrent execution, unknown-result handling, risk limits, Telegram, and a fake-Streamlit smoke test that runs every page. They do **not** cover
real exchanges or the visual look.

## Known limitations
* Real exchange behaviour (live/testnet) has not been tested by the author; run testnet first.
* **Hedge mode order parameters are not implemented** (positions are identified by exchange + symbol + side, but orders assume one-way mode).
* Exit price / PnL of positions closed by the exchange itself (TP/SL on the exchange, liquidation) are estimated from the last price.
* Paper-mode TP/SL and limit fills are evaluated when positions/orders are read, not tick-by-tick.
