"""BybitAdapter adapter (CCXT id: see config.EXCHANGES['bybit'])."""
from .ccxt_adapter import CCXTAdapter


class BybitAdapter(CCXTAdapter):
    """Bybit v5 USDT linear perpetuals (one-way mode, positionIdx 0)."""

    positions_params = {"settleCoin": "USDT"}
