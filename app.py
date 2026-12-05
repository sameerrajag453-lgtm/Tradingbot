"""Streamlit dashboard (Demo 2 look): paper + live setup, instant and timed orders."""
from __future__ import annotations

import hmac
import json
import time
from dataclasses import asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from config import DEFAULT_SYMBOLS, EXCHANGES, Settings, credentials, get_secret, has_credentials
from database import Database
from exchanges import ADAPTERS
from market_data import PublicMarketData
from order_executor import OrderRequest
from position_manager import PositionManager
from risk_manager import RiskManager
from runtime import Runtime
from scheduler import Scheduler

st.set_page_config(page_title="Futures Bot", page_icon="📈", layout="wide")
st.markdown("""<style>
.block-container{padding:3.6rem 1rem 120px;max-width:760px}
section[data-testid=stSidebar]{background:#fff;border-right:1px solid #e3e7ed}
.hero{margin:10px 0 14px;padding:18px;border-radius:18px;background:#1d4ed8;color:#fff}
.hero small{font-size:13px}.hero b{display:block;font-size:34px;margin:4px 0}
.k{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:6px 0 14px}
.kc{background:#fff;border:1px solid #e3e7ed;border-radius:14px;padding:14px}
.kc small{color:#5b6776;font-size:12px}.kc b{display:block;font-size:20px;margin-top:4px}
.chips{display:flex;gap:8px;overflow-x:auto;padding-bottom:6px;margin-bottom:6px}
.chip{flex:none;background:#fff;border:1px solid #e3e7ed;border-radius:999px;padding:8px 12px;font-size:12px}
.chip i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
.nx{border:1px solid #bfd3ff;background:#eef4ff;border-radius:14px;padding:14px;margin:4px 0 12px}
.nx b{font-size:20px}.nx small{display:block;color:#3b4756;margin-top:4px}
.pc{border:1px solid #e3e7ed;background:#fff;border-radius:14px;padding:14px;margin-bottom:10px;display:flex;justify-content:space-between;gap:8px}
.pc small{display:block;color:#5b6776;margin-top:3px}.pc b{font-size:15px}
.up{color:#15803d}.dn{color:#b91c1c}
.badge{display:inline-block;padding:6px 14px;border-radius:999px;font-weight:600;font-size:13px}
.paper{background:#dcfce7;color:#166534}.test{background:#fef9c3;color:#854d0e}.live{background:#fee2e2;color:#991b1b}
.stButton>button{border-radius:12px;min-height:48px;font-weight:600}
.st-key-bottomnav{position:fixed;left:0;right:0;bottom:0;z-index:999;background:#fff;border-top:1px solid #e3e7ed;padding:8px 10px 14px}
.st-key-bottomnav,.st-key-bottomnav>div,.st-key-bottomnav>div>div,.st-key-bottomnav [data-testid=stElementContainer],.st-key-bottomnav [data-testid=stButtonGroup],.st-key-bottomnav [data-testid=stButtonGroup]>div{width:100%!important;max-width:100%!important}
.st-key-bottomnav [data-testid=stButtonGroup],.st-key-bottomnav [data-testid=stButtonGroup]>div,.st-key-bottomnav div[data-baseweb=button-group]{display:flex!important;flex-wrap:nowrap!important}
.st-key-bottomnav button{flex:1 1 0!important;min-width:0!important;padding:0 1px!important;min-height:48px}
.st-key-bottomnav button p,.st-key-bottomnav button div{font-size:12px!important;white-space:nowrap!important;overflow:visible!important;text-overflow:clip!important}
</style>""", unsafe_allow_html=True)

settings = Settings.load()


@st.cache_resource
def get_db(path: str) -> Database:
    return Database(path)


db = get_db(settings.db_path)


@st.cache_resource
def get_md() -> PublicMarketData:
    return PublicMarketData(cache_s=2.5)


@st.cache_resource
def get_runtime():
    rt = Runtime(settings, db)
    sched = Scheduler(db, rt.executor)
    sched.start()
    return rt, sched


rt, sched = get_runtime()
sched.start()  # no-op if already running

# ---------------- access gate ----------------
APP_PASSWORD = get_secret("APP_PASSWORD")
if APP_PASSWORD and not st.session_state.get("authed"):
    st.title("🔒 Futures Bot")
    pw = st.text_input("App password", type="password")
    if pw and hmac.compare_digest(pw, APP_PASSWORD):
        st.session_state.authed = True
        st.rerun()
    st.stop()

# ---------------- sidebar ----------------
st.sidebar.title("📈 Futures Bot")
with st.container(key="bottomnav"):
    nav = st.segmented_control("Navigation", ["Home", "Markets", "Trade", "Positions", "More"], default="Home",
                               label_visibility="collapsed", key="nav") or "Home"
if nav == "More":
    page = st.selectbox("More", ["Scheduled orders", "Orders", "Funding", "Setup"], label_visibility="collapsed")
else:
    page = {"Home": "Overview"}.get(nav, nav)
st.sidebar.divider()
choice = st.sidebar.radio("Mode", ["Paper (default)", "Testnet/Demo", "LIVE"])
mode = {"Paper (default)": "paper", "Testnet/Demo": "testnet", "LIVE": "live"}[choice]
if mode == "live":
    if not APP_PASSWORD:
        st.sidebar.error("LIVE needs APP_PASSWORD set (Variables/Secrets).")
        mode = "paper"
    else:
        st.sidebar.warning("LIVE = real money. Keys must have withdrawals disabled.")
        if st.sidebar.text_input("Type ENABLE LIVE to confirm") != "ENABLE LIVE":
            st.sidebar.info("LIVE not enabled - running Paper.")
            mode = "paper"

with st.spinner(f"Connecting ({mode})..."):
    mgr = rt.manager(mode)
risk = RiskManager(settings, db, mode)
executor = rt.executor(mode)
pm = PositionManager(mgr)

if risk.kill_switch_active():
    st.sidebar.error("🛑 KILL SWITCH ACTIVE")
    if st.sidebar.button("Deactivate kill switch"):
        risk.set_kill_switch(False)
        st.rerun()
elif st.sidebar.button("🛑 Activate kill switch", type="primary"):
    risk.set_kill_switch(True)
    st.rerun()
if st.sidebar.button("🛑 Kill switch + close all"):
    risk.set_kill_switch(True)
    st.session_state.last_results = pm.close_all(executor)
    st.rerun()

ids = list(EXCHANGES)
name = lambda e: EXCHANGES[e]["name"]  # noqa: E731
STATE = {"PAPER": ("#16a34a", "PAPER"), "LIVE_CONNECTED": ("#16a34a", "LIVE CONNECTED"),
         "TESTNET_CONNECTED": ("#ca8a04", "TESTNET"), "NOT_CONFIGURED": ("#94a3b8", "NOT CONFIGURED"), "ERROR": ("#dc2626", "ERROR")}
TZS = ["Asia/Karachi", "UTC", "Asia/Dubai", "Asia/Kolkata", "Asia/Riyadh", "Europe/London", "America/New_York", "Asia/Singapore"]


def mode_badge():
    cls, txt = {"paper": ("paper", "PAPER MODE - simulated money"), "testnet": ("test", "TESTNET / DEMO"),
                "live": ("live", "LIVE - REAL MONEY")}[mode]
    st.markdown(f'<span class="badge {cls}">{txt}</span>', unsafe_allow_html=True)


def kpis(items):
    st.markdown('<div class="k">' + "".join(f'<div class="kc"><small>{a}</small><b>{b}</b></div>' for a, b in items) + "</div>",
                unsafe_allow_html=True)


def chips():
    out = ""
    for e in ids:
        col, lab = STATE.get(mgr.status.get(e, {}).get("state"), ("#94a3b8", "?"))
        out += f'<span class="chip"><i style="background:{col}"></i>{name(e)} - {lab}</span>'
    st.markdown(f'<div class="chips">{out}</div>', unsafe_allow_html=True)


def pos_df(pos):
    return pd.DataFrame(pos).rename(columns={
        "exchange": "Exchange", "symbol": "Symbol", "side": "Side", "contracts": "Contracts", "size_base": "Size (base)",
        "entry": "Entry", "mark": "Mark", "leverage": "Lev", "upnl": "Unrealized PnL", "rpnl": "Realized PnL (exch.)",
        "liq": "Liquidation", "margin_mode": "Margin"})


def show_results(results):
    if not results:
        return
    st.dataframe(pd.DataFrame([{"Exchange": name(r.exchange), "Action": r.action, "Status": r.status, "Filled": r.filled,
                                "Avg price": r.avg_price, "Order ID": r.order_id, "Details": r.message} for r in results]),
                 use_container_width=True, hide_index=True)
    if all(r.ok for r in results):
        st.success("All orders VERIFIED by the exchange.")
    else:
        st.error("Some orders were NOT verified as successful - read Details; check the exchange if UNVERIFIED.")


def totals():
    snap = mgr.snapshot()
    tot = sum(d["balance"]["total"] for d in snap.values() if d["balance"])
    free = sum(d["balance"]["free"] for d in snap.values() if d["balance"])
    upnl = sum(p["upnl"] for d in snap.values() for p in d["positions"])
    return snap, tot, free, upnl


# ================= pages =================
if page == "Overview":
    mode_badge()
    snap, tot, free, upnl = totals()
    st.markdown(f'<div class="hero"><small>Total balance (USDT)</small><b>{tot:,.2f}</b>'
                f'<small>Available {free:,.2f} · Unrealized {upnl:+,.2f} · Realized today {db.realized_today(mode):+,.2f}</small></div>',
                unsafe_allow_html=True)
    chips()
    st.subheader("Next timed order")
    nxt = db.query("SELECT * FROM scheduled_orders WHERE status='PENDING' ORDER BY fire_at LIMIT 1")
    if nxt:
        fa = datetime.fromtimestamp(nxt[0]["fire_at"], ZoneInfo("Asia/Karachi"))
        st.markdown(f'<div class="nx"><b>{fa:%H:%M:%S}</b><small>{fa:%Y-%m-%d} PKT · {nxt[0]["summary"]} · {nxt[0]["mode"]}</small></div>',
                    unsafe_allow_html=True)
    else:
        st.caption("Nothing scheduled.")
    st.subheader("Open positions")
    pos = pm.all_positions()
    if pos:
        for p in pos:
            c1 = "up" if p["side"] == "long" else "dn"
            c2 = "up" if p["upnl"] >= 0 else "dn"
            st.markdown(f'<div class="pc"><div><b>{p["symbol"]} <span class="{c1}">{p["side"].title()} {p["leverage"]}x</span></b>'
                        f'<small>{name(p["exchange"])} · entry {p["entry"]:,.6g} · mark {p["mark"]:,.6g}</small></div>'
                        f'<b class="{c2}">{p["upnl"]:+,.2f}</b></div>', unsafe_allow_html=True)
    else:
        st.info("No open positions.")
    with st.expander("Exchange balances"):
        st.dataframe(pd.DataFrame([{"Exchange": name(e), "Total": d["balance"]["total"] if d["balance"] else None,
                                    "Available": d["balance"]["free"] if d["balance"] else None, "Note": d["error"] or ""}
                                   for e, d in snap.items()]), use_container_width=True, hide_index=True)
    if st.button("Refresh"):
        mgr.snapshot(force=True)
        st.rerun()

elif page == "Trade":
    st.title("Trade")
    mode_badge()
    ready = [e for e in ids if mgr.is_ready(e)]
    selected = st.multiselect("Exchanges", ids, default=ready[:1], format_func=name)
    c1, c2 = st.columns(2)
    with c1:
        sp = st.selectbox("Trading pair", DEFAULT_SYMBOLS + ["Custom..."])
        symbol = st.text_input("Custom symbol (e.g. PEPE/USDT:USDT)") if sp == "Custom..." else sp
        max_lev = int(risk.lim("max_leverage"))
        leverage = st.slider("Leverage", 1, max_lev, min(3, max_lev))
        margin_mode = st.radio("Margin mode", ["isolated", "cross"], horizontal=True)
    with c2:
        order_type = st.radio("Order type", ["market", "limit"], horizontal=True)
        price = st.number_input("Limit price", min_value=0.0, value=0.0, format="%.6f") if order_type == "limit" else None
        sl = st.number_input("Stop loss price (0 = off)", min_value=0.0, value=0.0, format="%.6f")
        tp = st.number_input("Take profit price (0 = off)", min_value=0.0, value=0.0, format="%.6f")

    st.markdown("**Execution time**")
    when = st.radio("When", ["Now", "At a set time"], horizontal=True, label_visibility="collapsed")
    fire_at, fire_ok = None, True
    if when == "At a set time":
        tzname = st.selectbox("Timezone", TZS)
        tz = ZoneInfo(tzname)
        now = datetime.now(tz)
        t1, t2 = st.columns(2)
        d = t1.date_input("Date", value=now.date())
        ts = t2.text_input("Time HH:MM:SS (24-hour)", value=(now + timedelta(minutes=2)).strftime("%H:%M:%S"), key="sched_time")
        try:
            hh, mm, ss = (int(x) for x in ts.strip().split(":"))
            dt = datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=tz)
            fire_at = dt.timestamp()
            left = fire_at - time.time()
            if left < 5:
                fire_ok = False
                st.error("That time is already past (or less than 5 seconds away).")
            else:
                st.info(f"Fires at **{dt:%Y-%m-%d %H:%M:%S %Z}**, in {timedelta(seconds=int(left))}. Server time now: {now:%H:%M:%S}.")
        except Exception:
            fire_ok = False
            st.error("Time must look like 11:30:14")
        st.caption("Needs the app to be running at that time (Railway/VPS: yes; sleeping hosts: no). Price, balance and risk checks "
                   "run ~10 s early; the order is sent at the target second. Real fill time still depends on network and exchange.")

    st.markdown("**USDT margin per exchange** (notional = margin x leverage)")
    amounts = {}
    cols = st.columns(max(len(selected), 1))
    for col, e in zip(cols, selected):
        amounts[e] = col.number_input(name(e), min_value=0.0, value=10.0, key=f"amt_{e}")

    pre = "Schedule " if when == "At a set time" else ""
    b = st.columns(5)
    action = None
    if b[0].button(f"{pre}OPEN LONG", use_container_width=True): action = "OPEN_LONG"
    if b[1].button(f"{pre}OPEN SHORT", use_container_width=True): action = "OPEN_SHORT"
    if b[2].button(f"{pre}CLOSE LONG", use_container_width=True): action = "CLOSE_LONG"
    if b[3].button(f"{pre}CLOSE SHORT", use_container_width=True): action = "CLOSE_SHORT"
    if b[4].button("CLOSE ALL (now)", use_container_width=True): action = "CLOSE_ALL"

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
            if when == "At a set time":
                if not fire_ok:
                    st.warning("Fix the time first.")
                else:
                    summ = f"{action} {symbol} on {', '.join(selected)} ({order_type})"
                    sid = db.add_schedule(mode, fire_at, json.dumps(asdict(req)), summ)
                    st.success(f"Scheduled #{sid} ({mode} mode): {summ}. See 'Scheduled orders'. Full risk checks run again at fire time.")
            else:
                with st.spinner("Submitting and verifying with the exchange(s)..."):
                    st.session_state.last_results = executor.execute(req)
        mgr._cache.clear()
    if when == "Now":
        show_results(st.session_state.get("last_results"))

elif page == "Scheduled orders":
    st.title("Scheduled orders")
    mode_badge()
    st.write("Scheduler:", "🟢 running" if sched.alive else "🔴 not running (reload the page)")
    jobs = db.list_schedules()
    if not jobs:
        st.info("No scheduled orders yet. Use Trade > Execution time > At a set time.")
    for j in jobs:
        fa = datetime.fromtimestamp(j["fire_at"], ZoneInfo("Asia/Karachi"))
        extra = ""
        try:
            res = json.loads(j["result"] or "[]")
            lat = [(r["submitted_at"] - j["fire_at"]) * 1000 for r in res
                   if r.get("submitted_at") and r.get("status") in ("VERIFIED_FILLED", "VERIFIED_OPEN", "PARTIAL")]
            extra = f" - sent {min(lat):.0f} to {max(lat):.0f} ms after target" if lat else ""
        except Exception:
            res = []
        c = st.columns([5, 1])
        c[0].markdown(f"**#{j['id']}** {fa:%Y-%m-%d %H:%M:%S} PKT - `{j['mode']}` - {j['summary']} - **{j['status']}**{extra}")
        if j["status"] == "PENDING" and c[1].button("Cancel", key=f"cx{j['id']}"):
            db.cancel_schedule(j["id"])
            st.rerun()
        for r in res:  # always show the reason in plain text (not hidden in a wide table)
            if r.get("message"):
                st.caption(f"{EXCHANGES.get(r.get('exchange'), {}).get('name', r.get('exchange', ''))}: {r.get('status', '')} - {r['message']}")
        if res:
            with st.expander("Result"):
                st.dataframe(pd.DataFrame(res), use_container_width=True, hide_index=True)

elif page == "Markets":
    st.title("Live prices")
    st.caption("Prices are polled every 3 seconds (not tick-by-tick). The Long/Short buttons here open PAPER trades only - never real orders.")
    m1, m2, m3 = st.columns(3)
    src = m1.selectbox("Price source", ids, index=ids.index("okx"), format_func=name)
    amt = m2.number_input("USDT margin", min_value=1.0, value=10.0)
    lev = m3.slider("Leverage", 1, int(risk.lim("max_leverage")), 3)
    syms = st.multiselect("Pairs", DEFAULT_SYMBOLS, default=DEFAULT_SYMBOLS[:5])
    paper_exec = rt.executor("paper")
    md = get_md()

    def prices_view():
        px = md.prices(src, syms) if syms else {}
        base = st.session_state.setdefault("px_base", {})
        for sym in syms:
            p = px.get(sym)
            if p is None:
                st.warning(f"{sym}: price unavailable right now")
                continue
            b0 = base.setdefault(sym, p)
            chg = (p / b0 - 1) * 100
            st.markdown(f'<div class="pc"><div><b>{sym}</b><small>since you opened this page</small></div>'
                        f'<div style="text-align:right"><b>{p:,.6g}</b><small class="{"up" if chg >= 0 else "dn"}">{chg:+.2f}%</small></div></div>',
                        unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            act = "OPEN_LONG" if c1.button("Paper LONG", key=f"ml_{sym}", use_container_width=True) else \
                  "OPEN_SHORT" if c2.button("Paper SHORT", key=f"ms_{sym}", use_container_width=True) else None
            if act:
                for r in paper_exec.execute(OrderRequest(act, sym, amounts={src: amt}, leverage=lev)):
                    if r.ok:
                        st.success(f"Paper {act.replace('_', ' ')} on {name(src)} verified - {r.message}")
                    else:
                        st.error(f"{r.status}: {r.message}")
        st.caption(f"Updated {datetime.now(ZoneInfo('Asia/Karachi')):%H:%M:%S} PKT")

    if hasattr(st, "fragment"):
        st.fragment(run_every=3)(prices_view)()
    else:
        st.button("Refresh prices")
        prices_view()

elif page == "Positions":
    st.title("Positions")
    mode_badge()
    auto = st.toggle("Auto-refresh every 10s")

    def view():
        _, tot, free, upnl = totals()
        kpis([("Total (USDT)", f"{tot:,.2f}"), ("Available", f"{free:,.2f}"), ("Unrealized PnL", f"{upnl:+,.2f}"),
              ("Realized today", f"{db.realized_today(mode):+,.2f}")])
        pos = pm.all_positions()
        if not pos:
            st.info("No open positions.")
            return
        st.dataframe(pos_df(pos), use_container_width=True, hide_index=True)
        for i, p in enumerate(pos):
            c = st.columns([4, 1])
            c[0].write(f"{name(p['exchange'])} - {p['symbol']} {p['side']} x{p['contracts']}")
            if c[1].button("Close", key=f"cl{i}{p['exchange']}{p['symbol']}{p['side']}"):
                st.session_state.last_results = [executor.close_position(p["exchange"], p["symbol"], p["side"])]
                mgr._cache.clear()
                st.rerun()

    if auto and hasattr(st, "fragment"):
        st.fragment(run_every=10)(view)()
    else:
        view()
    show_results(st.session_state.get("last_results"))

elif page == "Funding":
    st.title("Funding rates")
    sym = st.selectbox("Symbol", DEFAULT_SYMBOLS)
    if st.button("Load funding rates"):
        rows = []
        for e in ids:
            try:
                f = mgr.get_ready_adapter(e).fetch_funding_rate(sym)
                rows.append({"Exchange": name(e), "Funding rate": f["rate"],
                             "Next funding": pd.to_datetime(f["next"], unit="ms") if f["next"] else None})
            except Exception as ex:
                rows.append({"Exchange": name(e), "Funding rate": None, "Note": str(ex)[:120]})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

elif page == "Orders":
    st.title("Order history")
    rows = db.recent_orders(200)
    if rows:
        df = pd.DataFrame(rows)
        df["ts"] = pd.to_datetime(df["ts"], unit="s")
        st.dataframe(df[["ts", "mode", "exchange", "symbol", "action", "order_type", "amount", "usdt", "leverage", "status",
                         "verified", "filled", "avg_price", "realized_pnl", "exchange_order_id", "message"]],
                     use_container_width=True, hide_index=True)
    else:
        st.info("No orders yet.")

else:  # Setup
    st.title("Setup")
    t_paper, t_live, t_risk, t_tg = st.tabs(["🟢 Paper", "🔴 Live", "🛡 Risk", "✈️ Telegram"])
    with t_paper:
        st.write("Paper mode uses **real public prices** and a **simulated account** per exchange (fees "
                 f"{settings.paper_fee_rate * 100:.2f}%). No API keys needed. It is the default mode.")
        bal0 = st.number_input("Starting balance per exchange (USDT)", min_value=10.0, value=float(settings.paper_start_balance), step=100.0)
        which = st.multiselect("Reset these paper accounts", ids, default=ids, format_func=name)
        ok = st.checkbox("I understand this deletes their paper positions and paper orders")
        if st.button("Reset paper accounts", disabled=not ok):
            db.reset_paper(bal0, which)
            mgr._cache.clear()
            st.success("Paper accounts reset.")
    with t_live:
        st.write("1) Add keys as **Variables (Railway) / Secrets (Streamlit)** - the app never stores keys. "
                 "2) Keys must be **trade-only, withdrawals OFF**, IP-whitelisted if possible. "
                 "3) Test below. 4) Set `APP_PASSWORD`. 5) Pick LIVE in the sidebar and type `ENABLE LIVE`.")
        rows = []
        for e in ids:
            pre = e.upper()
            need_pp = EXCHANGES[e]["passphrase"]
            rows.append({"Exchange": name(e), f"API key": "✅" if get_secret(f"{pre}_API_KEY") else "❌",
                         "Secret": "✅" if get_secret(f"{pre}_API_SECRET") else "❌",
                         "Passphrase": ("✅" if get_secret(f"{pre}_API_PASSPHRASE") else "❌") if need_pp else "n/a",
                         "Testnet keys": "✅" if has_credentials(e, True) else "-", "Variable names": f"{pre}_API_KEY / _API_SECRET" + ("/ _API_PASSPHRASE" if need_pp else "")})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        ex_t = st.selectbox("Test a live connection", [e for e in ids if has_credentials(e)] or ["(no keys set)"], format_func=lambda e: name(e) if e in EXCHANGES else e)
        if ex_t in EXCHANGES and st.button("Test connection (authenticated balance call)"):
            try:
                okc, msg = ADAPTERS[ex_t](ex_t, **credentials(ex_t)).test_connection()
                if okc:
                    st.success(msg)
                else:
                    st.error(msg)
            except Exception as e:
                st.error(str(e))
        st.warning("The bot cannot read an API key's withdrawal permission. Check it on the exchange.")
    with t_risk:
        st.write("Limits apply to every mode and to scheduled orders. Saved in the database; they override environment defaults.")
        a = st.number_input("Max order size (USDT margin, per exchange)", min_value=1.0, value=float(risk.lim("max_order_usdt")))
        b2 = st.number_input("Max daily loss (USDT)", min_value=1.0, value=float(risk.lim("max_daily_loss_usdt")))
        c3 = st.number_input("Max leverage", min_value=1, max_value=125, value=int(risk.lim("max_leverage")))
        if st.button("Save limits"):
            db.kv_set("limit_max_order_usdt", str(a)); db.kv_set("limit_max_daily_loss_usdt", str(b2)); db.kv_set("limit_max_leverage", str(c3))
            st.success("Saved.")
    with t_tg:
        tn = rt.notifier
        st.write("Alerts: " + ("✅ configured" if tn.enabled else "❌ not configured") +
                 f" (token {'✅' if tn.token else '❌'}, chat id {'✅' if tn.chat_id else '❌'})")
        st.write("1) In Telegram open **@BotFather** > /newbot > copy the token. 2) Send any message to your new bot. "
                 "3) Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat` > `id`. "
                 "4) Add Variables/Secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, redeploy.")
        a1 = st.checkbox("Alert on PAPER trades", value=db.kv_get("tg_paper", "1") == "1")
        a2 = st.checkbox("Alert on LIVE / testnet trades (also order problems)", value=db.kv_get("tg_live", "1") == "1")
        if st.button("Save alert settings"):
            db.kv_set("tg_paper", "1" if a1 else "0"); db.kv_set("tg_live", "1" if a2 else "0")
            st.success("Saved.")
        if st.button("Send test message"):
            okt, msg = tn.send("✅ Futures Bot test alert", blocking=True)
            if okt:
                st.success("Sent - check Telegram.")
            else:
                st.error(msg)
        st.caption("Alerts fire when an order is confirmed by the exchange (open or close), including timed orders. Never share the token.")
