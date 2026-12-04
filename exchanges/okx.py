"""OkxAdapter adapter (CCXT id: see config.EXCHANGES['okx'])."""
from .ccxt_adapter import CCXTAdapter


class OkxAdapter(CCXTAdapter):
    """OKX USDT swaps (net position mode). Testnet = OKX demo trading keys."""

    def order_params(self, leverage, margin_mode, reduce_only):
        p = super().order_params(leverage, margin_mode, reduce_only)
        p["tdMode"] = margin_mode
        return p
