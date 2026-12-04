"""BitgetAdapter adapter (CCXT id: see config.EXCHANGES['bitget'])."""
from .ccxt_adapter import CCXTAdapter


class BitgetAdapter(CCXTAdapter):
    """Bitget USDT-M futures (one-way mode)."""

    def order_params(self, leverage, margin_mode, reduce_only):
        p = super().order_params(leverage, margin_mode, reduce_only)
        p["marginMode"] = margin_mode
        return p
