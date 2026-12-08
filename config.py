"""Central configuration. Secrets come from environment variables or Streamlit Secrets, never from code."""
from __future__ import annotations

import os
from dataclasses import dataclass

# Exactly the 9 supported exchanges. `sandbox` = CCXT exposes a testnet/demo mode for it.
EXCHANGES: dict[str, dict] = {
    "gateio":  {"name": "Gate.io Futures",   "ccxt_id": "gate",          "passphrase": False, "sandbox": True},
    "mexc":    {"name": "MEXC Futures",      "ccxt_id": "mexc",          "passphrase": False, "sandbox": False},
    "binance": {"name": "Binance Futures",   "ccxt_id": "binanceusdm",   "passphrase": False, "sandbox": True},
    "okx":     {"name": "OKX Futures",       "ccxt_id": "okx",           "passphrase": True,  "sandbox": True},
    "bybit":   {"name": "Bybit Futures",     "ccxt_id": "bybit",         "passphrase": False, "sandbox": True},
    "bitget":  {"name": "Bitget Futures",    "ccxt_id": "bitget",        "passphrase": True,  "sandbox": True},
    "bingx":   {"name": "BingX Futures",     "ccxt_id": "bingx",         "passphrase": False, "sandbox": True},
    "kucoin":  {"name": "KuCoin Futures",    "ccxt_id": "kucoinfutures", "passphrase": True,  "sandbox": True},
    "coinex":  {"name": "CoinEx Futures",    "ccxt_id": "coinex",        "passphrase": False, "sandbox": False},
}

DEFAULT_SYMBOLS = [
    "BTC/USDT:USDT", "ETH/USDT:USDT", "SOL/USDT:USDT", "XRP/USDT:USDT",
    "DOGE/USDT:USDT", "BNB/USDT:USDT", "LINK/USDT:USDT", "ADA/USDT:USDT",
]


def get_secret(name: str, default: str | None = None) -> str | None:
    """Environment first, then Streamlit Secrets (works on Streamlit Cloud)."""
    v = os.environ.get(name)
    if v:
        return v
    try:
        import streamlit as st  # optional dependency at import time

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


def credentials(exchange_id: str, testnet: bool = False) -> dict:
    prefix = exchange_id.upper() + ("_TESTNET" if testnet else "")
    return {
        "api_key": get_secret(f"{prefix}_API_KEY"),
        "secret": get_secret(f"{prefix}_API_SECRET"),
        "passphrase": get_secret(f"{prefix}_API_PASSPHRASE"),
    }


def has_credentials(exchange_id: str, testnet: bool = False) -> bool:
    c = credentials(exchange_id, testnet)
    ok = bool(c["api_key"] and c["secret"])
    if EXCHANGES[exchange_id]["passphrase"]:
        ok = ok and bool(c["passphrase"])
    return ok


@dataclass(frozen=True)
class Settings:
    db_path: str = "data/bot.db"
    max_order_usdt: float = 100.0      # max margin per order per exchange
    max_daily_loss_usdt: float = 50.0
    max_leverage: int = 20
    paper_start_balance: float = 10_000.0
    paper_fee_rate: float = 0.0005
    dedupe_window_s: int = 10
    max_open_positions: int = 10
    max_drawdown_pct: float = 20.0
    per_trade_risk_pct: float = 2.0
    max_position_notional: float = 10_000.0

    @staticmethod
    def load() -> "Settings":
        g = get_secret
        return Settings(
            db_path=g("DB_PATH", "data/bot.db"),
            max_order_usdt=float(g("MAX_ORDER_USDT", "100")),
            max_daily_loss_usdt=float(g("MAX_DAILY_LOSS_USDT", "50")),
            max_leverage=int(g("MAX_LEVERAGE", "20")),
            max_open_positions=int(g("MAX_OPEN_POSITIONS", "10")),
            max_drawdown_pct=float(g("MAX_DRAWDOWN_PCT", "20")),
            per_trade_risk_pct=float(g("PER_TRADE_RISK_PCT", "2")),
            max_position_notional=float(g("MAX_POSITION_NOTIONAL", "10000")),
            paper_start_balance=float(g("PAPER_START_BALANCE", "10000")),
        )
