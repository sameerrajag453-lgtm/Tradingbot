"""All dashboard pages (Institutional Pro). Every number comes from the database / exchange adapters."""
from __future__ import annotations

import json
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from autoclose import register
from config import DEFAULT_SYMBOLS, EXCHANGES, credentials, get_secret, has_credentials
from exchanges import ADAPTERS
from order_executor import OrderRequest
from position_manager import PositionManager
from risk_manager import RiskManager

TZS = ["Asia/Karachi", "UTC", "Asia/Dubai", "Asia/Kolkata", "Asia/Riyadh", "Europe/London", "America/New_York", "Asia/Singapore"]
READY = ("PAPER", "TESTNET_CONNECTED", "LIVE_CONNECTED")
name = lambda e: EXCHANGES[e]["name"] if e in EXCHANGES else str(e)  # noqa: E731
ids = list(EXCHANGES)


# ------------------------------------------------------------------ helpers
def say(ok: bool, msg: str):
    if ok:
        st.success(msg)
    else:
        st.error(msg)


def money(x, d=2) -> str:
    return f"{x:,.{d}f}" if x is not None else "-"


def pnl_html(x) -> str:
    return f'<span class="{"up" if x >= 0 else "dn"}">{x:+,.2f}</span>'


def kpis(items):
    st.markdown('<div class="kpis">' + "".join(
        f'<div class="kpi"><small>{a}</small><b>{b}</b>{f"<i>{c}</i>" if c else ""}</div>' for a, b, *rest in items for c in [rest[0] if rest else ""]) + "</div>",
        unsafe_allow_html=True)


def header(ctx, title, mode=None):
    mode = mode or ctx.mode
    cls, txt = {"paper": ("paper", "PAPER ACCOUNT"), "testnet": ("test", "TESTNET / DEMO"), "live": ("live", "LIVE ACCOUNT")}[mode]
    st.markdown(f'<div class="ph"><h2>{title}</h2><span class="pill {cls}">{txt}</span></div>', unsafe_allow_html=True)


def account(ctx, which):
    """which: 'view' (sidebar mode) | 'paper' | 'live' (real/testnet account). Returns (mode, mgr, executor, pm, risk) or None."""
    mode = {"view": ctx.mode, "paper": "paper"}.get(which, ctx.mode if ctx.mode in ("live", "testnet") else None)
    if mode is None:
        return None
    mgr = ctx.rt.manager(mode)
    return mode, mgr, ctx.rt.executor(mode), PositionManager(mgr), RiskManager(ctx.settings, ctx.db, mode)


def day_start(ctx) -> float:
    return datetime.now(ctx.TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def totals(mgr):
    snap = mgr.snapshot()
    bal = [d["balance"] for d in snap.values() if d["balance"]]
    tot, free, used = sum(b["total"] for b in bal), sum(b["free"] for b in bal), sum(b["used"] for b in bal)
    pos = [p for d in snap.values() for p in d["positions"]]
    return snap, tot, free, used, sum(p["upnl"] for p in pos), pos


def fmt_dur(s: float) -> str:
    s = int(max(s, 0))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def show_results(results):
    for r in results or []:
        text = f"**{name(r.exchange)}** - {r.action.replace('_', ' ')} - {r.status}\n\n{r.message}"
        if r.ok:
            st.success(text)
        else:
            st.error(text)


def schedule_job(ctx, mode, fire_ts, payload, summary):
    sid = ctx.db.add_schedule(mode, fire_ts, json.dumps(payload), summary)
    st.success(f"Scheduled #{sid} ({mode}): {summary} at {datetime.fromtimestamp(fire_ts, ctx.TZ):%Y-%m-%d %H:%M:%S} {ctx.tzname}")


def autoclose_widget(ctx, key, existing=False):
    """Scheduled Auto-Close configuration. Returns (cfg | None, label, valid)."""
    method = st.segmented_control("Scheduled Auto-Close", ["Off", "Duration", "Fixed time"], default="Off", key=f"{key}_acm") or "Off"
    if method == "Off":
        return None, "Off", True
    if method == "Duration":
        preset = st.segmented_control("Close after", ["30s", "5m", "30m", "1h", "2h30m", "Custom"], default="5m", key=f"{key}_acp") or "5m"
        secs = {"30s": 30, "5m": 300, "30m": 1800, "1h": 3600, "2h30m": 9000}.get(preset)
        if preset == "Custom":
            c1, c2, c3 = st.columns(3)
            secs = int(c1.number_input("Hours", 0, 999, 0, key=f"{key}_h") * 3600 + c2.number_input("Minutes", 0, 59, 10, key=f"{key}_m") * 60
                       + c3.number_input("Seconds", 0, 59, 0, key=f"{key}_s"))
        if secs < 5:
            st.error("Minimum duration is 5 seconds.")
            return None, "invalid", False
        when = "after you open it (countdown starts from now)" if existing else "after the position is FILLED (not from the click)"
        return {"method": "duration", "seconds": secs}, f"Closes {fmt_dur(secs)} {when}", True
    tzn = st.selectbox("Timezone", TZS, index=TZS.index(ctx.tzname) if ctx.tzname in TZS else 0, key=f"{key}_actz")
    tz = ZoneInfo(tzn)
    c1, c2 = st.columns(2)
    d = c1.date_input("Date", value=datetime.now(tz).date(), key=f"{key}_acd")
    ts = c2.text_input("Time HH:MM:SS", value=(datetime.now(tz) + timedelta(minutes=10)).strftime("%H:%M:%S"), key=f"{key}_act")
    try:
        hh, mi, ss = (int(x) for x in ts.strip().split(":"))
        dt = datetime(d.year, d.month, d.day, hh, mi, ss, tzinfo=tz)
    except Exception:
        st.error("Time must look like 11:30:14")
        return None, "invalid", False
    if dt.timestamp() < time.time() + 5:
        st.error("The close time must be in the future.")
        return None, "invalid", False
    return ({"method": "fixed", "at": dt.timestamp()},
            f"Closes at {dt:%Y-%m-%d %H:%M:%S} {tzn} ({dt.astimezone(timezone.utc):%H:%M:%S} UTC)", True)


def equity_chart(ctx, mode, mgr_total=None, height=300):
    rows = ctx.db.equity_series(mode, time.time() - 30 * 86400)
    xs = [datetime.fromtimestamp(r["ts"], ctx.TZ) for r in rows]
    ys = [r["equity"] for r in rows]
    if mgr_total:
        xs.append(datetime.now(ctx.TZ))
        ys.append(mgr_total)
    if len(ys) < 2:
        st.caption("Performance history is being collected (one point per minute while the worker runs).")
        return
    col = "#10b981" if ys[-1] >= ys[0] else "#ef4444"
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col, width=2), fill="tozeroy", fillcolor="rgba(16,185,129,.08)"))
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=6, b=0), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(gridcolor="#1b222b"), yaxis=dict(gridcolor="#1b222b", range=[min(ys) * 0.995, max(ys) * 1.005]),
                      font=dict(color="#8b95a1"), showlegend=False)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def daily_pnl_chart(ctx, mode):
    closed = ctx.db.trades(mode=mode, status="CLOSED")
    by = {}
    for t in closed:
        if t["closed_at"]:
            d = datetime.fromtimestamp(t["closed_at"], ctx.TZ).date()
            by[d] = by.get(d, 0.0) + (t["realized_pnl"] or 0)
    if not by:
        st.caption("No closed trades yet.")
        return
    ds = sorted(by)
    fig = go.Figure(go.Bar(x=ds, y=[by[d] for d in ds], marker_color=["#10b981" if by[d] >= 0 else "#ef4444" for d in ds]))
    fig.update_layout(height=300, margin=dict(l=0, r=0, t=6, b=0), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      xaxis=dict(gridcolor="#1b222b"), yaxis=dict(gridcolor="#1b222b"), font=dict(color="#8b95a1"), showlegend=False)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


# ------------------------------------------------------------------ OVERVIEW
def overview(ctx):
    header(ctx, "Overview")
    st.caption("MULTI-EXCHANGE FUTURES TERMINAL  ·  Live account metrics from your selected mode")
    mode, mgr, ex, pm, risk = account(ctx, "view")
    snap, tot, free, used, upnl, pos = totals(mgr)
    orders = pm.open_orders()
    closed = ctx.db.trades(mode=mode, status="CLOSED")
    today_real = sum(t["realized_pnl"] or 0 for t in closed if (t["closed_at"] or 0) >= day_start(ctx))
    kpis([("Total equity", money(tot), "USDT, all exchanges"), ("Available balance", money(free)),
          ("Today's PnL", pnl_html(today_real + upnl), "realized today + unrealized"), ("Unrealized PnL", pnl_html(upnl)),
          ("Realized PnL", pnl_html(ctx.db.realized_total(mode)), "all closed trades"), ("Active positions", str(len(pos))),
          ("Open orders", str(len(orders))), ("Margin usage", f"{(used / tot * 100 if tot else 0):.1f}%", f"{money(used)} in use")])
    a, b = st.columns(2)
    with a:
        st.markdown('<div class="card"><h4>Portfolio performance</h4></div>', unsafe_allow_html=True)
        equity_chart(ctx, mode, tot, height=250)
    with b:
        st.markdown('<div class="card"><h4>Daily PnL</h4></div>', unsafe_allow_html=True)
        daily_pnl_chart(ctx, mode)
    st.markdown("#### Exchange connections")
    colors = {"PAPER": "#34d399", "LIVE_CONNECTED": "#34d399", "TESTNET_CONNECTED": "#fbbf24", "NOT_CONFIGURED": "#64748b", "ERROR": "#ef4444"}
    st.markdown('<div class="chips">' + "".join(
        f'<span class="chip"><i style="background:{colors.get(mgr.status.get(e, {}).get("state"), "#64748b")}"></i>{name(e)}</span>' for e in ids) + "</div>",
        unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Open positions")
        if pos:
            st.dataframe(pd.DataFrame([{"Exchange": name(p["exchange"]), "Symbol": p["symbol"], "Side": p["side"].upper(), "Entry": p["entry"],
                                        "Mark": p["mark"], "uPnL": round(p["upnl"], 2)} for p in pos]), use_container_width=True, hide_index=True)
        else:
            st.caption("No open positions.")
        st.markdown("#### Risk overview")
        loss = max(-(ctx.db.realized_today(mode) + min(upnl, 0)), 0)
        lim = risk.lim("max_daily_loss_usdt")
        st.progress(min(loss / lim, 1.0), text=f"Daily loss {loss:,.2f} / {lim:,.0f} USDT")
        dd = risk.drawdown_pct(tot)
        st.progress(min(dd / risk.lim("max_drawdown_pct"), 1.0), text=f"Drawdown {dd:.1f}% / {risk.lim('max_drawdown_pct'):g}%")
        st.progress(min(len(pos) / risk.lim("max_open_positions"), 1.0), text=f"Open positions {len(pos)} / {int(risk.lim('max_open_positions'))}")
        if risk.kill_switch_active():
            st.markdown('<div class="warn">KILL SWITCH ACTIVE - new entries are blocked.</div>', unsafe_allow_html=True)
    with c2:
        st.markdown("#### Recent trades")
        rec = ctx.db.trades(mode=mode, limit=8)
        if rec:
            st.dataframe(pd.DataFrame([{"Exchange": name(t["exchange"]), "Symbol": t["symbol"], "Side": t["side"].upper(), "Status": t["status"],
                                        "PnL": round(t["realized_pnl"] or 0, 2), "Reason": t["close_reason"] or "-"} for t in rec]),
                         use_container_width=True, hide_index=True)
        else:
            st.caption("No trades yet.")


# ------------------------------------------------------------------ TRADING (live + paper)
def trade_page(ctx, which):
    acct = account(ctx, which)
    title = "Live Trading" if which == "live" else "Paper Trading"
    if acct is None:
        header(ctx, title, "live")
        st.info("Choose **Testnet/Demo** or **LIVE** under *Account mode* in the sidebar to trade real accounts. LIVE needs APP_PASSWORD and "
                "typing ENABLE LIVE.")
        return
    mode, mgr, ex, pm, risk = acct
    header(ctx, title, mode)
    p = f"{which}_"
    if which == "paper":
        snap, tot, free, used, upnl, pos = totals(mgr)
        kpis([("Virtual balance", money(tot)), ("Available margin", money(free)), ("Realized PnL", pnl_html(ctx.db.realized_total("paper"))),
              ("Unrealized PnL", pnl_html(upnl)), ("Open paper positions", str(len(pos)))])
        st.caption("Paper Trading never sends real exchange orders.")
    else:
        st.markdown(f'<div class="warn">{"REAL MONEY" if mode == "live" else "Testnet/demo"}: orders are sent to the exchange. '
                    'Review the summary and confirm before submitting.</div>', unsafe_allow_html=True)
    ready = [e for e in ids if mgr.is_ready(e)]
    sel = st.multiselect("Exchanges", ids, default=ready[:1], format_func=name, key=p + "exs")
    act = st.segmented_control("Action", ["Open", "Close"], default="Open", key=p + "act", label_visibility="collapsed") or "Open"
    c1, c2, c3 = st.columns(3)
    sym = c1.selectbox("Trading pair", DEFAULT_SYMBOLS, key=p + "sym")
    side = c2.segmented_control("Direction", ["LONG", "SHORT"], default="LONG", key=p + "side") or "LONG"
    otype = c3.segmented_control("Order type", ["Market", "Limit"], default="Market", key=p + "ot") or "Market"
    last = None
    try:
        last = ctx.md.price(sel[0] if sel else "okx", sym)
    except Exception:
        pass
    price = None
    if otype == "Limit":
        price = st.number_input("Entry price" if act == "Open" else "Close price", min_value=0.0, value=float(last or 0), format="%.6f", key=f"{p}px_{sym}")
    usdt = lev = tp = sl = 0.0
    mm = ctx.db.kv_get("default_margin_mode", "isolated")
    cfg, ac_label, ac_ok = None, "Off", True
    if act == "Open":
        d1, d2, d3 = st.columns(3)
        usdt = d1.number_input("Order quantity (USDT margin per exchange)", min_value=0.0, value=10.0, key=p + "usdt")
        lev = d2.slider("Leverage", 1, int(risk.lim("max_leverage")), min(int(ctx.db.kv_get("default_leverage", "3")), int(risk.lim("max_leverage"))), key=p + "lev")
        mm = d3.segmented_control("Margin mode", ["isolated", "cross"], default=mm, key=p + "mm") or mm
        e1, e2 = st.columns(2)
        tp = e1.number_input("Take profit price (0 = off)", min_value=0.0, value=0.0, format="%.6f", key=p + "tp")
        sl = e2.number_input("Stop loss price (0 = off)", min_value=0.0, value=0.0, format="%.6f", key=p + "sl")
        with st.container(border=True):
            cfg, ac_label, ac_ok = autoclose_widget(ctx, p + "ac")
    when = st.segmented_control("Execution", ["Now", "At a set time"], default="Now", key=p + "when") or "Now"
    fire_ts = None
    if when == "At a set time":
        t1, t2 = st.columns(2)
        dd = t1.date_input("Date", value=datetime.now(ctx.TZ).date(), key=p + "date")
        tt = t2.text_input("Time HH:MM:SS", value=(datetime.now(ctx.TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key=p + "time")
        try:
            hh, mi, ss = (int(x) for x in tt.strip().split(":"))
            dtt = datetime(dd.year, dd.month, dd.day, hh, mi, ss, tzinfo=ctx.TZ)
            if dtt.timestamp() - time.time() < 5:
                st.error("That time has passed (or is under 5 seconds away).")
            else:
                fire_ts = dtt.timestamp()
        except Exception:
            st.error("Time must look like 11:30:14")
    amounts = {e: usdt for e in sel}
    if act == "Open" and sel:
        with st.expander("Different amount per exchange"):
            if st.checkbox("Use separate amounts", key=p + "sep"):
                for e in sel:
                    amounts[e] = st.number_input(name(e), min_value=0.0, value=float(usdt or 10.0), key=f"{p}amt_{e}")
    rows = [("Account", mode.upper()), ("Exchanges", ", ".join(name(e) for e in sel) or "-"), ("Pair", sym), ("Direction", f"{act.upper()} {side}"),
            ("Order type", otype + (f" @ {price:,.6g}" if price else (f" (~{last:,.6g})" if last else "")))]
    if act == "Open":
        rows += [("Margin / exchange", f"{usdt:,.2f} USDT"), ("Leverage", f"{lev}x ({mm})"), ("Position size", f"{usdt * lev:,.2f} USDT"),
                 ("Take profit", f"{tp:,.6g}" if tp else "-"), ("Stop loss", f"{sl:,.6g}" if sl else "-"), ("Scheduled auto-close", ac_label)]
    rows.append(("Execution", "Immediately" if when == "Now" else (f"{datetime.fromtimestamp(fire_ts, ctx.TZ):%Y-%m-%d %H:%M:%S} {ctx.tzname}" if fire_ts else "-")))
    st.markdown('<div class="card"><h4>Order confirmation summary</h4><table class="sum">' + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows)
                + "</table></div>", unsafe_allow_html=True)
    if risk.kill_switch_active() and act == "Open":
        st.markdown('<div class="warn">Kill switch is active: opening new positions is blocked.</div>', unsafe_allow_html=True)
    need_confirm = mode != "paper"
    confirmed = st.checkbox("I have reviewed this order and confirm it", key=p + "confirm") if need_confirm else True
    action = ("OPEN_" if act == "Open" else "CLOSE_") + side
    label = ("Schedule " if when != "Now" else "") + f"{act.upper()} {side}"
    if st.button(label, key=f"cta_{side.lower()}", use_container_width=True, disabled=not (confirmed and ac_ok)):
        if not sel:
            st.warning("Choose at least one exchange.")
        elif when != "Now" and not fire_ts:
            st.warning("Fix the execution time first.")
        elif otype == "Limit" and not price:
            st.warning("Enter a limit price.")
        else:
            req = OrderRequest(action, sym, amounts={e: a for e, a in amounts.items() if a > 0}, exchanges=sel, leverage=int(lev or 1), margin_mode=mm,
                               order_type=otype.lower(), price=price or None, stop_loss=sl or None, take_profit=tp or None, auto_close=cfg)
            if when != "Now":
                schedule_job(ctx, mode, fire_ts, {"kind": "order", **asdict(req)}, f"{action.replace('_', ' ')} {sym} on {', '.join(name(e) for e in sel)}")
            else:
                with st.spinner("Submitting and verifying with the exchange(s)..."):
                    st.session_state[p + "results"] = ex.execute(req)
                mgr._cache.clear()
    show_results(st.session_state.get(p + "results"))
    if which == "paper":
        st.markdown("#### Open paper positions")
        positions_section(ctx, acct, "pp")
        st.markdown("#### Paper order history")
        hist = [o for o in ctx.db.recent_orders(300) if o["mode"] == "paper"]
        st.dataframe(pd.DataFrame([{"Time": datetime.fromtimestamp(o["ts"], ctx.TZ).strftime("%m-%d %H:%M:%S"), "Exchange": o["exchange"],
                                    "Symbol": o["symbol"], "Action": o["action"], "Type": o["order_type"], "Status": o["status"],
                                    "Filled": o["filled"], "Avg": o["avg_price"], "Message": o["message"]} for o in hist[:100]]) if hist else pd.DataFrame(),
                     use_container_width=True, hide_index=True)
        st.markdown("#### Paper performance")
        equity_chart(ctx, "paper", totals(mgr)[1])
        with st.expander("Reset paper account"):
            bal0 = st.number_input("Starting balance per exchange (USDT)", min_value=10.0, value=float(ctx.settings.paper_start_balance), step=100.0, key="pp_bal0")
            ok = st.checkbox("I understand this deletes all paper positions and paper orders", key="pp_ok")
            if st.button("Reset paper account", disabled=not ok, key="pp_reset"):
                ctx.db.reset_paper(bal0, ids)
                mgr._cache.clear()
                st.success("Paper account reset.")


# ------------------------------------------------------------------ POSITIONS
def position_rows(ctx, acct):
    mode, mgr, ex, pm, risk = acct
    trades = {(t["exchange"], t["symbol"], t["side"]): t for t in ctx.db.trades(mode=mode, status="OPEN")}
    acs = {(a["exchange"], a["symbol"], a["side"]): a for a in ctx.db.auto_closes(["WAITING_FILL", "ARMED", "EXECUTING", "UNVERIFIED", "PARTIAL_REMAINING"], mode=mode)}
    pend = {(o["exchange"], o["symbol"]) for o in pm.open_orders() if o["reduce_only"] and not o["trigger"]}
    rows = []
    for p in pm.all_positions():
        k = (p["exchange"], p["symbol"], p["side"])
        t, a = trades.get(k, {}), acs.get(k)
        status = "OPEN"
        if a:
            status = {"ARMED": "AUTO-CLOSE ARMED", "EXECUTING": "CLOSING", "UNVERIFIED": "CLOSE UNVERIFIED", "PARTIAL_REMAINING": "PARTIAL - CHECK"}.get(a["status"], a["status"])
        elif (p["exchange"], p["symbol"]) in pend:
            status = "LIMIT CLOSE PENDING"
        rem = (a["fire_at"] - time.time()) if a and a["status"] == "ARMED" and a["fire_at"] else None
        rows.append({"Exchange": name(p["exchange"]), "Symbol": p["symbol"], "Side": p["side"].upper(), "Entry": p["entry"], "Mark": p["mark"],
                     "Quantity": p["contracts"], "Leverage": p["leverage"], "Margin": round(p["contracts"] * (p["entry"] or 0) / (p["leverage"] or 1), 2),
                     "Unrealized PnL": round(p["upnl"], 2), "Take profit": t.get("tp"), "Stop loss": t.get("sl"),
                     "Scheduled close": datetime.fromtimestamp(a["fire_at"], ctx.TZ).strftime("%m-%d %H:%M:%S") if a and a["fire_at"] else "-",
                     "Remaining": fmt_dur(rem) if rem is not None else "-", "Status": status, "_p": p, "_a": a})
    return rows


def positions_section(ctx, acct, kp="po"):
    mode, mgr, ex, pm, risk = acct
    rows = position_rows(ctx, acct)
    if not rows:
        st.info("No open positions.")
        return
    st.dataframe(pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]), use_container_width=True, hide_index=True)
    for r in rows:
        p, a = r["_p"], r["_a"]
        k = f"{kp}_{p['exchange']}_{p['symbol']}_{p['side']}".replace("/", "").replace(":", "")
        with st.expander(f"{r['Exchange']} - {p['symbol']} {r['Side']} - uPnL {r['Unrealized PnL']:+,.2f} - {r['Status']}"):
            if st.session_state.get("confirm") == k:
                st.markdown('<div class="warn">Close this position at market? A reduce-only order is sent and verified with the exchange.</div>', unsafe_allow_html=True)
                c1, c2 = st.columns(2)
                if c1.button("Confirm close", key=f"y_{k}", use_container_width=True):
                    st.session_state["pos_results"] = [ex.close_position(p["exchange"], p["symbol"], p["side"])]
                    st.session_state.pop("confirm")
                    mgr._cache.clear()
                    st.rerun()
                if c2.button("Cancel", key=f"n_{k}", use_container_width=True):
                    st.session_state.pop("confirm")
                    st.rerun()
            else:
                c1, c2 = st.columns(2)
                if c1.button("Close position", key=f"c_{k}", use_container_width=True):
                    st.session_state["confirm"] = k
                    st.rerun()
                if a and a["status"] in ("ARMED", "WAITING_FILL") and c2.button("Cancel scheduled close", key=f"x_{k}", use_container_width=True):
                    ctx.db.cancel_auto_close(a["id"])
                    st.rerun()
            st.markdown("**Close with a limit order, or at a set time**")
            ot = st.segmented_control("Type", ["Market", "Limit"], default="Market", key=f"ot_{k}", label_visibility="collapsed") or "Market"
            cp = None
            if ot == "Limit":
                m0 = float(p["mark"] or p["entry"])
                cp = st.number_input("Close price", value=round(m0 * (1.003 if p["side"] == "long" else 0.997), 6), format="%.6f", key=f"cp_{k}")
            wh = st.segmented_control("When", ["Now", "At time"], default="Now", key=f"wh_{k}", label_visibility="collapsed") or "Now"
            tstr = st.text_input("Time HH:MM:SS", value=(datetime.now(ctx.TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key=f"tm_{k}") if wh == "At time" else None
            if st.button("Confirm" if wh == "Now" else "Schedule", key=f"go_{k}", use_container_width=True):
                if wh == "Now":
                    st.session_state["pos_results"] = [ex.close_position(p["exchange"], p["symbol"], p["side"], ot.lower(), cp)]
                    mgr._cache.clear()
                    st.rerun()
                try:
                    hh, mi, ss = (int(x) for x in tstr.split(":"))
                    d = datetime.now(ctx.TZ).replace(hour=hh, minute=mi, second=ss, microsecond=0)
                    assert d.timestamp() > time.time() + 5
                    schedule_job(ctx, mode, d.timestamp(), {"kind": "close", "exchange": p["exchange"], "symbol": p["symbol"], "side": p["side"],
                                                            "order_type": ot.lower(), "price": cp}, f"CLOSE {p['side'].upper()} {p['symbol']} on {name(p['exchange'])}")
                except Exception:
                    st.error("Enter a future time like 11:30:14")
            if not a:
                st.markdown("**Add a Scheduled Auto-Close to this position**")
                cfg, label, ok = autoclose_widget(ctx, f"ex_{k}", existing=True)
                if cfg and ok and st.button("Create schedule", key=f"ac_{k}", use_container_width=True):
                    t = ctx.db.open_trade(mode, p["exchange"], p["symbol"], p["side"])
                    if not t:
                        tid = ctx.db.add_trade(mode=mode, exchange=p["exchange"], symbol=p["symbol"], side=p["side"], qty=p["contracts"],
                                               entry_price=p["entry"], leverage=p["leverage"], status="OPEN", note="adopted existing position")
                    else:
                        tid = t["id"]
                    sid, msg = register(ctx.db, mode=mode, exchange=p["exchange"], symbol=p["symbol"], side=p["side"], cfg=cfg, trade_id=tid)
                    say(bool(sid), msg + (f" #{sid}" if sid else ""))
    if st.session_state.get("confirm_all"):
        st.markdown('<div class="warn">Close ALL open positions at market?</div>', unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        if c1.button("Yes, close all", key=kp + "_yall", use_container_width=True):
            st.session_state["pos_results"] = pm.close_all(ex)
            st.session_state.pop("confirm_all")
            st.rerun()
        if c2.button("Cancel", key=kp + "_nall", use_container_width=True):
            st.session_state.pop("confirm_all")
            st.rerun()
    elif st.button("Close ALL positions", key=kp + "_all", use_container_width=True):
        st.session_state["confirm_all"] = True
        st.rerun()


def positions_page(ctx):
    header(ctx, "Positions")
    acct = account(ctx, "view")
    mode, mgr, ex, pm, risk = acct
    snap, tot, free, used, upnl, pos = totals(mgr)
    kpis([("Open positions", str(len(pos))), ("Unrealized PnL", pnl_html(upnl)), ("Margin in use", money(used)), ("Available", money(free))])
    show_results(st.session_state.get("pos_results"))
    positions_section(ctx, acct)
    st.markdown("#### Scheduled auto-close jobs")
    acs = ctx.db.auto_closes(mode=mode, limit=60)
    if not acs:
        st.caption("No scheduled auto-close jobs.")
    for a in acs:
        fa = datetime.fromtimestamp(a["fire_at"], ctx.TZ).strftime("%Y-%m-%d %H:%M:%S") if a["fire_at"] else "waiting for fill"
        left = fmt_dur(a["fire_at"] - time.time()) if a["status"] == "ARMED" and a["fire_at"] else "-"
        st.markdown(f'<div class="card"><b>#{a["id"]} {name(a["exchange"])} {a["symbol"]} {a["side"].upper()}</b> - <b>{a["status"]}</b><br>'
                    f'<span class="mut">{a["method"]} · closes {fa} · remaining {left} · attempts {a["attempts"]}<br>{a["message"] or ""}</span></div>', unsafe_allow_html=True)
        if a["status"] in ("FAILED", "UNVERIFIED", "PARTIAL_REMAINING"):
            st.caption("Not retried automatically. Check the exchange, then retry: it re-reads the real position and closes only what remains.")
            if st.button("Retry now", key=f"rt_{a['id']}"):
                ctx.db.update_auto_close(a["id"], status="ARMED", fire_at=time.time() - 1, message="Manual retry")
                st.rerun()


# ------------------------------------------------------------------ ORDERS
def orders_page(ctx):
    header(ctx, "Orders")
    mode, mgr, ex, pm, risk = account(ctx, "view")
    tab = st.segmented_control("View", ["Open / Pending", "Filled", "Cancelled", "Rejected", "All"], default="Open / Pending", key="o_tab") or "Open / Pending"
    if tab == "Open / Pending":
        errs = [f"{name(e)}: {d['orders_error']}" for e, d in mgr.snapshot().items() if d.get("orders_error")]
        if errs:
            st.caption("Could not list pending orders on: " + "; ".join(errs)[:200])
        orders = pm.open_orders()
        if not orders:
            st.info("No open or pending orders.")
        show_results(st.session_state.get("ord_results"))
        for o in orders:
            k = f"{o['exchange']}_{o['id']}"
            tag = "SL/TP trigger" if o["trigger"] else ("limit close (reduce-only)" if o["reduce_only"] else "limit entry")
            st.markdown(f'<div class="card"><b>{o["symbol"]} {str(o["side"]).upper()} @ {o["price"] or "-"}</b> - PENDING<br>'
                        f'<span class="mut">{name(o["exchange"])} · {tag} · amount {o["amount"]} · filled {o["filled"]}</span></div>', unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            if c1.button("Cancel now", key=f"cn_{k}", use_container_width=True):
                st.session_state["ord_results"] = [ex.cancel_order(o["exchange"], o["symbol"], o["id"])]
                st.rerun()
            with c2.popover("Cancel at time", use_container_width=True):
                ts = st.text_input("Time HH:MM:SS", value=(datetime.now(ctx.TZ) + timedelta(minutes=2)).strftime("%H:%M:%S"), key=f"ct_{k}")
                if st.button("Schedule cancel", key=f"cs_{k}"):
                    try:
                        hh, mi, ss = (int(x) for x in ts.split(":"))
                        d = datetime.now(ctx.TZ).replace(hour=hh, minute=mi, second=ss, microsecond=0)
                        assert d.timestamp() > time.time() + 5
                        schedule_job(ctx, mode, d.timestamp(), {"kind": "cancel", "exchange": o["exchange"], "symbol": o["symbol"], "order_id": o["id"]},
                                     f"CANCEL order {o['id']} {o['symbol']}")
                    except Exception:
                        st.error("Enter a future time like 11:30:14")
        return
    groups = {"Filled": ("VERIFIED_FILLED", "PARTIAL"), "Cancelled": ("VERIFIED_CANCELED", "CANCELED"),
              "Rejected": ("FAILED", "REJECTED_PRE_TRADE", "DUPLICATE", "SKIPPED", "UNVERIFIED")}
    rows = [o for o in ctx.db.recent_orders(500) if o["mode"] == mode and (tab == "All" or o["status"] in groups[tab])]
    f1, f2 = st.columns(2)
    exf = f1.multiselect("Exchange", ids, format_func=name, key="o_ex")
    syf = f2.text_input("Symbol contains", key="o_sym")
    rows = [o for o in rows if (not exf or o["exchange"] in exf) and syf.upper() in (o["symbol"] or "").upper()]
    if not rows:
        st.info("No orders match.")
        return
    st.dataframe(pd.DataFrame([{"Time": datetime.fromtimestamp(o["ts"], ctx.TZ).strftime("%Y-%m-%d %H:%M:%S"), "Exchange": name(o["exchange"]),
                                "Symbol": o["symbol"], "Action": o["action"], "Type": o["order_type"], "Qty": o["amount"], "Price": o["price"],
                                "Execution status": o["status"], "Filled": o["filled"], "Avg": o["avg_price"], "Details": o["message"]} for o in rows]),
                 use_container_width=True, hide_index=True)


# ------------------------------------------------------------------ TRADE HISTORY
def history_page(ctx):
    header(ctx, "Trade History")
    mode = ctx.mode
    trades = ctx.db.trades(mode=mode, limit=1000)
    f1, f2, f3, f4 = st.columns(4)
    exf = f1.multiselect("Exchange", ids, format_func=name, key="h_ex")
    syf = f2.multiselect("Symbol", sorted({t["symbol"] for t in trades}), key="h_sym")
    stf = f3.multiselect("Status", ["OPEN", "CLOSED", "PENDING_FILL", "CANCELED"], default=["CLOSED", "OPEN"], key="h_st")
    rf = f4.multiselect("Closing reason", ["TP", "SL", "SCHEDULED", "MANUAL", "EXTERNAL"], key="h_re")
    d1, d2 = st.columns(2)
    dfrom = d1.date_input("From", value=(datetime.now(ctx.TZ) - timedelta(days=30)).date(), key="h_d1")
    dto = d2.date_input("To", value=datetime.now(ctx.TZ).date(), key="h_d2")
    lo = datetime(dfrom.year, dfrom.month, dfrom.day, tzinfo=ctx.TZ).timestamp()
    hi = datetime(dto.year, dto.month, dto.day, tzinfo=ctx.TZ).timestamp() + 86400
    rows = [t for t in trades if (not exf or t["exchange"] in exf) and (not syf or t["symbol"] in syf) and (not stf or t["status"] in stf)
            and (not rf or t["close_reason"] in rf) and lo <= (t["opened_at"] or 0) < hi]
    closed = [t for t in rows if t["status"] == "CLOSED"]
    kpis([("Trades", str(len(rows))), ("Closed", str(len(closed))), ("Realized PnL", pnl_html(sum(t["realized_pnl"] or 0 for t in closed))),
          ("Fees", money(sum(t["fees"] or 0 for t in closed), 4)),
          ("Win rate", f"{(sum(1 for t in closed if (t['realized_pnl'] or 0) > 0) / len(closed) * 100 if closed else 0):.0f}%")])
    if not rows:
        st.info("No trades match the filters.")
        return
    tz = ctx.TZ
    df = pd.DataFrame([{"Exchange": name(t["exchange"]), "Symbol": t["symbol"], "Side": t["side"].upper(), "Entry price": t["entry_price"],
                        "Exit price": t["exit_price"], "Quantity": t["qty"], "Fees": round(t["fees"] or 0, 6), "Realized PnL": round(t["realized_pnl"] or 0, 4),
                        "Opened": datetime.fromtimestamp(t["opened_at"], tz).strftime("%Y-%m-%d %H:%M:%S") if t["opened_at"] else "-",
                        "Closed": datetime.fromtimestamp(t["closed_at"], tz).strftime("%Y-%m-%d %H:%M:%S") if t["closed_at"] else "-",
                        "Closing reason": t["close_reason"] or "-", "Status": t["status"], "Note": t["note"] or ""} for t in rows])
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.download_button("Download CSV", df.to_csv(index=False), "trade_history.csv", "text/csv")
    st.caption("Exit price and PnL are estimates when a position was closed by the exchange (TP/SL on the exchange); bot-initiated closes use the confirmed fill.")


# ------------------------------------------------------------------ RISK
def risk_page(ctx):
    header(ctx, "Risk Management")
    mode, mgr, ex, pm, risk = account(ctx, "view")
    snap, tot, free, used, upnl, pos = totals(mgr)
    risk.update_peak(tot)
    kpis([("Drawdown", f"{risk.drawdown_pct(tot):.1f}%", f"peak {money(risk.peak_equity())}"), ("Open positions", f"{len(pos)} / {int(risk.lim('max_open_positions'))}"),
          ("Daily realized", pnl_html(ctx.db.realized_today(mode)))])
    c1, c2 = st.columns(2)
    with c1:
        a = st.number_input("Maximum daily loss (USDT)", min_value=1.0, value=float(risk.lim("max_daily_loss_usdt")))
        b = st.number_input("Maximum position size (notional USDT)", min_value=1.0, value=float(risk.lim("max_position_notional")))
        c = st.number_input("Maximum order margin (USDT per exchange)", min_value=1.0, value=float(risk.lim("max_order_usdt")))
        d = st.number_input("Maximum open positions", min_value=1, value=int(risk.lim("max_open_positions")))
    with c2:
        e = st.number_input("Maximum leverage", min_value=1, max_value=125, value=int(risk.lim("max_leverage")))
        f = st.number_input("Maximum drawdown (%)", min_value=1.0, max_value=100.0, value=float(risk.lim("max_drawdown_pct")))
        g = st.number_input("Per-trade risk (% of account)", min_value=0.1, max_value=100.0, value=float(risk.lim("per_trade_risk_pct")))
        st.caption("Per-trade risk = distance to stop loss x size (or the whole margin when no stop loss is set).")
    if st.button("Save risk limits", use_container_width=True):
        for k, v in dict(max_daily_loss_usdt=a, max_position_notional=b, max_order_usdt=c, max_open_positions=d, max_leverage=e,
                         max_drawdown_pct=f, per_trade_risk_pct=g).items():
            ctx.db.kv_set("limit_" + k, str(v))
        st.success("Saved. New limits apply to the next order.")
    st.markdown("#### Emergency kill switch")
    st.markdown('<div class="card">The kill switch <b>only blocks new entries</b>. It does <b>not</b> close positions and cancelling orders does not '
                'close positions either. Use the separate controls below to manage what is already open. Scheduled auto-closes keep running.</div>',
                unsafe_allow_html=True)
    if risk.kill_switch_active():
        st.markdown('<div class="warn">KILL SWITCH ACTIVE</div>', unsafe_allow_html=True)
        if st.button("Deactivate kill switch", key="ks_off"):
            risk.set_kill_switch(False)
            st.rerun()
    elif st.button("Activate kill switch (block new entries)", key="ks_on"):
        risk.set_kill_switch(True)
        st.rerun()
    st.markdown("**Safe position management**")
    show_results(st.session_state.get("risk_results"))
    c1, c2 = st.columns(2)
    sure = st.checkbox("I understand these actions affect my account", key="rk_sure")
    if c1.button("Cancel all pending ENTRY orders", disabled=not sure, use_container_width=True):
        st.session_state["risk_results"] = [ex.cancel_order(o["exchange"], o["symbol"], o["id"]) for o in pm.open_orders(force=True)
                                            if not o["reduce_only"] and not o["trigger"]]
        st.rerun()
    with c2.container(key="dangerzone"):
        if st.button("Close ALL positions at market", disabled=not sure, use_container_width=True):
            st.session_state["risk_results"] = pm.close_all(ex)
            st.rerun()


# ------------------------------------------------------------------ EXCHANGES
def exchanges_page(ctx):
    header(ctx, "Exchanges")
    mode, mgr, ex, pm, risk = account(ctx, "view")
    snap = mgr.snapshot()
    st.caption("API secrets are never displayed or logged. Keys come from environment variables / secrets only.")
    tests = st.session_state.setdefault("ex_tests", {})
    for e in ids:
        s = mgr.status.get(e, {})
        state = s.get("state", "?")
        b = snap.get(e, {}).get("balance")
        lab = {"PAPER": "🟢 PAPER", "LIVE_CONNECTED": "🟢 LIVE CONNECTED", "TESTNET_CONNECTED": "🟡 TESTNET", "NOT_CONFIGURED": "⚪ NOT CONFIGURED", "ERROR": "🔴 ERROR"}.get(state, state)
        auth = "Authenticated" if state in ("LIVE_CONNECTED", "TESTNET_CONNECTED") else ("n/a (paper)" if state == "PAPER" else "Not authenticated")
        last_ok = datetime.fromtimestamp(s["last_ok"], ctx.TZ).strftime("%Y-%m-%d %H:%M:%S") if s.get("last_ok") else "never"
        with st.expander(f"{name(e)} - {lab}"):
            c1, c2, c3 = st.columns(3)
            c1.metric("Balance (USDT)", money(b["total"]) if b else "-")
            c2.metric("Available", money(b["free"]) if b else "-")
            c3.metric("API auth", auth)
            t = tests.get(e)
            st.write(f"**Futures:** {'USDT perpetual swaps' + (f' ({t['n']} symbols)' if t and t.get('n') else '') if state in READY else 'unknown until connected'}")
            st.write(f"**Last successful connection:** {last_ok}")
            if s.get("message") and state not in READY:
                st.error(s["message"])
            if st.button("Test connection", key=f"tc_{e}"):
                mgr.reconnect(e)
                n = None
                try:
                    n = len(mgr.adapters[e].list_symbols()) if mgr.is_ready(e) and not mgr.adapters[e].is_paper else None
                except Exception:
                    pass
                tests[e] = {"n": n}
                st.rerun()


# ------------------------------------------------------------------ SETTINGS
def settings_page(ctx):
    header(ctx, "Settings")
    t_api, t_def, t_pref, t_note, t_tz, t_look = st.tabs(["Exchange API", "Defaults", "Trading", "Notifications", "Timezone", "Appearance"])
    with t_api:
        st.write("Set keys as **Railway Variables** (or Streamlit Secrets). The dashboard never stores or shows secret values.")
        rows = []
        for e in ids:
            pre = e.upper()
            pp = EXCHANGES[e]["passphrase"]
            rows.append({"Exchange": name(e), "API key": "✅ set" if get_secret(f"{pre}_API_KEY") else "❌", "Secret": "✅ set" if get_secret(f"{pre}_API_SECRET") else "❌",
                         "Passphrase": ("✅ set" if get_secret(f"{pre}_API_PASSPHRASE") else "❌") if pp else "n/a",
                         "Testnet keys": "✅" if has_credentials(e, True) else "-", "Variable prefix": pre})
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        cand = [e for e in ids if has_credentials(e)]
        pick = st.selectbox("Test live API keys", cand or ["(no keys set)"], format_func=lambda e: name(e) if e in EXCHANGES else e)
        if pick in EXCHANGES and st.button("Test authenticated connection"):
            try:
                ok, msg = ADAPTERS[pick](pick, **credentials(pick)).test_connection()
                say(ok, msg)
            except Exception as ex_:
                st.error(str(ex_))
        st.warning("API withdrawal permission cannot be read through the API. Create trade-only keys and keep withdrawals disabled.")
    with t_def:
        v = st.segmented_control("Default account view", ["paper", "testnet", "live"], default=ctx.db.kv_get("default_view", "paper"), key="s_dv") or "paper"
        lev = st.number_input("Default leverage", 1, 125, int(ctx.db.kv_get("default_leverage", "3")))
        mm = st.segmented_control("Default margin mode", ["isolated", "cross"], default=ctx.db.kv_get("default_margin_mode", "isolated"), key="s_mm") or "isolated"
        if st.button("Save defaults"):
            ctx.db.kv_set("default_view", v); ctx.db.kv_set("default_leverage", str(lev)); ctx.db.kv_set("default_margin_mode", mm)
            st.success("Saved (the default view applies on the next page load; LIVE still needs ENABLE LIVE).")
    with t_pref:
        st.write("Risk limits live on the **Risk Management** page. One-way position mode is assumed on every exchange.")
        st.caption("Hedge mode: the bot identifies positions by exchange + symbol + side, but order parameters for hedge mode are NOT implemented "
                   "for all exchanges. Use one-way mode.")
    with t_note:
        tn = ctx.notifier
        st.write("Telegram: " + ("✅ configured" if tn.enabled else "❌ not configured") + f" (token {'✅' if tn.token else '❌'}, chat id {'✅' if tn.chat_id else '❌'})")
        a1 = st.checkbox("Alert on PAPER trades and schedules", value=ctx.db.kv_get("tg_paper", "1") == "1")
        a2 = st.checkbox("Alert on LIVE / testnet trades, schedules and problems", value=ctx.db.kv_get("tg_live", "1") == "1")
        c1, c2 = st.columns(2)
        if c1.button("Save notification settings"):
            ctx.db.kv_set("tg_paper", "1" if a1 else "0"); ctx.db.kv_set("tg_live", "1" if a2 else "0")
            st.success("Saved.")
        if c2.button("Send test message"):
            ok, msg = tn.send("✅ Futures Bot test alert", blocking=True)
            say(ok, "Sent - check Telegram." if ok else msg)
    with t_tz:
        z = st.selectbox("Display timezone", TZS, index=TZS.index(ctx.tzname) if ctx.tzname in TZS else 0)
        if st.button("Save timezone"):
            ctx.db.kv_set("default_tz", z)
            st.success("Saved. Internally every schedule is stored as UTC.")
    with t_look:
        from ui.theme import ACCENTS
        cur = ctx.db.kv_get("ui_accent", "Emerald")
        acc = st.segmented_control("Accent colour", list(ACCENTS), default=cur, key="s_acc") or cur
        if st.button("Save appearance"):
            ctx.db.kv_set("ui_accent", acc)
            st.rerun()
