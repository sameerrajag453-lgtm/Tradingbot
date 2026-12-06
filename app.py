"""Streamlit dashboard - exchange style (black + white). Paper by default; timed orders, timed close, pending-order cancel."""
from __future__ import annotations

import hmac
import json
import time
from dataclasses import asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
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

st.set_page_config(page_title="Futures Bot", page_icon="📈", layout="centered")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html,body,[class*="st-"],button,input,select,textarea{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif!important;font-variant-numeric:tabular-nums}
.block-container{padding:3.4rem .8rem 160px;max-width:560px}
section[data-testid=stSidebar]{background:#0d0d0d}
.hero{padding:4px 0 10px}.hero small{color:#8f8f8f;font-size:13px}.hero b{display:block;font-size:32px;font-weight:700;letter-spacing:-.02em;margin:2px 0}
.pc{background:#141414;border-radius:12px;padding:12px;margin-bottom:6px}.pc .r{display:flex;justify-content:space-between;gap:8px}
.pc small{display:block;color:#8f8f8f;font-size:12px;margin-top:2px}
.up{color:#25d07d}.dn{color:#ff5c6a}
.pill{display:inline-block;min-width:68px;text-align:center;border-radius:6px;padding:7px 8px;font-weight:700;font-size:13px;color:#000}.pill.u{background:#25d07d}.pill.d{background:#ff5c6a}
.bk{font-size:11px}.bk div{display:flex;justify-content:space-between;padding:3px 0}.bk .a span:first-child{color:#ff5c6a}.bk .b span:first-child{color:#25d07d}.bk span:last-child{color:#8f8f8f}.mid{font-size:16px;font-weight:700;padding:5px 0}
.stButton>button{border-radius:8px;min-height:46px;font-weight:600;background:#1c1c1c;color:#fff;border:0}
.st-key-cta_long button,.st-key-act_long button{background:#25d07d!important;color:#000!important;font-weight:700}
.st-key-cta_short button,.st-key-act_short button{background:#ff5c6a!important;color:#000!important;font-weight:700}
.st-key-bottomnav{position:fixed;left:0;right:0;bottom:0;z-index:999;background:#000;border-top:1px solid #262626;padding:6px 8px 12px}
.st-key-bottomnav,.st-key-bottomnav>div,.st-key-bottomnav [data-testid=stElementContainer],.st-key-bottomnav [data-testid=stButtonGroup],.st-key-bottomnav [data-testid=stButtonGroup]>div{width:100%!important;max-width:100%!important}
.st-key-bottomnav [data-testid=stButtonGroup],.st-key-bottomnav [data-testid=stButtonGroup]>div,.st-key-bottomnav div[data-baseweb=button-group]{display:flex!important;flex-wrap:nowrap!important}
.st-key-bottomnav button{flex:1 1 0!important;min-width:0!important;padding:0 1px!important;min-height:46px}
.st-key-bottomnav button p,.st-key-bottomnav button div{font-size:12px!important;white-space:nowrap!important;overflow:visible!important;text-overflow:clip!important}
.st-key-actionbar{position:fixed;left:0;right:0;bottom:66px;z-index:998;background:#000;border-top:1px solid #262626;padding:8px 12px}
.st-key-tradegrid [data-testid=stHorizontalBlock],.st-key-actionbar [data-testid=stHorizontalBlock]{flex-direction:row!important;flex-wrap:nowrap!important;gap:.6rem!important}
.st-key-tradegrid [data-testid=stColumn],.st-key-actionbar [data-testid=stColumn],.st-key-tradegrid [data-testid=column],.st-key-actionbar [data-testid=column]{min-width:0!important;width:auto!important;flex:1 1 0!important}
.st-key-tradegrid [data-testid=stColumn]:first-child{flex:1.45 1 0!important}
</style>""", unsafe_allow_html=True)

settings = Settings.load()
ids = list(EXCHANGES)
name = lambda e: EXCHANGES[e]["name"]  # noqa: E731
TZS = ["Asia/Karachi", "UTC", "Asia/Dubai", "Asia/Kolkata", "Asia/Riyadh", "Europe/London", "America/New_York", "Asia/Singapore"]


@st.cache_resource
def get_db(path: str) -> Database:
    return Database(path)


@st.cache_resource
def get_md() -> PublicMarketData:
    return PublicMarketData(cache_s=2.5)


db = get_db(settings.db_path)


@st.cache_resource
def get_runtime():
    rt_ = Runtime(settings, db)
    sc = Scheduler(db, rt_.executor)
    sc.start()
    return rt_, sc


rt, sched = get_runtime()
sched.start()
md = get_md()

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
tzname = st.sidebar.selectbox("Timezone (for timed orders)", TZS)
TZ = ZoneInfo(tzname)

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
elif st.sidebar.button("🛑 Activate kill switch"):
    risk.set_kill_switch(True)
    st.rerun()
if st.sidebar.button("🛑 Kill switch + close all"):
    risk.set_kill_switch(True)
    st.session_state.last_results = pm.close_all(executor)
    st.rerun()

# ---------------- helpers ----------------
def goto(page: str, **kw):
    st.session_state["nav"] = page
    st.session_state.update(kw)


def pair_select(wkey: str) -> str:
    cur = st.session_state.setdefault("P_sym", DEFAULT_SYMBOLS[0])
    v = st.selectbox("Pair", DEFAULT_SYMBOLS, index=DEFAULT_SYMBOLS.index(cur) if cur in DEFAULT_SYMBOLS else 0,
                     key=wkey, label_visibility="collapsed")
    st.session_state["P_sym"] = v
    return v


def last_price(sym: str, src: str = "okx"):
    try:
        return md.price(src, sym)
    except Exception:
        return None


def parse_today(tstr: str):
    try:
        hh, mm, ss = (int(x) for x in tstr.strip().split(":"))
        d = datetime.now(TZ).replace(hour=hh, minute=mm, second=ss, microsecond=0)
    except Exception:
        st.error("Time must look like 11:30:14")
        return None
    if d.timestamp() - time.time() < 5:
        st.error("That time has already passed (or is under 5 seconds away).")
        return None
    return d


def schedule(fire_ts: float, payload: dict, summary: str):
    sid = db.add_schedule(mode, fire_ts, json.dumps(payload), summary)
    st.session_state["last_results"] = []
    st.success(f"Scheduled #{sid} ({mode}): {summary} at {datetime.fromtimestamp(fire_ts, TZ):%H:%M:%S}. See the Timed tab.")


def show_results(results):
    if not results:
        return
    for r in results:
        line = f"**{name(r.exchange) if r.exchange in EXCHANGES else r.exchange}** - {r.action.replace('_', ' ')} - {r.status}\n\n{r.message}"
        if r.ok:
            st.success(line)
        else:
            st.error(line)


def totals():
    snap = mgr.snapshot()
    tot = sum(d["balance"]["total"] for d in snap.values() if d["balance"])
    free = sum(d["balance"]["free"] for d in snap.values() if d["balance"])
    upnl = sum(p["upnl"] for d in snap.values() for p in d["positions"])
    return snap, tot, free, upnl


def mode_label():
    return {"paper": "PAPER - simulated money", "testnet": "TESTNET / DEMO", "live": "LIVE - REAL MONEY"}[mode]


def pos_html(p, pend=None):
    c1, c2 = ("up" if p["side"] == "long" else "dn"), ("up" if p["upnl"] >= 0 else "dn")
    liq = f' · liq {p["liq"]:,.6g}' if p.get("liq") else ""
    extra = f'<small style="color:#fff">Pending limit close @ {pend["price"]:,.6g}</small>' if pend else ""
    return (f'<div class="pc"><div class="r"><b>{p["symbol"]} <span class="{c1}">{p["side"].title()} {p["leverage"]}x</span></b>'
            f'<b class="{c2}">{p["upnl"]:+,.2f}</b></div><small>{name(p["exchange"])} · entry {p["entry"]:,.6g} · mark {p["mark"]:,.6g}{liq}</small>{extra}</div>')


def close_panel(p, k):
    st.markdown("**Close this position**")
    ot = st.segmented_control("Type", ["Market", "Limit"], default="Market", key=f"cot_{k}", label_visibility="collapsed") or "Market"
    price = None
    if ot == "Limit":
        mark = float(p["mark"] or p["entry"])
        price = st.number_input("Close price", value=round(mark * (1.003 if p["side"] == "long" else 0.997), 6), format="%.6f", key=f"cpr_{k}")
        st.caption("A limit close below/above the market fills at once; otherwise it waits (pending) until the price is reached.")
    when = st.segmented_control("When", ["Now", "At time"], default="Now", key=f"cwh_{k}", label_visibility="collapsed") or "Now"
    tstr = None
    if when == "At time":
        tstr = st.text_input("Time HH:MM:SS", value=(datetime.now(TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key=f"ctm_{k}")
    c1, c2 = st.columns(2)
    if c1.button("Schedule close" if when == "At time" else "Confirm close", key=f"cgo_{k}", use_container_width=True):
        pay = {"kind": "close", "exchange": p["exchange"], "symbol": p["symbol"], "side": p["side"],
               "order_type": ot.lower(), "price": price}
        if when == "Now":
            st.session_state["last_results"] = [executor.close_position(p["exchange"], p["symbol"], p["side"], ot.lower(), price)]
        else:
            d = parse_today(tstr)
            if not d:
                return
            schedule(d.timestamp(), pay, f"CLOSE {p['side'].upper()} {p['symbol']} on {name(p['exchange'])} ({ot.lower()}"
                                         f"{' @ ' + format(price, ',.6g') if price else ''})")
        st.session_state.pop("close_open", None)
        mgr._cache.clear()
        st.rerun()
    if c2.button("Back", key=f"cbk_{k}", use_container_width=True):
        st.session_state.pop("close_open", None)
        st.rerun()


def positions_view(force=False):
    pos = pm.all_positions(force=force)
    orders = pm.open_orders()
    if not pos:
        st.info("No open positions.")
        return
    for p in pos:
        k = f"{p['exchange']}_{p['symbol']}_{p['side']}".replace("/", "").replace(":", "")
        pend = next((o for o in orders if o["exchange"] == p["exchange"] and o["symbol"] == p["symbol"]
                     and o["reduce_only"] and not o["trigger"]), None)
        st.markdown(pos_html(p, pend), unsafe_allow_html=True)
        if st.session_state.get("close_open") == k:
            close_panel(p, k)
            continue
        c1, c2 = st.columns(2)
        if c1.button("Market close", key=f"mc_{k}", use_container_width=True):
            st.session_state["last_results"] = [executor.close_position(p["exchange"], p["symbol"], p["side"])]
            mgr._cache.clear()
            st.rerun()
        if c2.button("Close at time / limit", key=f"co_{k}", use_container_width=True):
            st.session_state["close_open"] = k
            st.rerun()
        if pend and st.button("Cancel pending close", key=f"cpc_{k}", use_container_width=True):
            st.session_state["last_results"] = [executor.cancel_order(pend["exchange"], pend["symbol"], pend["id"])]
            st.rerun()
    if st.button("Close ALL positions (market)", use_container_width=True, key="closeall"):
        st.session_state["last_results"] = pm.close_all(executor)
        st.rerun()


def orders_view():
    orders = pm.open_orders(force=False)
    errs = [f"{name(e)}: {d['orders_error']}" for e, d in mgr.snapshot().items() if d.get("orders_error")]
    if errs:
        st.caption("Could not list pending orders on: " + "; ".join(errs)[:200])
    if not orders:
        st.info("No pending orders.")
    for o in orders:
        k = f"{o['exchange']}_{o['id']}"
        tag = "SL/TP trigger" if o["trigger"] else ("limit close" if o["reduce_only"] else "limit entry")
        st.markdown(f'<div class="pc"><div class="r"><b>{o["symbol"]} {str(o["side"]).upper()} @ {o["price"] or "-"}</b><b>PENDING</b></div>'
                    f'<small>{name(o["exchange"])} · {tag} · amount {o["amount"]}</small></div>', unsafe_allow_html=True)
        if st.session_state.get("cancel_open") == k:
            tstr = st.text_input("Cancel at HH:MM:SS", value=(datetime.now(TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key=f"cat_{k}")
            c1, c2 = st.columns(2)
            if c1.button("Schedule cancel", key=f"cag_{k}", use_container_width=True):
                d = parse_today(tstr)
                if d:
                    schedule(d.timestamp(), {"kind": "cancel", "exchange": o["exchange"], "symbol": o["symbol"], "order_id": o["id"]},
                             f"CANCEL order {o['id']} {o['symbol']} on {name(o['exchange'])}")
                    st.session_state.pop("cancel_open", None)
                    st.rerun()
            if c2.button("Back", key=f"cab_{k}", use_container_width=True):
                st.session_state.pop("cancel_open", None)
                st.rerun()
            continue
        c1, c2 = st.columns(2)
        if c1.button("Cancel now", key=f"cn_{k}", use_container_width=True):
            st.session_state["last_results"] = [executor.cancel_order(o["exchange"], o["symbol"], o["id"])]
            st.rerun()
        if c2.button("Cancel at time", key=f"cc_{k}", use_container_width=True):
            st.session_state["cancel_open"] = k
            st.rerun()


def timed_view():
    st.write("Scheduler:", "🟢 running" if sched.alive else "🔴 not running (reload the page)")
    jobs = db.list_schedules()
    if not jobs:
        st.info("No timed orders yet.")
    for j in jobs:
        fa = datetime.fromtimestamp(j["fire_at"], TZ)
        res, extra = [], ""
        try:
            res = json.loads(j["result"] or "[]")
            lat = [(r["submitted_at"] - j["fire_at"]) * 1000 for r in res
                   if r.get("submitted_at") and r.get("status") in ("VERIFIED_FILLED", "VERIFIED_OPEN", "VERIFIED_CANCELED", "PARTIAL")]
            extra = f" · sent {min(lat):.0f}-{max(lat):.0f} ms after target" if lat else ""
        except Exception:
            pass
        cls = "up" if j["status"] == "DONE" else ("" if j["status"] in ("PENDING", "RUNNING") else "dn")
        st.markdown(f'<div class="pc"><div class="r"><b>{fa:%H:%M:%S}</b><b class="{cls}">{j["status"]}</b></div>'
                    f'<small>{fa:%Y-%m-%d} · {j["mode"]} · {j["summary"]}{extra}</small></div>', unsafe_allow_html=True)
        for r in res:
            if r.get("message"):
                st.caption(f"{r.get('status', '')}: {r['message']}")
        if j["status"] == "PENDING" and st.button("Cancel timed job", key=f"cx{j['id']}"):
            db.cancel_schedule(j["id"])
            st.rerun()


# ---------------- navigation (bottom bar) ----------------
NAV = ["Markets", "Chart", "Trade", "Positions", "Assets"]
with st.container(key="bottomnav"):
    nav = st.segmented_control("Navigation", NAV, default="Trade", key="nav", label_visibility="collapsed") or "Trade"
st.caption(mode_label())

# ================= pages =================
if nav == "Markets":
    st.subheader("Markets")
    src = st.selectbox("Price source", ids, index=ids.index("okx"), format_func=name, key="m_src")
    st.caption("Prices refresh every 3 s (polled, not streaming). Tap Trade to open the order screen.")

    @st.fragment(run_every=3)
    def markets_view():
        px = md.prices(src, DEFAULT_SYMBOLS)
        base = st.session_state.setdefault("px_base", {})
        for sym in DEFAULT_SYMBOLS:
            p = px.get(sym)
            if p is None:
                st.caption(f"{sym}: price unavailable")
                continue
            chg = (p / base.setdefault(sym, p) - 1) * 100
            a, b, c = st.columns([3, 2, 2])
            a.markdown(f"**{sym.split('/')[0]}**/USDT<br><span style='color:#8f8f8f;font-size:12px'>Perp</span>", unsafe_allow_html=True)
            b.markdown(f"**{p:,.6g}**")
            c.markdown(f'<span class="pill {"u" if chg >= 0 else "d"}">{chg:+.2f}%</span>', unsafe_allow_html=True)
            st.button("Trade", key=f"mt_{sym}", on_click=goto, args=("Trade",), kwargs={"P_sym": sym}, use_container_width=True)
    markets_view()

elif nav == "Chart":
    sym = pair_select("c_sym")
    a, b = st.columns(2)
    src = a.selectbox("Source", ids, index=ids.index("okx"), format_func=name, key="c_src", label_visibility="collapsed")
    tf = b.segmented_control("Timeframe", ["1m", "5m", "15m", "1h", "4h"], default="15m", key="c_tf", label_visibility="collapsed") or "15m"

    @st.fragment(run_every=5)
    def chart_view():
        rows, used = md.ohlcv(src, sym, tf, 80)
        if not rows:
            st.warning("Chart data unavailable right now (exchange blocked or offline). It will retry.")
            return
        df = pd.DataFrame(rows, columns=["t", "o", "h", "l", "c", "v"])
        df["t"] = pd.to_datetime(df["t"], unit="ms")
        chg = (df["c"].iloc[-1] / df["o"].iloc[0] - 1) * 100
        st.markdown(f'<div class="hero"><small>{sym} · {tf} · source {name(used) if used in EXCHANGES else used}</small>'
                    f'<b class="{"up" if chg >= 0 else "dn"}">{df["c"].iloc[-1]:,.6g}</b><small>{chg:+.2f}% over shown candles</small></div>', unsafe_allow_html=True)
        fig = go.Figure(go.Candlestick(x=df["t"], open=df["o"], high=df["h"], low=df["l"], close=df["c"],
                                       increasing_line_color="#25d07d", decreasing_line_color="#ff5c6a",
                                       increasing_fillcolor="#25d07d", decreasing_fillcolor="#ff5c6a"))
        fig.update_layout(height=340, margin=dict(l=0, r=0, t=6, b=0), paper_bgcolor="#000", plot_bgcolor="#000",
                          xaxis=dict(rangeslider=dict(visible=False), gridcolor="#1c1c1c"), yaxis=dict(gridcolor="#1c1c1c", side="right"),
                          font=dict(color="#8f8f8f"), showlegend=False)
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    chart_view()
    with st.container(key="actionbar"):
        x, y = st.columns(2)
        x.button("Long", key="act_long", use_container_width=True, on_click=goto, args=("Trade",), kwargs={"P_side": "Long"})
        y.button("Short", key="act_short", use_container_width=True, on_click=goto, args=("Trade",), kwargs={"P_side": "Short"})

elif nav == "Trade":
    sym = pair_select("t_sym")
    ready = [e for e in ids if mgr.is_ready(e)]
    selected = st.multiselect("Exchanges", ids, default=st.session_state.get("P_ex", ready[:1]), format_func=name, key="t_ex", label_visibility="collapsed",
                              placeholder="Choose exchanges")
    st.session_state["P_ex"] = selected
    mm = (st.segmented_control("Margin", ["isolated", "cross"], default="isolated", key="t_mm", label_visibility="collapsed") or "isolated")
    src = selected[0] if selected else "okx"
    last = last_price(sym, src)
    if last:
        st.markdown(f'<div class="hero"><b>{last:,.6g}</b><small>{sym} · last price</small></div>', unsafe_allow_html=True)
    snap, _, free, _ = totals()
    with st.container(key="tradegrid"):
        L, R = st.columns(2)
        with L:
            act = st.segmented_control("Action", ["Open", "Close"], default="Open", key="t_act", label_visibility="collapsed") or "Open"
            side = st.segmented_control("Side", ["Long", "Short"], default=st.session_state.get("P_side", "Long"), key="t_side",
                                        label_visibility="collapsed") or "Long"
            st.session_state["P_side"] = side
            otype = st.selectbox("Order type", ["Limit", "Market"], key="t_ot", label_visibility="collapsed")
            price = None
            if otype == "Limit":
                price = st.number_input("Price", value=float(last or 0.0), format="%.6f", key=f"t_px_{sym}",
                                        step=float(max((last or 1) * 0.0005, 1e-6)), label_visibility="collapsed")
            else:
                st.caption("Market price")
            usdt = lev = sl = tp = 0.0
            if act == "Open":
                usdt = st.number_input("USDT margin", min_value=0.0, value=10.0, key="t_usdt", label_visibility="collapsed")
                st.caption(f"Margin per exchange (max {risk.lim('max_order_usdt'):g}) · Available {free:,.2f}")
                lev = st.slider("Leverage", 1, int(risk.lim("max_leverage")), 3, key="t_lev")
                if st.checkbox("TP / SL", key="t_tpsl"):
                    sl = st.number_input("Stop loss", min_value=0.0, value=0.0, format="%.6f", key="t_sl")
                    tp = st.number_input("Take profit", min_value=0.0, value=0.0, format="%.6f", key="t_tp")
        with R:
            ob = md.orderbook(src, sym, 6)
            if ob:
                asks = "".join(f'<div class="a"><span>{p:,.6g}</span><span>{q:,.4g}</span></div>' for p, q in reversed(ob["asks"]))
                bids = "".join(f'<div class="b"><span>{p:,.6g}</span><span>{q:,.4g}</span></div>' for p, q in ob["bids"])
                mid = f'<div class="mid">{last:,.6g}</div>' if last else ""
                st.markdown(f'<div class="bk">{asks}{mid}{bids}</div>', unsafe_allow_html=True)
                st.caption(f"Book: {name(ob['source']) if ob['source'] in EXCHANGES else ob['source']}")
            else:
                st.caption("Order book unavailable")

    amounts = {e: usdt for e in selected}
    if act == "Open" and selected:
        with st.expander("Different amount per exchange"):
            if st.checkbox("Use separate amounts", key="t_sep"):
                for e in selected:
                    amounts[e] = st.number_input(name(e), min_value=0.0, value=float(usdt or 10.0), key=f"t_amt_{e}")
    when = st.segmented_control("Execution", ["Now", "At time"], default="Now", key="t_when", label_visibility="collapsed") or "Now"
    fire_ts = None
    if when == "At time":
        t1, t2 = st.columns(2)
        dd = t1.date_input("Date", value=datetime.now(TZ).date(), key="t_date")
        ts = t2.text_input("Time HH:MM:SS", value=(datetime.now(TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key="t_time")
        try:
            hh, mi, ss = (int(x) for x in ts.strip().split(":"))
            dt = datetime(dd.year, dd.month, dd.day, hh, mi, ss, tzinfo=TZ)
            left = dt.timestamp() - time.time()
            if left < 5:
                st.error("That time has already passed (or is under 5 seconds away).")
            else:
                fire_ts = dt.timestamp()
                st.info(f"Fires {dt:%Y-%m-%d %H:%M:%S} {tzname}, in {timedelta(seconds=int(left))}. App must be running then.")
        except Exception:
            st.error("Time must look like 11:30:14")

    pre = "Schedule " if when == "At time" else ""
    if st.button(f"{pre}{act} {side.lower()}", key=f"cta_{side.lower()}", use_container_width=True):
        if not selected:
            st.warning("Choose at least one exchange.")
        elif when == "At time" and not fire_ts:
            st.warning("Fix the time first.")
        else:
            action = ("OPEN_" if act == "Open" else "CLOSE_") + side.upper()
            req = OrderRequest(action, sym, amounts={e: a for e, a in amounts.items() if a > 0}, exchanges=selected, leverage=int(lev or 1),
                               margin_mode=mm, order_type=otype.lower(), price=price or None, stop_loss=sl or None, take_profit=tp or None)
            if when == "At time":
                schedule(fire_ts, {"kind": "order", **asdict(req)}, f"{action.replace('_', ' ')} {sym} on {', '.join(name(e) for e in selected)} ({otype.lower()})")
            else:
                with st.spinner("Submitting and verifying with the exchange(s)..."):
                    st.session_state["last_results"] = executor.execute(req)
            mgr._cache.clear()
    show_results(st.session_state.get("last_results"))
    bt = st.segmented_control("Lists", ["Positions", "Orders", "Timed"], default="Positions", key="t_bt", label_visibility="collapsed") or "Positions"
    if bt == "Positions":
        positions_view()
    elif bt == "Orders":
        orders_view()
    else:
        timed_view()

elif nav == "Positions":
    snap, tot, free, upnl = totals()
    st.markdown(f'<div class="hero"><small>Unrealized PnL</small><b class="{"up" if upnl >= 0 else "dn"}">{upnl:+,.2f}</b>'
                f'<small>Equity {tot:,.2f} · Available {free:,.2f}</small></div>', unsafe_allow_html=True)
    show_results(st.session_state.get("last_results"))
    if st.button("Refresh", key="p_ref"):
        mgr.snapshot(force=True)
    positions_view()

else:  # Assets
    snap, tot, free, upnl = totals()
    st.markdown(f'<div class="hero"><small>Total equity (USDT)</small><b>{tot:,.2f}</b>'
                f'<small>Available {free:,.2f} · Unrealized {upnl:+,.2f} · Realized today {db.realized_today(mode):+,.2f}</small></div>', unsafe_allow_html=True)
    sub = st.segmented_control("Section", ["Setup", "Timed", "History", "Balances"], default="Setup", key="a_sub", label_visibility="collapsed") or "Setup"
    if sub == "Timed":
        timed_view()
    elif sub == "History":
        rows = db.recent_orders(200)
        if rows:
            df = pd.DataFrame(rows)
            df["ts"] = pd.to_datetime(df["ts"], unit="s")
            st.dataframe(df[["ts", "mode", "exchange", "symbol", "action", "order_type", "price", "status", "verified", "filled",
                             "avg_price", "realized_pnl", "message"]], use_container_width=True, hide_index=True)
        else:
            st.info("No orders yet.")
    elif sub == "Balances":
        stat = {"PAPER": "🟢 PAPER", "LIVE_CONNECTED": "🟢 LIVE CONNECTED", "TESTNET_CONNECTED": "🟡 TESTNET", "NOT_CONFIGURED": "⚪ NOT CONFIGURED", "ERROR": "🔴 ERROR"}
        st.dataframe(pd.DataFrame([{"Exchange": name(e), "Status": stat.get(mgr.status.get(e, {}).get("state"), "?"),
                                    "Total": snap[e]["balance"]["total"] if snap[e]["balance"] else None,
                                    "Available": snap[e]["balance"]["free"] if snap[e]["balance"] else None,
                                    "Note": snap[e]["error"] or mgr.status.get(e, {}).get("message", "")} for e in ids]),
                     use_container_width=True, hide_index=True)
        rc = st.columns(3)
        for i, e in enumerate(ids):
            if rc[i % 3].button(f"Reconnect {name(e).split()[0]}", key=f"rc_{e}"):
                mgr.reconnect(e)
                st.rerun()
        if mode != "paper":
            st.caption("LIVE CONNECTED = an authenticated balance request just succeeded.")
    else:
        t_paper, t_live, t_risk, t_tg = st.tabs(["Paper", "Live", "Risk", "Telegram"])
        with t_paper:
            st.write(f"Paper mode uses **real public prices** and a **simulated account** per exchange (fee {settings.paper_fee_rate * 100:.2f}%).")
            bal0 = st.number_input("Starting balance per exchange (USDT)", min_value=10.0, value=float(settings.paper_start_balance), step=100.0)
            which = st.multiselect("Reset these paper accounts", ids, default=ids, format_func=name)
            ok = st.checkbox("I understand this deletes their paper positions and orders")
            if st.button("Reset paper accounts", disabled=not ok):
                db.reset_paper(bal0, which)
                mgr._cache.clear()
                st.success("Paper accounts reset.")
        with t_live:
            st.write("1) Add keys as Variables (Railway) / Secrets (Streamlit). 2) Keys: trade-only, **withdrawals OFF**. 3) Test below. "
                     "4) Set `APP_PASSWORD`. 5) Pick LIVE in the sidebar and type `ENABLE LIVE`.")
            rows = []
            for e in ids:
                pre_ = e.upper()
                need_pp = EXCHANGES[e]["passphrase"]
                rows.append({"Exchange": name(e), "API key": "✅" if get_secret(f"{pre_}_API_KEY") else "❌",
                             "Secret": "✅" if get_secret(f"{pre_}_API_SECRET") else "❌",
                             "Passphrase": ("✅" if get_secret(f"{pre_}_API_PASSPHRASE") else "❌") if need_pp else "n/a",
                             "Testnet keys": "✅" if has_credentials(e, True) else "-"})
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            ex_t = st.selectbox("Test a live connection", [e for e in ids if has_credentials(e)] or ["(no keys set)"],
                                format_func=lambda e: name(e) if e in EXCHANGES else e)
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
            a = st.number_input("Max order size (USDT margin, per exchange)", min_value=1.0, value=float(risk.lim("max_order_usdt")))
            b2 = st.number_input("Max daily loss (USDT)", min_value=1.0, value=float(risk.lim("max_daily_loss_usdt")))
            c3 = st.number_input("Max leverage", min_value=1, max_value=125, value=int(risk.lim("max_leverage")))
            if st.button("Save limits"):
                db.kv_set("limit_max_order_usdt", str(a))
                db.kv_set("limit_max_daily_loss_usdt", str(b2))
                db.kv_set("limit_max_leverage", str(c3))
                st.success("Saved.")
        with t_tg:
            tn = rt.notifier
            st.write("Alerts: " + ("✅ configured" if tn.enabled else "❌ not configured") + f" (token {'✅' if tn.token else '❌'}, chat id {'✅' if tn.chat_id else '❌'})")
            a1 = st.checkbox("Alert on PAPER trades", value=db.kv_get("tg_paper", "1") == "1")
            a2 = st.checkbox("Alert on LIVE / testnet trades (also order problems)", value=db.kv_get("tg_live", "1") == "1")
            if st.button("Save alert settings"):
                db.kv_set("tg_paper", "1" if a1 else "0")
                db.kv_set("tg_live", "1" if a2 else "0")
                st.success("Saved.")
            if st.button("Send test message"):
                okt, msg = tn.send("✅ Futures Bot test alert", blocking=True)
                if okt:
                    st.success("Sent - check Telegram.")
                else:
                    st.error(msg)
