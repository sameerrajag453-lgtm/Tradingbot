"""Streamlit dashboard: Multi-Exchange Futures Trading Bot (paper by default)."""
from __future__ import annotations

import hmac
import time

import pandas as pd
import streamlit as st

from config import DEFAULT_SYMBOLS, EXCHANGES, Settings, get_secret
from database import Database
from exchange_manager import ExchangeManager
from order_executor import OrderExecutor, OrderRequest
from position_manager import PositionManager
from risk_manager import RiskManager

st.set_page_config(page_title="Multi-Exchange Futures Bot", page_icon="📈", layout="wide")
settings = Settings.load()


@st.cache_resource
def get_db(path: str) -> Database:
    return Database(path)


db = get_db(settings.db_path)

# ---------------- access gate (Streamlit Cloud apps are public by default!) ----------------
APP_PASSWORD = get_secret("APP_PASSWORD")
if APP_PASSWORD and not st.session_state.get("authed"):
    st.title("🔒 Futures Bot")
    pw = st.text_input("App password", type="password")
    if pw and hmac.compare_digest(pw, APP_PASSWORD):
        st.session_state.authed = True
        st.rerun()
    st.stop()

# ---------------- sidebar: mode, kill switch ----------------
st.sidebar.title("⚙️ Controls")
choice = st.sidebar.radio("Mode", ["Paper (default)", "Testnet/Demo", "LIVE"], index=0)
mode = {"Paper (default)": "paper", "Testnet/Demo": "testnet", "LIVE": "live"}[choice]
if mode == "live":
    if not APP_PASSWORD:
        st.sidebar.error("LIVE requires APP_PASSWORD to be set (secrets/env) so strangers cannot trade your keys.")
        mode = "paper"
    else:
        st.sidebar.warning("LIVE trades real money. API keys must have WITHDRAWALS DISABLED.")
        if st.sidebar.text_input("Type ENABLE LIVE to confirm") != "ENABLE LIVE":
            st.sidebar.info("LIVE not enabled yet - running in Paper mode.")
            mode = "paper"

if st.session_state.get("mgr_mode") != mode:
    with st.spinner(f"Connecting exchanges ({mode})..."):
        mgr = ExchangeManager(settings, db, mode)
        mgr.connect_all()
    st.session_state.mgr, st.session_state.mgr_mode = mgr, mode
mgr: ExchangeManager = st.session_state.mgr
risk = RiskManager(settings, db, mode)
executor = OrderExecutor(mgr, risk, db, settings)
pm = PositionManager(mgr)

ks = risk.kill_switch_active()
if ks:
    st.sidebar.error("🛑 KILL SWITCH ACTIVE: new positions blocked")
    if st.sidebar.button("Deactivate kill switch"):
        risk.set_kill_switch(False)
        st.rerun()
else:
    if st.sidebar.button("🛑 ACTIVATE KILL SWITCH", type="primary"):
        risk.set_kill_switch(True)
        st.rerun()
if st.sidebar.button("🛑 Kill switch + CLOSE ALL everywhere"):
    risk.set_kill_switch(True)
    st.session_state.last_results = pm.close_all(executor)
    st.rerun()
st.sidebar.divider()
st.sidebar.caption(f"Max order: {settings.max_order_usdt} USDT margin  \nMax daily loss: {settings.max_daily_loss_usdt} USDT  \n"
                   f"Max leverage: {settings.max_leverage}x")
st.sidebar.caption("Cannot verify withdrawal permission via API: create keys with trade-only rights.")

# ---------------- header ----------------
banner = {"paper": "🟢 PAPER MODE (simulated money, real public prices)",
          "testnet": "🟡 TESTNET/DEMO MODE", "live": "🔴 LIVE MODE - REAL MONEY"}[mode]
st.title("📈 Multi-Exchange Futures Bot")
st.subheader(banner)

STATE_LABEL = {"PAPER": "🟢 PAPER", "LIVE_CONNECTED": "🟢 LIVE CONNECTED", "TESTNET_CONNECTED": "🟡 TESTNET CONNECTED",
               "NOT_CONFIGURED": "⚪ NOT CONFIGURED", "ERROR": "🔴 ERROR"}
ids = list(EXCHANGES)
name = lambda e: EXCHANGES[e]["name"]  # noqa: E731

tab_trade, tab_pos, tab_bal, tab_fund, tab_orders = st.tabs(["⚡ Trade", "📊 Positions", "💰 Balances & Status", "📈 Funding", "🧾 Orders"])


def show_results(results):
    if not results:
        return
    df = pd.DataFrame([{"Exchange": name(r.exchange), "Action": r.action, "Status": r.status, "Filled": r.filled,
                        "Avg price": r.avg_price, "Order ID": r.order_id, "Details": r.message} for r in results])
    st.dataframe(df, use_container_width=True, hide_index=True)
    if all(r.ok for r in results):
        st.success("All orders VERIFIED by the exchange.")
    else:
        st.error("Some orders were NOT verified as successful. Read the Details column; check the exchange UI if UNVERIFIED.")


# ---------------- trade ----------------
with tab_trade:
    ready = [e for e in ids if mgr.is_ready(e)]
    selected = st.multiselect("Exchanges", ids, default=ready[:1], format_func=name)
    c1, c2 = st.columns(2)
    with c1:
        sym_pick = st.selectbox("Trading pair", DEFAULT_SYMBOLS + ["Custom..."])
        symbol = st.text_input("Custom symbol (CCXT format, e.g. PEPE/USDT:USDT)") if sym_pick == "Custom..." else sym_pick
        leverage = st.slider("Leverage", 1, settings.max_leverage, 3)
        margin_mode = st.radio("Margin mode", ["isolated", "cross"], horizontal=True)
    with c2:
        order_type = st.radio("Order type", ["market", "limit"], horizontal=True)
        price = st.number_input("Limit price", min_value=0.0, value=0.0, format="%.6f") if order_type == "limit" else None
        sl = st.number_input("Stop loss price (0 = off)", min_value=0.0, value=0.0, format="%.6f")
        tp = st.number_input("Take profit price (0 = off)", min_value=0.0, value=0.0, format="%.6f")
    st.markdown("**USDT margin per exchange** (independent sizes; position notional = margin x leverage)")
    amounts = {}
    cols = st.columns(max(len(selected), 1))
    for col, e in zip(cols, selected):
        amounts[e] = col.number_input(name(e), min_value=0.0, value=10.0, key=f"amt_{e}")
    st.caption("Orders go out as parallel requests, not at one exact instant; fills can differ by exchange.")

    b = st.columns(5)
    action = None
    if b[0].button("🟢 OPEN LONG", use_container_width=True): action = "OPEN_LONG"
    if b[1].button("🔴 OPEN SHORT", use_container_width=True): action = "OPEN_SHORT"
    if b[2].button("CLOSE LONG", use_container_width=True): action = "CLOSE_LONG"
    if b[3].button("CLOSE SHORT", use_container_width=True): action = "CLOSE_SHORT"
    if b[4].button("CLOSE ALL POSITIONS", use_container_width=True): action = "CLOSE_ALL"

    if action:
        if not selected:
            st.warning("Select at least one exchange.")
        elif action == "CLOSE_ALL":
            st.session_state.last_results = pm.close_all(executor, selected)
        elif not symbol:
            st.warning("Enter a symbol.")
        else:
            req = OrderRequest(action, symbol, amounts={e: a for e, a in amounts.items() if a > 0}, exchanges=selected,
                               leverage=leverage, margin_mode=margin_mode, order_type=order_type, price=price or None,
                               stop_loss=sl or None, take_profit=tp or None)
            with st.spinner("Submitting and verifying with the exchange(s)..."):
                st.session_state.last_results = executor.execute(req)
        mgr._cache.clear()
    show_results(st.session_state.get("last_results"))


# ---------------- dashboard tabs (auto refresh) ----------------
def _balance_df(snap):
    rows = []
    for e in ids:
        b = snap[e]["balance"]
        rows.append({"Exchange": name(e), "Total USDT": b["total"] if b else None, "Available USDT": b["free"] if b else None,
                     "In use": b["used"] if b else None, "Note": snap[e]["error"] or ""})
    return pd.DataFrame(rows)


def dashboard():
    snap = mgr.snapshot()
    bal = _balance_df(snap)
    m = st.columns(3)
    m[0].metric("Total wallet balance (USDT)", f"{bal['Total USDT'].sum():,.2f}")
    m[1].metric("Available USDT", f"{bal['Available USDT'].sum():,.2f}")
    m[2].metric("Realized PnL today (bot-recorded)", f"{db.realized_today(mode):,.2f}")
    return snap, bal


with tab_pos:
    auto = st.toggle("Auto-refresh every 10s", value=False)

    def positions_view():
        snap, _ = dashboard()
        pos = pm.all_positions()
        if not pos:
            st.info("No open positions.")
            return
        df = pd.DataFrame(pos).rename(columns={
            "exchange": "Exchange", "symbol": "Symbol", "side": "Side", "contracts": "Contracts", "size_base": "Size (base)",
            "entry": "Entry", "mark": "Mark", "leverage": "Lev", "upnl": "Unrealized PnL", "rpnl": "Realized PnL (exch.)",
            "liq": "Liquidation", "margin_mode": "Margin"})
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption(f"Unrealized PnL total: {df['Unrealized PnL'].sum():,.2f} USDT")
        if mode == "paper":
            st.caption("Paper liquidation prices are rough estimates.")
        for i, p in enumerate(pos):
            cc = st.columns([4, 1])
            cc[0].write(f"{name(p['exchange'])} - {p['symbol']} {p['side']} x{p['contracts']}")
            if cc[1].button("Close", key=f"close_{i}_{p['exchange']}_{p['symbol']}_{p['side']}"):
                st.session_state.last_results = [executor.close_position(p["exchange"], p["symbol"], p["side"])]
                mgr._cache.clear()
                st.rerun()

    if auto and hasattr(st, "fragment"):
        st.fragment(run_every=10)(positions_view)()
    else:
        if st.button("Refresh"):
            mgr.snapshot(force=True)
        positions_view()

with tab_bal:
    snap, bal = dashboard()
    stat = pd.DataFrame([{"Exchange": name(e), "Status": STATE_LABEL.get(mgr.status.get(e, {}).get("state"), "?"),
                          "Details": mgr.status.get(e, {}).get("message", "")} for e in ids])
    st.dataframe(stat, use_container_width=True, hide_index=True)
    st.dataframe(bal, use_container_width=True, hide_index=True)
    rc = st.columns(5)
    for i, e in enumerate(ids):
        if rc[i % 5].button(f"Reconnect {EXCHANGES[e]['name'].split()[0]}", key=f"rc_{e}"):
            mgr.reconnect(e)
            st.rerun()
    if mode != "paper":
        st.caption("'LIVE CONNECTED' means an authenticated balance request just succeeded on that exchange.")

with tab_fund:
    sym = st.selectbox("Symbol", DEFAULT_SYMBOLS, key="fund_sym")
    if st.button("Load funding rates"):
        rows = []
        for e in ids:
            try:
                f = mgr.get_ready_adapter(e).fetch_funding_rate(sym)
                rows.append({"Exchange": name(e), "Funding rate": f["rate"],
                             "Next funding": pd.to_datetime(f["next"], unit="ms") if f["next"] else None})
            except Exception as ex:
                rows.append({"Exchange": name(e), "Funding rate": None, "Next funding": None, "Note": str(ex)[:120]})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

with tab_orders:
    rows = db.recent_orders(200)
    if rows:
        df = pd.DataFrame(rows)
        df["ts"] = pd.to_datetime(df["ts"], unit="s")
        st.dataframe(df[["ts", "mode", "exchange", "symbol", "action", "order_type", "amount", "usdt", "leverage",
                         "status", "verified", "filled", "avg_price", "realized_pnl", "exchange_order_id", "message"]],
                     use_container_width=True, hide_index=True)
    else:
        st.info("No orders yet.")
