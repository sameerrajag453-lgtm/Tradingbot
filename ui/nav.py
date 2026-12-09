"""Navigation state shared by the sidebar menu and the bottom bar."""
import streamlit as st

BOTTOM = ["Dashboard", "Trade", "Positions", "Orders", "Settings"]
ICONS = {"Dashboard": ":material/grid_view:", "Trade": ":material/swap_vert:", "Positions": ":material/show_chart:",
         "Orders": ":material/format_list_bulleted:", "Settings": ":material/settings:"}
REVERSE = {"Dashboard": "Dashboard", "Live Trading": "Trade", "Paper Trading": "Trade", "Positions": "Positions", "Orders": "Orders", "Settings": "Settings"}


def trade_page(mode: str) -> str:
    return "Live Trading" if mode in ("live", "testnet") else "Paper Trading"


def from_bottom():
    b = st.session_state.get("bnav")
    if b:
        st.session_state["page"] = trade_page(st.session_state.get("_mode", "paper")) if b == "Trade" else b


def from_sidebar():
    st.session_state["bnav"] = REVERSE.get(st.session_state.get("page"))


def goto(page: str):
    st.session_state["page"] = page
    st.session_state["bnav"] = REVERSE.get(page)
