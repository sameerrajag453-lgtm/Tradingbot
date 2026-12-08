"""Futures Bot - Institutional Pro multi-exchange terminal (Streamlit)."""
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
from ui import pages
from ui.responsive import responsive_css
from ui.theme import ACCENTS, css

st.set_page_config(page_title="NEXUS TRADER", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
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
st.markdown(responsive_css(), unsafe_allow_html=True)

# ---------------- access gate (Streamlit apps are public URLs) ----------------
APP_PASSWORD = get_secret("APP_PASSWORD")
if APP_PASSWORD and not st.session_state.get("authed"):
    st.title("NEXUS TRADER")
    pw = st.text_input("App password", type="password")
    if pw and hmac.compare_digest(pw, APP_PASSWORD):
        st.session_state.authed = True
        st.rerun()
    st.stop()

# ---------------- sidebar: navigation + account mode ----------------
PAGES = {"Overview": "📊 Overview", "Live Trading": "⚡ Live Trading", "Paper Trading": "🧪 Paper Trading", "Exchanges": "🔌 Exchanges",
         "Positions": "📈 Positions", "Orders": "🧾 Orders", "Trade History": "🕘 Trade History", "Risk Management": "🛡 Risk Management",
         "Settings": "⚙️ Settings"}
st.sidebar.markdown("### ◈ NEXUS TRADER")
st.sidebar.caption("MULTI-EXCHANGE FUTURES TERMINAL")
page = st.sidebar.radio("Navigation", list(PAGES), format_func=PAGES.get, key="page", label_visibility="collapsed")
st.sidebar.divider()
default_view = db.kv_get("default_view", "paper")
views = ["Paper", "Testnet/Demo", "LIVE"]
choice = st.sidebar.radio("Account mode", views, index={"paper": 0, "testnet": 1, "live": 2}.get(default_view, 0), key="acct_mode")
mode = {"Paper": "paper", "Testnet/Demo": "testnet", "LIVE": "live"}[choice]
if mode == "live":
    if not APP_PASSWORD:
        st.sidebar.error("LIVE needs APP_PASSWORD set (Variables/Secrets).")
        mode = "paper"
    else:
        st.sidebar.warning("LIVE = real money. API keys must have withdrawals disabled.")
        if st.sidebar.text_input("Type ENABLE LIVE to confirm") != "ENABLE LIVE":
            st.sidebar.info("LIVE not enabled - showing Paper.")
            mode = "paper"
tzs = pages.TZS
default_tz = db.kv_get("default_tz", tzs[0])
tzname = st.sidebar.selectbox("Timezone", tzs, index=tzs.index(default_tz) if default_tz in tzs else 0)

with st.spinner(f"Connecting ({mode})..."):
    mgr = rt.manager(mode)
ctx = SimpleNamespace(db=db, rt=rt, sched=sched, md=get_md(), settings=settings, mode=mode, tzname=tzname, TZ=ZoneInfo(tzname),
                      notifier=rt.notifier, mgr=mgr, app_password=APP_PASSWORD)
if db.kv_get("kill_switch", "0") == "1":
    st.sidebar.error("🛑 KILL SWITCH ACTIVE (new entries blocked)")
st.sidebar.caption("Worker: " + ("dedicated process" if os.environ.get("EXTERNAL_WORKER") == "1" else ("in-app thread " + ("🟢" if sched.alive else "🔴"))))

DISPATCH = {"Overview": pages.overview, "Live Trading": lambda c: pages.trade_page(c, "live"), "Paper Trading": lambda c: pages.trade_page(c, "paper"),
            "Exchanges": pages.exchanges_page, "Positions": pages.positions_page, "Orders": pages.orders_page, "Trade History": pages.history_page,
            "Risk Management": pages.risk_page, "Settings": pages.settings_page}
DISPATCH[page](ctx)
