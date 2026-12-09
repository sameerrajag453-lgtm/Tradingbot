"""Futures Bot - Nexus-style mobile terminal (Streamlit)."""
from __future__ import annotations

import hmac
import os
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import streamlit as st

from config import Settings, get_secret
from database import Database
from market_data import PublicMarketData
from runtime import Runtime
from scheduler import Scheduler
from ui import nav, pages
from ui.dashboard import dashboard
from ui.theme import ACCENTS, css

st.set_page_config(page_title="Nexus Trader", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
settings = Settings.load()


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
    sc = Scheduler(db, rt_.executor, notifier=rt_.notifier, active_modes=rt_.active_modes)
    if os.environ.get("EXTERNAL_WORKER") != "1":  # start.py runs a dedicated worker process (preferred on Railway)
        sc.start()
    return rt_, sc


rt, sched = get_runtime()
st.markdown(css(ACCENTS.get(db.kv_get("ui_accent", "Emerald"), "#10b981")), unsafe_allow_html=True)

# ---------------- access gate (Streamlit apps are public URLs) ----------------
APP_PASSWORD = get_secret("APP_PASSWORD")
if APP_PASSWORD and not st.session_state.get("authed"):
    st.title("🔒 Nexus Trader")
    pw = st.text_input("App password", type="password")
    if pw and hmac.compare_digest(pw, APP_PASSWORD):
        st.session_state.authed = True
        st.rerun()
    st.stop()

# ---------------- navigation state ----------------
PAGES = {"Dashboard": "🏠 Dashboard", "Overview": "📊 Overview", "Live Trading": "⚡ Live Trading", "Paper Trading": "🧪 Paper Trading", "Exchanges": "🔌 Exchanges",
         "Positions": "📈 Positions", "Orders": "🧾 Orders", "Trade History": "🕘 Trade History", "Risk Management": "🛡 Risk Management",
         "Settings": "⚙️ Settings"}
st.session_state.setdefault("page", "Dashboard")
st.session_state.setdefault("bnav", "Dashboard")
st.sidebar.markdown("### More pages")
page = st.sidebar.radio("Menu", list(PAGES), format_func=PAGES.get, key="page", on_change=nav.from_sidebar, label_visibility="collapsed")

# ---------------- header: logo, alerts, account mode, exchanges online ----------------
problems = len(db.auto_closes(["FAILED", "UNVERIFIED", "PARTIAL_REMAINING"])) + (1 if db.kv_get("kill_switch", "0") == "1" else 0)
BELL = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#cbd5e1" stroke-width="1.8" stroke-linecap="round"><path d="M6 9a6 6 0 1 1 12 0c0 6 2 7 2 7H4s2-1 2-7"/><path d="M10 20a2 2 0 0 0 4 0"/></svg>'
USER = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#cbd5e1" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></svg>'
st.markdown(f'<div class="nx-top"><div class="nx-logo"><span>N</span><b>NEXUS <i>TRADER</i></b></div>'
            f'<div class="nx-icons" title="{problems} alert(s)"><div class="nx-ic">{BELL}{"<em></em>" if problems else ""}</div><div class="nx-ic">{USER}</div></div></div>',
            unsafe_allow_html=True)
default_view = {"paper": "PAPER", "testnet": "TESTNET", "live": "LIVE"}.get(db.kv_get("default_view", "paper"), "PAPER")
with st.container(key="nx_row2"):
    ca, cb = st.columns([1, 1.35])
    with ca.container(key="nx_mode"):
        sel = st.segmented_control("Account mode", ["PAPER", "TESTNET", "LIVE"], default=default_view, key="acct_mode", label_visibility="collapsed") or default_view
    pill = cb.empty()
mode = {"PAPER": "paper", "TESTNET": "testnet", "LIVE": "live"}[sel]
if mode == "live":
    if not APP_PASSWORD:
        st.error("LIVE needs APP_PASSWORD set (Variables/Secrets). Showing Paper.")
        mode = "paper"
    elif st.text_input("Type ENABLE LIVE to unlock LIVE mode (real money; API keys must have withdrawals disabled)", key="live_txt") != "ENABLE LIVE":
        st.info("LIVE is locked - showing Paper.")
        mode = "paper"
st.session_state["_mode"] = mode
tzs = pages.TZS
default_tz = db.kv_get("default_tz", tzs[0])
tzname = st.sidebar.selectbox("Timezone", tzs, index=tzs.index(default_tz) if default_tz in tzs else 0)

with st.spinner(f"Connecting ({mode})..."):
    mgr = rt.manager(mode)
online = sum(1 for e in pages.ids if mgr.is_ready(e))
pill.markdown(f'<div class="nx-pill"><i></i>{online} of {len(pages.ids)} exchanges online</div>', unsafe_allow_html=True)
ctx = SimpleNamespace(db=db, rt=rt, sched=sched, md=get_md(), settings=settings, mode=mode, tzname=tzname, TZ=ZoneInfo(tzname),
                      notifier=rt.notifier, mgr=mgr, app_password=APP_PASSWORD)
if db.kv_get("kill_switch", "0") == "1":
    st.sidebar.error("🛑 KILL SWITCH ACTIVE (new entries blocked)")
st.sidebar.caption("Worker: " + ("dedicated process" if os.environ.get("EXTERNAL_WORKER") == "1" else ("in-app thread " + ("🟢" if sched.alive else "🔴"))))

DISPATCH = {"Dashboard": dashboard, "Overview": pages.overview, "Live Trading": lambda c: pages.trade_page(c, "live"), "Paper Trading": lambda c: pages.trade_page(c, "paper"),
            "Exchanges": pages.exchanges_page, "Positions": pages.positions_page, "Orders": pages.orders_page, "Trade History": pages.history_page,
            "Risk Management": pages.risk_page, "Settings": pages.settings_page}
DISPATCH[page](ctx)

# ---------------- bottom navigation (5 icons) ----------------
with st.container(key="bottomnav"):
    st.segmented_control("Navigation", nav.BOTTOM, format_func=nav.ICONS.get, key="bnav", on_change=nav.from_bottom, label_visibility="collapsed")
