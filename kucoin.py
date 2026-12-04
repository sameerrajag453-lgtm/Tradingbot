"""KucoinAdapter adapter (CCXT id: see config.EXCHANGES['kucoin'])."""
from .ccxt_adapter import CCXTAdapter


class KucoinAdapter(CCXTAdapter):
    """KuCoin Futures (kucoinfutures). Requires leverage + marginMode on every order."""

    def order_params(self, leverage, margin_mode, reduce_only):
        p = super().order_params(leverage, margin_mode, reduce_only)
        p.update({"leverage": leverage, "marginMode": margin_mode})
        return p
