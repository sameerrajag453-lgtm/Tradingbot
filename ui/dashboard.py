"""Home page in the Nexus style: balance card, Quick Trade, Open Positions, Recent Orders. All numbers are live data."""
from __future__ import annotations

import time

import streamlit as st

from config import DEFAULT_SYMBOLS
from order_executor import OrderRequest
from ui.nav import goto
from ui.pages import autoclose_widget, day_start, ids, name, position_rows, show_results, totals, account

SHORT = {"gateio": "Gate.io", "mexc": "MEXC", "binance": "Binance", "okx": "OKX", "bybit": "Bybit", "bitget": "Bitget",
         "bingx": "BingX", "kucoin": "KuCoin", "coinex": "CoinEx"}
LEVS = [5, 10, 20, 50, 100]


def sign(x: float) -> str:
    return f'{"+" if x >= 0 else "-"}${abs(x):,.2f}'


def spark(points) -> str:
    if len(points) < 2:
        return '<div class="mut" style="padding:16px 0;font-size:12px">Chart is being collected (one point per minute while the worker runs).</div>'
    lo, hi = min(points), max(points)
    rng = (hi - lo) or 1.0
    W, H = 300, 70
    xs = [i * W / (len(points) - 1) for i in range(len(points))]
    ys = [H - 6 - (p - lo) / rng * (H - 14) for p in points]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    col = "#10b981" if points[-1] >= points[0] else "#e11d48"
    return (f'<svg viewBox="0 0 {W} {H}" width="100%" height="84" preserveAspectRatio="none" role="img" aria-label="Equity last 24 hours">'
            f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{col}" stop-opacity=".35"/>'
            f'<stop offset="1" stop-color="{col}" stop-opacity="0"/></linearGradient></defs><polygon points="0,{H} {line} {W},{H}" fill="url(#g)"/>'
            f'<polyline points="{line}" fill="none" stroke="{col}" stroke-width="2.5" stroke-linejoin="round"/></svg>')


def status_label(s: str):
    if s in ("VERIFIED_FILLED", "PARTIAL"):
        return "Filled", "up"
    if s == "VERIFIED_OPEN":
        return "Pending", "amber"
    if s in ("VERIFIED_CANCELED", "CANCELED"):
        return "Cancelled", "mut"
    return "Failed", "dn"


def _side(v):
    st.session_state["qt_side"] = v


def _pct(p, free, cap):
    st.session_state["qt_usdt"] = round(min(free * p / 100, cap), 2)


def dashboard(ctx):
    acct = account(ctx, "view")
    mode, mgr, ex, pm, risk = acct
    st.markdown('<div class="nx-dash"></div>', unsafe_allow_html=True)
    snap, tot, free, used, upnl, pos = totals(mgr)
    closed = ctx.db.trades(mode=mode, status="CLOSED")
    today = sum(t["realized_pnl"] or 0 for t in closed if (t["closed_at"] or 0) >= day_start(ctx)) + upnl
    base = tot - today
    pct = today / base * 100 if base > 0 else 0.0
    series = [r["equity"] for r in ctx.db.equity_series(mode, time.time() - 86400)] + [tot]
    with st.container(key="balcard"):
        st.markdown(
            f'<div class="bal-lbl">Total balance</div><div class="bal-row"><div class="bal-big">${tot:,.2f}</div>'
            f'<div class="bal-pnl"><small>Today\'s P&amp;L</small><b class="{"up" if today >= 0 else "dn"}">{sign(today)} '
            f'<span style="font-size:14px">{pct:+.2f}%</span></b></div></div>{spark(series)}'
            f'<div class="mini"><div><small>Unrealized P&amp;L</small><b class="{"up" if upnl >= 0 else "dn"}">{sign(upnl)}</b></div>'
            f'<div><small>Available margin</small><b>${free:,.2f}</b></div></div>', unsafe_allow_html=True)
    quick_trade(ctx, acct, free)
    positions_card(ctx, acct)
    orders_card(ctx, acct)


def quick_trade(ctx, acct, free):
    mode, mgr, ex, pm, risk = acct
    side = st.session_state.setdefault("qt_side", "Long")
    with st.container(key="quicktrade"):
        st.markdown(f'<div class="nx-h"><b>Quick Trade</b><span class="tag mode">{mode.upper()}</span></div>', unsafe_allow_html=True)
        ready = [e for e in ids if mgr.is_ready(e)]
        with st.container(key="qt_exchips"):
            sel = st.pills("Exchanges", ids, selection_mode="multi", default=ready[:1], format_func=lambda e: SHORT[e], key="qt_ex",
                           label_visibility="collapsed") or []
        c1, c2 = st.columns([1.2, 1])
        sym = c1.selectbox("Pair", DEFAULT_SYMBOLS, format_func=lambda s: s.split(":")[0] + "  Perp", key="qt_sym", label_visibility="collapsed")
        tk = ctx.md.ticker(sel[0] if sel else "okx", sym)
        last = tk["last"] if tk else None
        chg = tk.get("pct") if tk else None
        c2.markdown(f'<div class="nx-price"><b>{last:,.6g}</b><small class="{"up" if (chg or 0) >= 0 else "dn"}">{chg:+.2f}%</small></div>'
                    if last and chg is not None else (f'<div class="nx-price"><b>{last:,.6g}</b></div>' if last else '<div class="nx-price mut">price n/a</div>'),
                    unsafe_allow_html=True)
        otype = st.segmented_control("Type", ["Market", "Limit"], default="Market", key="qt_ot", label_visibility="collapsed") or "Market"
        price = None
        if otype == "Limit":
            price = st.number_input("Limit price", min_value=0.0, value=float(last or 0.0), format="%.6f", key=f"qt_px_{sym}")
        with st.container(key="qt_row_side"):
            a, b = st.columns(2)
            a.button("Buy / Long", key="qt_buy_on" if side == "Long" else "qt_buy_off", on_click=_side, args=("Long",), width="stretch")
            b.button("Sell / Short", key="qt_sell_on" if side == "Short" else "qt_sell_off", on_click=_side, args=("Short",), width="stretch")
        cap = risk.lim("max_order_usdt")
        usdt = st.number_input("Order amount (USDT)", min_value=0.0, value=10.0, step=10.0, key="qt_usdt")
        with st.container(key="qt_row_pct"):
            for col, p in zip(st.columns(4), (25, 50, 75, 100)):
                col.button(f"{p}%", key=f"qt_p{p}", on_click=_pct, args=(p, free, cap), width="stretch")
        levs = [x for x in LEVS if x <= int(risk.lim("max_leverage"))] or [1]
        want = int(ctx.db.kv_get("default_leverage", "10"))
        st.caption("LEVERAGE")
        lev = st.segmented_control("Leverage", levs, default=min(levs, key=lambda x: abs(x - want)), format_func=lambda x: f"{x}x",
                                   key="qt_lev", label_visibility="collapsed") or levs[0]
        with st.container(key="qt_row_tpsl"):
            a, b = st.columns(2)
            with a.container(key="qt_tp"):
                tp = st.number_input("Take Profit", min_value=0.0, value=0.0, format="%.2f", key="qt_tpv")
            with b.container(key="qt_sl"):
                sl = st.number_input("Stop Loss", min_value=0.0, value=0.0, format="%.2f", key="qt_slv")
        cfg, ac_ok = None, True
        with st.container(key="qt_ac"):
            on = st.toggle("Scheduled Auto Close", key="qt_ac_on")
            st.caption("Close position at a set time (or after a duration from the fill)")
            if on:
                cfg, label, ac_ok = autoclose_widget(ctx, "qt", allow_off=False)
                st.caption(label)
        confirmed = True if mode == "paper" else st.checkbox("I confirm this order", key="qt_ok")
        sname = sym.split(":")[0]
        if st.button(f"Confirm {side} · {sname} · {lev}x", key=f"cta_{side.lower()}", width="stretch", disabled=not (confirmed and ac_ok)):
            if not sel:
                st.warning("Choose at least one exchange.")
            elif otype == "Limit" and not price:
                st.warning("Enter a limit price.")
            elif usdt <= 0:
                st.warning("Enter an order amount.")
            else:
                req = OrderRequest("OPEN_LONG" if side == "Long" else "OPEN_SHORT", sym, amounts={e: usdt for e in sel}, exchanges=sel,
                                   leverage=int(lev), margin_mode=ctx.db.kv_get("default_margin_mode", "isolated"), order_type=otype.lower(),
                                   price=price or None, stop_loss=sl or None, take_profit=tp or None, auto_close=cfg)
                with st.spinner("Submitting and verifying with the exchange(s)..."):
                    st.session_state["qt_results"] = ex.execute(req)
                mgr._cache.clear()
        show_results(st.session_state.get("qt_results"))


def positions_card(ctx, acct):
    mode, mgr, ex, pm, risk = acct
    rows = position_rows(ctx, acct)
    with st.container(key="poscard"):
        st.markdown(f'<div class="nx-h"><b>Open Positions</b><span class="mut">{len(rows)} active</span></div>', unsafe_allow_html=True)
        if not rows:
            st.caption("No open positions.")
            return
        for i, r in enumerate(rows):
            p = r["_p"]
            margin = r["Margin"] or 0
            roe = p["upnl"] / margin * 100 if margin else 0.0
            c = "up" if p["upnl"] >= 0 else "dn"
            tpv = f'{r["Take profit"]:,.2f}' if r["Take profit"] else "-"
            slv = f'{r["Stop loss"]:,.2f}' if r["Stop loss"] else "-"
            auto = (f'<div class="mut" style="font-size:12px;margin-bottom:6px">⏱ Auto-close in {r["Remaining"]} ({r["Scheduled close"]})</div>'
                    if r["Remaining"] != "-" else "")
            st.markdown(
                f'<div class="nx-h"><div><b style="font-size:24px">{p["symbol"].split(":")[0].replace("/", "")}</b> '
                f'<span class="tag buy" style="{"" if p["side"] == "long" else "background:#3a1420;color:#fb7185"}">{p["side"].upper()} {int(p["leverage"] or 1)}x</span></div>'
                f'<span class="mut">{name(p["exchange"]).replace(" Futures", "")}</span></div>{auto}'
                f'<div class="bal-row"><div><div class="bal-lbl">Unrealized P&amp;L</div><div class="big-pnl {c}">{sign(p["upnl"])}</div></div>'
                f'<div class="bal-pnl"><small>ROE</small><b class="{c}">{roe:+.2f}%</b></div></div>'
                f'<div class="grid2"><div><small>Entry</small><b>{p["entry"]:,.2f}</b></div><div><small>Mark</small><b>{p["mark"]:,.2f}</b></div>'
                f'<div><small>Size</small><b>{p["size_base"]:,.4g} {p["symbol"].split("/")[0]}</b></div><div><small>Margin</small><b>${margin:,.2f}</b></div>'
                f'<div><small>Take profit</small><b class="up">{tpv}</b></div><div><small>Stop loss</small><b class="dn">{slv}</b></div></div>',
                unsafe_allow_html=True)
            k = f"{p['exchange']}_{p['symbol']}_{p['side']}".replace("/", "").replace(":", "")
            if st.session_state.get("dash_confirm") == k:
                st.markdown('<div class="warn">Close this position at market? A reduce-only order is sent and verified.</div>', unsafe_allow_html=True)
                a, b = st.columns(2)
                if a.button("Confirm close", key=f"dcy_{i}", width="stretch"):
                    st.session_state["dash_results"] = [ex.close_position(p["exchange"], p["symbol"], p["side"])]
                    st.session_state.pop("dash_confirm", None)
                    mgr._cache.clear()
                    st.rerun()
                if b.button("Cancel", key=f"dcn_{i}", width="stretch"):
                    st.session_state.pop("dash_confirm", None)
                    st.rerun()
            elif st.button("Close Position", key=f"closepos_{i}", width="stretch"):
                st.session_state["dash_confirm"] = k
                st.rerun()
        show_results(st.session_state.get("dash_results"))


def orders_card(ctx, acct):
    mode = acct[0]
    rows = [o for o in ctx.db.recent_orders(100) if o["mode"] == mode and o["symbol"] and o["symbol"] != "-"][:5]
    with st.container(key="ordcard"):
        a, b = st.columns([3, 1])
        a.markdown('<div class="nx-h"><b>Recent Orders</b></div>', unsafe_allow_html=True)
        b.button("View all", key="dash_va", on_click=goto, args=("Orders",))
        if not rows:
            st.caption("No orders yet.")
        for o in rows:
            lab, cls = status_label(o["status"])
            sd = (o["side"] or "").lower()
            tag = f'<span class="tag {"buy" if sd == "buy" else "sell"}">{sd.upper()}</span>' if sd in ("buy", "sell") else ""
            px = o["avg_price"] or o["price"]
            price_txt = f"{px:,.2f}" if px else "-"
            st.markdown(f'<div class="ord"><div><b>{o["symbol"].split(":")[0].replace("/", "")}</b> {tag}<small>{name(o["exchange"]).replace(" Futures", "")} · '
                        f'Qty {o["amount"] if o["amount"] is not None else "-"}</small></div><div style="text-align:right"><b>{price_txt}</b>'
                        f'<small class="{cls}">{lab}</small></div></div>', unsafe_allow_html=True)
