"""BinanceAdapter adapter (CCXT id: see config.EXCHANGES['binance'])."""
from .ccxt_adapter import CCXTAdapter


class BinanceAdapter(CCXTAdapter):
    """Binance USDT-M futures (one-way position mode required)."""
