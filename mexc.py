"""MexcAdapter adapter (CCXT id: see config.EXCHANGES['mexc'])."""
from .ccxt_adapter import CCXTAdapter


class MexcAdapter(CCXTAdapter):
    """MEXC futures. NOTE: MEXC has restricted/disabled API order placement for futures at times;
    if so, orders are reported FAILED by this bot rather than faked."""

    def order_params(self, leverage, margin_mode, reduce_only):
        p = super().order_params(leverage, margin_mode, reduce_only)
        p.update({"leverage": leverage, "openType": 1 if margin_mode == "isolated" else 2})
        return p
